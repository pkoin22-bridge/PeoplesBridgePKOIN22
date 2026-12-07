// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {ERC721} from "@openzeppelin/contracts/token/ERC721/ERC721.sol";
import {IERC721Receiver} from "@openzeppelin/contracts/token/ERC721/IERC721Receiver.sol";
import {AutoRebalanceLiquidityVault, INonfungiblePositionManagerFull, IPermanentVaultTarget} from "../src/AutoRebalanceLiquidityVault.sol";

contract MockERC20 is ERC20 {
    constructor(string memory n, string memory s) ERC20(n, s) {}
    function mint(address to, uint256 amt) external { _mint(to, amt); }
}

contract MockV3Pool {
    int24 public currentTick;
    int24 public spacing = 60;
    int56 public twapSlope;

    function setTick(int24 _tick) external {
        currentTick = _tick;
        twapSlope = int56(_tick);
    }

    function setTwapTick(int24 _twap) external {
        twapSlope = int56(_twap);
    }

    function slot0() external view returns (uint160, int24, uint16, uint16, uint16, uint8, bool) {
        return (0, currentTick, 0, 1, 1, 0, true);
    }

    function tickSpacing() external view returns (int24) {
        return spacing;
    }

    function observe(uint32[] calldata secondsAgos)
        external
        view
        returns (int56[] memory tickCumulatives, uint160[] memory secondsPerLiquidityCumulativeX128s)
    {
        tickCumulatives = new int56[](2);
        secondsPerLiquidityCumulativeX128s = new uint160[](2);
        uint32 win = secondsAgos[0] - secondsAgos[1];
        tickCumulatives[0] = 0;
        tickCumulatives[1] = twapSlope * int56(uint56(win));
    }
}

contract MockV3Factory {
    address public pool;
    constructor(address _pool) { pool = _pool; }
    function getPool(address, address, uint24) external view returns (address) { return pool; }
}

contract MockPositionManager is ERC721 {
    address public factory;
    uint256 public nextId = 1;

    struct Pos {
        address token0;
        address token1;
        uint24 fee;
        int24 tickLower;
        int24 tickUpper;
        uint128 liquidity;
        uint256 deposited0;
        uint256 deposited1;
        uint128 fees0;
        uint128 fees1;
    }

    mapping(uint256 => Pos) public posData;

    constructor(address _factory) ERC721("MockV3Pos", "MV3") {
        factory = _factory;
    }

    function createMockPosition(
        address to,
        address token0,
        address token1,
        uint24 fee,
        int24 tickLower,
        int24 tickUpper,
        uint128 liquidity,
        uint256 amt0,
        uint256 amt1
    ) external returns (uint256 tokenId) {
        tokenId = nextId++;
        posData[tokenId] = Pos(token0, token1, fee, tickLower, tickUpper, liquidity, amt0, amt1, 0, 0);
        _mint(to, tokenId);
    }

    function setFees(uint256 tokenId, uint128 f0, uint128 f1) external {
        posData[tokenId].fees0 = f0;
        posData[tokenId].fees1 = f1;
    }

    function positions(uint256 tokenId)
        external
        view
        returns (uint96, address, address, address, uint24, int24, int24, uint128, uint256, uint256, uint128, uint128)
    {
        Pos memory p = posData[tokenId];
        return (0, address(0), p.token0, p.token1, p.fee, p.tickLower, p.tickUpper, p.liquidity, 0, 0, p.fees0, p.fees1);
    }

    function decreaseLiquidity(INonfungiblePositionManagerFull.DecreaseLiquidityParams calldata params)
        external
        returns (uint256 amount0, uint256 amount1)
    {
        Pos storage p = posData[params.tokenId];
        p.liquidity = 0;
        amount0 = p.deposited0;
        amount1 = p.deposited1;
    }

    function collect(INonfungiblePositionManagerFull.CollectParams calldata params)
        external
        returns (uint256 amount0, uint256 amount1)
    {
        Pos storage p = posData[params.tokenId];
        if (p.liquidity == 0 && (p.deposited0 > 0 || p.deposited1 > 0)) {
            amount0 = p.deposited0;
            amount1 = p.deposited1;
            p.deposited0 = 0;
            p.deposited1 = 0;
        } else {
            amount0 = p.fees0;
            amount1 = p.fees1;
            p.fees0 = 0;
            p.fees1 = 0;
        }
        if (amount0 > 0) MockERC20(p.token0).mint(params.recipient, amount0);
        if (amount1 > 0) MockERC20(p.token1).mint(params.recipient, amount1);
    }

    function mint(INonfungiblePositionManagerFull.MintParams calldata params)
        external
        returns (uint256 tokenId, uint128 liquidity, uint256 amount0, uint256 amount1)
    {
        if (params.amount0Desired > 0) ERC20(params.token0).transferFrom(msg.sender, address(this), params.amount0Desired);
        if (params.amount1Desired > 0) ERC20(params.token1).transferFrom(msg.sender, address(this), params.amount1Desired);

        tokenId = nextId++;
        liquidity = 1_000_000;
        amount0 = params.amount0Desired;
        amount1 = params.amount1Desired;

        posData[tokenId] = Pos(
            params.token0,
            params.token1,
            params.fee,
            params.tickLower,
            params.tickUpper,
            liquidity,
            amount0,
            amount1,
            0,
            0
        );
        _safeMint(params.recipient, tokenId, "");
    }
}

contract MockOracleRegistry {
    uint256 public currentActiveCount = 22;
    mapping(address => bool) public isActiveValidator;
    function setValidator(address v, bool active) external { isActiveValidator[v] = active; }
}

