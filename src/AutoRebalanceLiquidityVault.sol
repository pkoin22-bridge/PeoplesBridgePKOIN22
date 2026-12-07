// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {IERC721Receiver} from "@openzeppelin/contracts/token/ERC721/IERC721Receiver.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";

interface IUniswapV3Factory {
    function getPool(address tokenA, address tokenB, uint24 fee) external view returns (address pool);
}

interface IUniswapV3Pool {
    function slot0()
        external
        view
        returns (
            uint160 sqrtPriceX96,
            int24 tick,
            uint16 observationIndex,
            uint16 observationCardinality,
            uint16 observationCardinalityNext,
            uint8 feeProtocol,
            bool unlocked
        );

    function tickSpacing() external view returns (int24);

    function observe(uint32[] calldata secondsAgos)
        external
        view
        returns (int56[] memory tickCumulatives, uint160[] memory secondsPerLiquidityCumulativeX128s);
}

interface INonfungiblePositionManagerFull {
    struct MintParams {
        address token0;
        address token1;
        uint24 fee;
        int24 tickLower;
        int24 tickUpper;
        uint256 amount0Desired;
        uint256 amount1Desired;
        uint256 amount0Min;
        uint256 amount1Min;
        address recipient;
        uint256 deadline;
    }

    struct DecreaseLiquidityParams {
        uint256 tokenId;
        uint128 liquidity;
        uint256 amount0Min;
        uint256 amount1Min;
        uint256 deadline;
    }

    struct CollectParams {
        uint256 tokenId;
        address recipient;
        uint128 amount0Max;
        uint128 amount1Max;
    }

    function factory() external view returns (address);

    function positions(uint256 tokenId)
        external
        view
        returns (
            uint96 nonce,
            address operator,
            address token0,
            address token1,
            uint24 fee,
            int24 tickLower,
            int24 tickUpper,
            uint128 liquidity,
            uint256 feeGrowthInside0LastX128,
            uint256 feeGrowthInside1LastX128,
            uint128 tokensOwed0,
            uint128 tokensOwed1
        );

    function mint(MintParams calldata params)
        external
        payable
        returns (uint256 tokenId, uint128 liquidity, uint256 amount0, uint256 amount1);

    function decreaseLiquidity(DecreaseLiquidityParams calldata params)
        external
        payable
        returns (uint256 amount0, uint256 amount1);

    function collect(CollectParams calldata params)
        external
        payable
        returns (uint256 amount0, uint256 amount1);

    function safeTransferFrom(address from, address to, uint256 tokenId, bytes calldata data) external;
}

interface IPermanentVaultTarget {
    function supportsPermanentLock() external pure returns (bool);
}

interface IBridgeQuorumOracle {
    function currentActiveCount() external view returns (uint256);
    function isActiveValidator(address account) external view returns (bool);
}

