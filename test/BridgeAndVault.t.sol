// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Test} from "forge-std/Test.sol";
import {PeoplesBridgePKOIN22} from "../src/PeoplesBridgePKOIN22.sol";
import {BridgeStorageAndEvents} from "../src/BridgeStorageAndEvents.sol";
import {NoWithdrawLiquidityVault} from "../src/NoWithdrawLiquidityVault.sol";
import {MockPositionManager, BastyonMerkleHelper} from "./MocksAndHelpers.sol";

contract BridgeAndVaultTest is Test {
    PeoplesBridgePKOIN22 public bridge;
    NoWithdrawLiquidityVault public vault;
    MockPositionManager public posManager;

    address public oracleMirror = makeAddr("oracleMirror");
    address public feeCollector = makeAddr("quartetTreasury");
    address public userAlice = makeAddr("alice");
    address public hackerNode = makeAddr("hackerNode");

    bytes32 public constant BASTYON_GENESIS = keccak256("BASTYON_MAINNET_GENESIS");
    uint256 public constant NODE_COUNT = 25;

    function setUp() public {
        bridge = new PeoplesBridgePKOIN22(oracleMirror, feeCollector, BASTYON_GENESIS);
        posManager = new MockPositionManager();
        vault = new NoWithdrawLiquidityVault(address(posManager), address(bridge), feeCollector);

        vm.deal(address(this), 10 ether);
        bridge.depositGasFund{value: 5 ether}();

        for (uint256 i = 1; i <= NODE_COUNT; i++) {
            address nodeAddr = vm.addr(1000 + i);
            bytes32 hwid = keccak256(abi.encodePacked("HWID_NODE_", i));
            vm.deal(nodeAddr, 1 ether);
            vm.prank(nodeAddr);
            bridge.registerNode{value: 0.01 ether}(hwid);
        }
    }

    function test_FullDepositAndMerkleQuorumMint() public {
        uint32 blockHeight = 2_500_050;
        uint256 roundId = bridge.roundIdFromBlockHeight(blockHeight);

        bytes32 txHashAliceLE = keccak256("BASTYON_TX_ALICE_LE");
        uint256 amountAlice = 1000 * 10**18;
        bytes32 leaf0 = BastyonMerkleHelper.makeLeaf(txHashAliceLE, userAlice, amountAlice);
        bytes32 leaf1 = keccak256("OTHER_BRIDGE_TX_LEAF");
        bytes32 merkleRoot = BastyonMerkleHelper.hashPair(leaf0, leaf1);

        vm.prank(oracleMirror);
        bridge.submitBlockRoot(blockHeight, merkleRoot, roundId);

        bytes32[] memory proof = new bytes32[](1);
        assembly { mstore(add(proof, 32), leaf1) }

        for (uint256 i = 1; i <= 22; i++) {
            address nodeAddr = vm.addr(1000 + i);
            vm.prank(nodeAddr);
            bridge.processBridgeTransfer(txHashAliceLE, blockHeight, 0, proof, userAlice, amountAlice, roundId);
        }

        assertEq(bridge.balanceOf(userAlice), 997 * 10**18);
        assertEq(bridge.balanceOf(feeCollector), (0.6 ether + 20));
    }

    function test_NoRevertSlashingOnFakeProof() public {
        vm.deal(hackerNode, 1 ether);
        bytes32 hackerHwid = keccak256("HACKER_HWID");
        vm.prank(hackerNode);
        bridge.registerNode{value: 0.01 ether}(hackerHwid);

        uint256 activeBefore = bridge.currentActiveCount();
        uint256 gasPoolBefore = bridge.gasPoolBalance();

        uint32 blockHeight = 2_500_060;
        uint256 roundId = bridge.roundIdFromBlockHeight(blockHeight);
        bytes32 txHashLE = keccak256("REAL_TX");
        bytes32 realLeaf = BastyonMerkleHelper.makeLeaf(txHashLE, userAlice, 100 * 10**18);
        bytes32 root = BastyonMerkleHelper.hashPair(realLeaf, bytes32(uint256(1)));

        vm.prank(oracleMirror);
        bridge.submitBlockRoot(blockHeight, root, roundId);

        bytes32[] memory proof = new bytes32[](1);
        assembly { mstore(add(proof, 32), 1) }

        vm.prank(hackerNode);
        bridge.processBridgeTransfer(txHashLE, blockHeight, 0, proof, hackerNode, 100 * 10**18, roundId);

        (BridgeStorageAndEvents.NodeStatus status, , uint256 dep, ) = bridge.nodes(hackerNode);
        assertEq(uint256(status), uint256(0));
        assertEq(dep, 0);
        assertTrue(bridge.usedHWIDs(hackerHwid));
        assertEq(bridge.currentActiveCount(), activeBefore - 1);
        assertEq(bridge.gasPoolBalance(), gasPoolBefore + 0.01 ether);
    }

    function test_BurnAndReleaseToBastyon() public {
        test_FullDepositAndMerkleQuorumMint();

        vm.prank(userAlice);
        bridge.burnAndRelease(500 * 10**18, "PGdCA2QDKKdNLgBupMwM8wJ61wDs7PX2nQ");

        assertEq(bridge.balanceOf(userAlice), 497 * 10**18);
        assertEq(bridge.releaseNonce(), 1);
    }

    function test_LiquidityVaultLocksForeverAndCollectsFees() public {
        uint256 tokenId = 777;
        address opWeth = vault.OP_WETH();

        posManager.mintMockPosition(address(this), tokenId, address(bridge), opWeth, 6_000_000 * 10**18);
        posManager.safeTransferFrom(address(this), address(vault), tokenId);

        assertEq(posManager.ownerOf(tokenId), address(vault));
        assertTrue(vault.isPositionLocked(tokenId));

        uint256 badTokenId = 888;
        address fakeUsdt = makeAddr("fakeUSDT");
        posManager.mintMockPosition(address(this), badTokenId, address(bridge), fakeUsdt, 1000 * 10**18);
        vm.expectRevert("Vault: Only wPKOIN/WETH or wPKOIN/DAI allowed");
        posManager.safeTransferFrom(address(this), address(vault), badTokenId);

        posManager.accrueMockFees(tokenId, 1500 * 10**18, 2 ether);
        (uint256 fee0, uint256 fee1) = vault.collectFees(tokenId);
        assertEq(fee0, 1500 * 10**18);
        assertEq(fee1, 2 ether);
    }
}