contract DummyTargetVault is IPermanentVaultTarget, IERC721Receiver {
    function supportsPermanentLock() external pure returns (bool) { return true; }
    function onERC721Received(address, address, uint256, bytes calldata) external pure returns (bytes4) {
        return IERC721Receiver.onERC721Received.selector;
    }
}

contract AutoRebalanceLiquidityVaultTest is Test {
    MockERC20 wPkoin;
    MockV3Pool pool;
    MockV3Factory factory;
    MockPositionManager pm;
    MockOracleRegistry registry;
    AutoRebalanceLiquidityVault vault;

    address quartet = address(0x1111);
    address userLP = address(0x2222);
    address council = address(0x3333);
    address keeper = address(0x4444);

    function setUp() public {
        wPkoin = new MockERC20("PKOIN22", "PKOIN22");
        MockERC20 wethImpl = new MockERC20("Wrapped Ether", "WETH");
        vm.etch(0x4200000000000000000000000000000000000006, address(wethImpl).code);
        pool = new MockV3Pool();
        pool.setTick(0);
        factory = new MockV3Factory(address(pool));
        pm = new MockPositionManager(address(factory));
        registry = new MockOracleRegistry();

        for (uint160 i = 1; i <= 22; i++) {
            registry.setValidator(address(0x9000 + i), true);
        }

        vault = new AutoRebalanceLiquidityVault(address(pm), address(wPkoin), council, address(registry));
    }

    function test_QuartetPermanentLockCannotBeWithdrawn() public {
        uint256 tid = pm.createMockPosition(
            quartet, address(wPkoin), vault.OP_WETH(), 3000, -6000, 48000, 5_000_000, 6_000_000 ether, 10 ether
        );

        vm.prank(quartet);
        pm.safeTransferFrom(quartet, address(vault), tid, abi.encode(true));

        vm.prank(quartet);
        vm.expectRevert("Vault: Permanent position cannot be withdrawn");
        vault.withdrawUserPosition(tid);
    }

    function test_UserLPCanWithdrawAnytime() public {
        uint256 tid = pm.createMockPosition(
            userLP, address(wPkoin), vault.OP_WETH(), 3000, -1200, 6000, 100_000, 10_000 ether, 1 ether
        );

        vm.prank(userLP);
        pm.safeTransferFrom(userLP, address(vault), tid, abi.encode(false));

        vm.prank(userLP);
        vault.withdrawUserPosition(tid);
        assertEq(pm.ownerOf(tid), userLP);
    }

    function test_AutoRebalanceBlockedInsideCorridorAndBeforeCooldown() public {
        uint256 tid = pm.createMockPosition(
            quartet, address(wPkoin), vault.OP_WETH(), 3000, -6000, 48000, 5_000_000, 6_000_000 ether, 10 ether
        );

        vm.prank(quartet);
        pm.safeTransferFrom(quartet, address(vault), tid, abi.encode(true));

        vm.prank(keeper);
        vm.expectRevert("Vault: Cooldown active");
        vault.autoRebalance(tid);

        vm.warp(block.timestamp + 7 days + 1);
        pool.setTwapTick(10000); // Глубоко внутри [-6000, 48000]

        vm.prank(keeper);
        vm.expectRevert("Vault: Price well inside corridor");
        vault.autoRebalance(tid);
    }

    function test_PermissionlessAutoRebalanceShiftsRangeOnTwapBreakout() public {
        uint256 tid = pm.createMockPosition(
            quartet, address(wPkoin), vault.OP_WETH(), 3000, -6000, 48000, 5_000_000, 6_000_000 ether, 10 ether
        );

        vm.prank(quartet);
        pm.safeTransferFrom(quartet, address(vault), tid, abi.encode(true));

        vm.warp(block.timestamp + 7 days + 1);
        pool.setTwapTick(45000); // Подошли к верхней границе 48000 (< 10% буфера)

        vm.prank(keeper);
        uint256 newTid = vault.autoRebalance(tid);

        assertEq(pm.ownerOf(newTid), address(vault));
        (, , , , int24 newLower, int24 newUpper, bool isPerm, bool active, ) = vault.managedPositions(newTid);
        assertTrue(isPerm);
        assertTrue(active);
        assertTrue(newUpper > 48000);
        assertTrue(newUpper - newLower >= 46000);
    }

    function test_MigrationVetoedByValidatorsAndSucceedsWithoutVeto() public {
        uint256 tid = pm.createMockPosition(
            quartet, address(wPkoin), vault.OP_WETH(), 3000, -6000, 48000, 5_000_000, 6_000_000 ether, 10 ether
        );
        vm.prank(quartet);
        pm.safeTransferFrom(quartet, address(vault), tid, abi.encode(true));

        DummyTargetVault newVault = new DummyTargetVault();

        // Сценарий 1: валидаторы накладывают вето
        vm.prank(council);
        uint256 p1 = vault.proposeMigration(address(newVault));

        for (uint160 i = 1; i <= 5; i++) {
            vm.prank(address(0x9000 + i));
            vault.vetoMigration(p1);
        }

        vm.warp(block.timestamp + 30 days + 1);
        vm.expectRevert("Vault: Migration vetoed by validators");
        vault.executeMigration(p1, tid);

        // Сценарий 2: новое предложение без вето успешно мигрирует после 30 дней
        vm.prank(council);
        uint256 p2 = vault.proposeMigration(address(newVault));

        vm.warp(block.timestamp + 30 days + 1);
        vault.executeMigration(p2, tid);
        assertEq(pm.ownerOf(tid), address(newVault));
    }
}