contract AutoRebalanceLiquidityVault is IERC721Receiver, ReentrancyGuard, IPermanentVaultTarget {
    using SafeERC20 for IERC20;

    address public constant OP_WETH = 0x4200000000000000000000000000000000000006;
    address public constant OP_DAI  = 0xDA10009CBd590327Ac5c6c92a70604Bfa315317D;

    int24 public constant MIN_CORRIDOR_TICKS = 46000;
    uint32 public constant TWAP_WINDOW = 1800;
    uint256 public constant REBALANCE_COOLDOWN = 7 days;
    uint256 public constant MIGRATION_TIMELOCK = 30 days;

    INonfungiblePositionManagerFull public immutable positionManager;
    address public immutable wPkoinToken;
    address public guardianCouncil;
    address public bridgeOracleRegistry;

    struct ManagedPosition {
        address owner;
        address token0;
        address token1;
        uint24 fee;
        int24 tickLower;
        int24 tickUpper;
        bool isPermanent;
        bool active;
        uint64 lastRebalanceAt;
    }

    uint256[] public allPositionIds;
    mapping(uint256 => ManagedPosition) public managedPositions;
    mapping(uint256 => uint256) public dustBalance0;
    mapping(uint256 => uint256) public dustBalance1;

    struct MigrationProposal {
        address targetVault;
        uint256 unlockTimestamp;
        uint256 vetoVotes;
        bool vetoed;
        bool executed;
    }

    uint256 public migrationNonce;
    mapping(uint256 => MigrationProposal) public migrationProposals;
    mapping(uint256 => mapping(address => bool)) public hasVetoedMigration;

    event PositionDeposited(uint256 indexed tokenId, address indexed owner, bool isPermanent, int24 tickLower, int24 tickUpper, uint128 liquidity);
    event PositionAutoRebalanced(uint256 indexed oldTokenId, uint256 indexed newTokenId, int24 twapTick, int24 newTickLower, int24 newTickUpper, uint128 newLiquidity);
    event UserPositionWithdrawn(uint256 indexed tokenId, address indexed owner);
    event FeesCollected(uint256 indexed tokenId, address indexed recipient, uint256 amount0, uint256 amount1);
    event FeeRecipientUpdated(uint256 indexed tokenId, address indexed oldOwner, address indexed newOwner);
    event MigrationProposed(uint256 indexed proposalId, address indexed targetVault, uint256 unlockTimestamp);
    event MigrationVetoed(uint256 indexed proposalId, address indexed validator, uint256 vetoVotes);
    event PositionMigrated(uint256 indexed proposalId, uint256 indexed tokenId, address indexed targetVault);

    constructor(address _positionManager, address _wPkoinToken, address _guardianCouncil, address _bridgeOracleRegistry) {
        require(_positionManager != address(0), "Vault: Invalid manager");
        require(_wPkoinToken != address(0), "Vault: Invalid wPKOIN");
        require(_guardianCouncil != address(0), "Vault: Invalid council");
        require(_bridgeOracleRegistry != address(0), "Vault: Invalid registry");
        positionManager = INonfungiblePositionManagerFull(_positionManager);
        wPkoinToken = _wPkoinToken;
        guardianCouncil = _guardianCouncil;
        bridgeOracleRegistry = _bridgeOracleRegistry;
    }

    function supportsPermanentLock() external pure override returns (bool) {
        return true;
    }

    function onERC721Received(
        address,
        address from,
        uint256 tokenId,
        bytes calldata data
    ) external override returns (bytes4) {
        require(msg.sender == address(positionManager), "Vault: Only PositionManager");
        if (from == address(this)) {
            return IERC721Receiver.onERC721Received.selector;
        }
        require(!managedPositions[tokenId].active, "Vault: Already managed");

        bool lockForever = data.length >= 32 && abi.decode(data, (bool));

        address token0; address token1; uint24 fee; int24 tickLower; int24 tickUpper; uint128 liquidity;
        (, , token0, token1, fee, tickLower, tickUpper, liquidity, , , , ) = positionManager.positions(tokenId);

        require(liquidity > 0, "Vault: Zero liquidity");
        bool validPair = (token0 == wPkoinToken && (token1 == OP_WETH || token1 == OP_DAI)) ||
                         (token1 == wPkoinToken && (token0 == OP_WETH || token0 == OP_DAI));
        require(validPair, "Vault: Unsupported pair");

        if (lockForever) {
            require(tickUpper - tickLower >= MIN_CORRIDOR_TICKS, "Vault: Permanent corridor < 100x");
        }

        managedPositions[tokenId] = ManagedPosition({
            owner: from,
            token0: token0,
            token1: token1,
            fee: fee,
            tickLower: tickLower,
            tickUpper: tickUpper,
            isPermanent: lockForever,
            active: true,
            lastRebalanceAt: uint64(block.timestamp)
        });
        allPositionIds.push(tokenId);

        emit PositionDeposited(tokenId, from, lockForever, tickLower, tickUpper, liquidity);
        return IERC721Receiver.onERC721Received.selector;
    }

    function autoRebalance(uint256 tokenId) external nonReentrant returns (uint256 newTokenId) {
        ManagedPosition storage pos = managedPositions[tokenId];
        require(pos.active, "Vault: Inactive position");
        require(block.timestamp >= uint256(pos.lastRebalanceAt) + REBALANCE_COOLDOWN, "Vault: Cooldown active");

        address poolAddr = IUniswapV3Factory(positionManager.factory()).getPool(pos.token0, pos.token1, pos.fee);
        require(poolAddr != address(0), "Vault: Pool not found");

        int24 twapTick = _getTwapTick(poolAddr);
        int24 width = pos.tickUpper - pos.tickLower;
        int24 edgeBuffer = width / 10;

        bool nearOrOutLower = twapTick <= pos.tickLower + edgeBuffer;
        bool nearOrOutUpper = twapTick >= pos.tickUpper - edgeBuffer;
        require(nearOrOutLower || nearOrOutUpper, "Vault: Price well inside corridor");

        _collectFeesInternal(tokenId, pos.owner);

        uint128 liquidity;
        (, , , , , , , liquidity, , , , ) = positionManager.positions(tokenId);
        if (liquidity > 0) {
            positionManager.decreaseLiquidity(
                INonfungiblePositionManagerFull.DecreaseLiquidityParams({
                    tokenId: tokenId,
                    liquidity: liquidity,
                    amount0Min: 0,
                    amount1Min: 0,
                    deadline: block.timestamp
                })
            );
        }

        (uint256 principal0, uint256 principal1) = positionManager.collect(
            INonfungiblePositionManagerFull.CollectParams({
                tokenId: tokenId,
                recipient: address(this),
                amount0Max: type(uint128).max,
                amount1Max: type(uint128).max
            })
        );

        uint256 total0 = principal0 + dustBalance0[tokenId];
        uint256 total1 = principal1 + dustBalance1[tokenId];
        dustBalance0[tokenId] = 0;
        dustBalance1[tokenId] = 0;

        int24 spacing = IUniswapV3Pool(poolAddr).tickSpacing();
        int24 targetWidth = pos.isPermanent && width < MIN_CORRIDOR_TICKS ? MIN_CORRIDOR_TICKS : width;
        (int24 newLower, int24 newUpper) = _computeAlignedRange(twapTick, targetWidth, spacing, pos.token0 == wPkoinToken);

        IERC20(pos.token0).forceApprove(address(positionManager), total0);
        IERC20(pos.token1).forceApprove(address(positionManager), total1);

        uint128 newLiquidity;
        uint256 used0;
        uint256 used1;
        (newTokenId, newLiquidity, used0, used1) = positionManager.mint(
            INonfungiblePositionManagerFull.MintParams({
                token0: pos.token0,
                token1: pos.token1,
                fee: pos.fee,
                tickLower: newLower,
                tickUpper: newUpper,
                amount0Desired: total0,
                amount1Desired: total1,
                amount0Min: 0,
                amount1Min: 0,
                recipient: address(this),
                deadline: block.timestamp
            })
        );

        IERC20(pos.token0).forceApprove(address(positionManager), 0);
        IERC20(pos.token1).forceApprove(address(positionManager), 0);

        dustBalance0[newTokenId] = total0 - used0;
        dustBalance1[newTokenId] = total1 - used1;

        pos.active = false;
        managedPositions[newTokenId] = ManagedPosition({
            owner: pos.owner,
            token0: pos.token0,
            token1: pos.token1,
            fee: pos.fee,
            tickLower: newLower,
            tickUpper: newUpper,
            isPermanent: pos.isPermanent,
            active: true,
            lastRebalanceAt: uint64(block.timestamp)
        });
        allPositionIds.push(newTokenId);

        emit PositionAutoRebalanced(tokenId, newTokenId, twapTick, newLower, newUpper, newLiquidity);
    }

    function withdrawUserPosition(uint256 tokenId) external nonReentrant {
        ManagedPosition storage pos = managedPositions[tokenId];
        require(pos.active, "Vault: Inactive position");
        require(!pos.isPermanent, "Vault: Permanent position cannot be withdrawn");
        require(msg.sender == pos.owner, "Vault: Not position owner");

        _collectFeesInternal(tokenId, pos.owner);
        pos.active = false;

        uint256 d0 = dustBalance0[tokenId];
        uint256 d1 = dustBalance1[tokenId];
        dustBalance0[tokenId] = 0;
        dustBalance1[tokenId] = 0;

        if (d0 > 0) IERC20(pos.token0).safeTransfer(pos.owner, d0);
        if (d1 > 0) IERC20(pos.token1).safeTransfer(pos.owner, d1);

        positionManager.safeTransferFrom(address(this), pos.owner, tokenId, "");
        emit UserPositionWithdrawn(tokenId, pos.owner);
    }

    function collectFees(uint256 tokenId) external nonReentrant returns (uint256 amount0, uint256 amount1) {
        ManagedPosition storage pos = managedPositions[tokenId];
        require(pos.active, "Vault: Inactive position");
        return _collectFeesInternal(tokenId, pos.owner);
    }

    function updatePositionFeeRecipient(uint256 tokenId, address newOwner) external {
        ManagedPosition storage pos = managedPositions[tokenId];
        require(pos.active, "Vault: Inactive position");
        require(msg.sender == pos.owner, "Vault: Only owner");
        require(newOwner != address(0), "Vault: Zero address");

        emit FeeRecipientUpdated(tokenId, pos.owner, newOwner);
        pos.owner = newOwner;
    }

    function proposeMigration(address targetVault) external returns (uint256 proposalId) {
        require(msg.sender == guardianCouncil, "Vault: Only guardian council");
        require(targetVault != address(0) && targetVault != address(this), "Vault: Invalid target");
        require(IPermanentVaultTarget(targetVault).supportsPermanentLock(), "Vault: Target not permanent vault");

        migrationNonce += 1;
        proposalId = migrationNonce;

        migrationProposals[proposalId] = MigrationProposal({
            targetVault: targetVault,
            unlockTimestamp: block.timestamp + MIGRATION_TIMELOCK,
            vetoVotes: 0,
            vetoed: false,
            executed: false
        });

        emit MigrationProposed(proposalId, targetVault, block.timestamp + MIGRATION_TIMELOCK);
    }

    function vetoMigration(uint256 proposalId) external {
        require(bridgeOracleRegistry != address(0), "Vault: No oracle registry");
        require(IBridgeQuorumOracle(bridgeOracleRegistry).isActiveValidator(msg.sender), "Vault: Not active validator");

        MigrationProposal storage prop = migrationProposals[proposalId];
        require(prop.targetVault != address(0), "Vault: Unknown proposal");
        require(!prop.executed && !prop.vetoed, "Vault: Closed proposal");
        require(block.timestamp < prop.unlockTimestamp, "Vault: Timelock expired");
        require(!hasVetoedMigration[proposalId][msg.sender], "Vault: Already vetoed");

        hasVetoedMigration[proposalId][msg.sender] = true;
        prop.vetoVotes += 1;

        uint256 activeNodes = IBridgeQuorumOracle(bridgeOracleRegistry).currentActiveCount();
        uint256 vetoThreshold = (activeNodes * 22 + 99) / 100;
        if (vetoThreshold < 5) vetoThreshold = 5;

        if (prop.vetoVotes >= vetoThreshold) {
            prop.vetoed = true;
        }

        emit MigrationVetoed(proposalId, msg.sender, prop.vetoVotes);
    }

    function executeMigration(uint256 proposalId, uint256 tokenId) external nonReentrant {
        MigrationProposal storage prop = migrationProposals[proposalId];
        require(prop.targetVault != address(0), "Vault: Unknown proposal");
        require(!prop.vetoed, "Vault: Migration vetoed by validators");
        require(block.timestamp >= prop.unlockTimestamp, "Vault: 30-day timelock active");

        ManagedPosition storage pos = managedPositions[tokenId];
        require(pos.active && pos.isPermanent, "Vault: Not active permanent position");

        _collectFeesInternal(tokenId, pos.owner);
        pos.active = false;

        uint256 d0 = dustBalance0[tokenId];
        uint256 d1 = dustBalance1[tokenId];
        dustBalance0[tokenId] = 0;
        dustBalance1[tokenId] = 0;

        if (d0 > 0) IERC20(pos.token0).safeTransfer(prop.targetVault, d0);
        if (d1 > 0) IERC20(pos.token1).safeTransfer(prop.targetVault, d1);

        positionManager.safeTransferFrom(address(this), prop.targetVault, tokenId, abi.encode(true));
        emit PositionMigrated(proposalId, tokenId, prop.targetVault);
    }

    function _collectFeesInternal(uint256 tokenId, address recipient) internal returns (uint256 amount0, uint256 amount1) {
        (amount0, amount1) = positionManager.collect(
            INonfungiblePositionManagerFull.CollectParams({
                tokenId: tokenId,
                recipient: recipient,
                amount0Max: type(uint128).max,
                amount1Max: type(uint128).max
            })
        );
        emit FeesCollected(tokenId, recipient, amount0, amount1);
    }

    function _getTwapTick(address poolAddr) internal view returns (int24) {
        uint32[] memory secondsAgos = new uint32[](2);
        secondsAgos[0] = TWAP_WINDOW;
        secondsAgos[1] = 0;

        try IUniswapV3Pool(poolAddr).observe(secondsAgos) returns (
            int56[] memory tickCumulatives,
            uint160[] memory
        ) {
            int56 delta = tickCumulatives[1] - tickCumulatives[0];
            int24 avgTick = int24(delta / int56(uint56(TWAP_WINDOW)));
            if (delta < 0 && (delta % int56(uint56(TWAP_WINDOW)) != 0)) {
                avgTick -= 1;
            }
            return avgTick;
        } catch {
            (, int24 spotTick, , , , , ) = IUniswapV3Pool(poolAddr).slot0();
            return spotTick;
        }
    }

    function _computeAlignedRange(
        int24 twapTick,
        int24 width,
        int24 spacing,
        bool wPkoinIsToken0
    ) internal pure returns (int24 tickLower, int24 tickUpper) {
        int24 rawLower;
        int24 rawUpper;
        if (wPkoinIsToken0) {
            rawLower = twapTick - (width * 15) / 100;
            rawUpper = rawLower + width;
        } else {
            rawUpper = twapTick + (width * 15) / 100;
            rawLower = rawUpper - width;
        }

        tickLower = (rawLower / spacing) * spacing;
        tickUpper = (rawUpper / spacing) * spacing;
        if (tickUpper <= tickLower) {
            tickUpper = tickLower + spacing;
        }
    }

    function getPositionsCount() external view returns (uint256) {
        return allPositionIds.length;
    }

    function getVaultPositionsSummary()
        external
        view
        returns (
            uint256 permanentCount,
            uint256 userCount,
            uint256 permanentLiquiditySum
        )
    {
        uint256 len = allPositionIds.length;
        for (uint256 i = 0; i < len; i++) {
            uint256 tid = allPositionIds[i];
            ManagedPosition storage pos = managedPositions[tid];
            if (!pos.active) continue;
            if (pos.isPermanent) {
                permanentCount += 1;
                uint128 liq;
                (, , , , , , , liq, , , , ) = positionManager.positions(tid);
                permanentLiquiditySum += uint256(liq);
            } else {
                userCount += 1;
            }
        }
    }
}
