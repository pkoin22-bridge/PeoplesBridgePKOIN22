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

    function test_DaoGovernance55Quorum22VetoAndVoteRevoke() public {
        // 1. Предложение снизить комиссию моста в Optimism до 0.00%
        vm.prank(vm.addr(1001));
        uint256 pFee = bridge.submitDaoProposal(1, 0, address(0), "Set Optimism bridge fee to 0.00%");

        // Нода #2 голосует и отзывает случайный голос
        vm.prank(vm.addr(1002));
        bridge.voteDaoProposal(pFee);
        vm.prank(vm.addr(1002));
        bridge.revokeDaoVote(pFee);

        // Набираем 55% от 25 нод = 14 голосов (нода #1 уже проголосовала при создании, добавляем #2..#14)
        for (uint256 i = 2; i <= 14; i++) {
            vm.prank(vm.addr(1000 + i));
            bridge.voteDaoProposal(pFee);
        }

        // 15-я нода получает отказ: кворум уже набран
        vm.prank(vm.addr(1015));
        vm.expectRevert("Bridge: Quorum already reached");
        bridge.voteDaoProposal(pFee);

        // До истечения 7 дней активация заблокирована
        vm.expectRevert("Bridge: 7-day timelock active");
        bridge.executeDaoProposal(pFee);

        vm.warp(block.timestamp + 7 days + 1);
        bridge.executeDaoProposal(pFee);
        assertEq(bridge.currentCommissionBps(), 0);

        // 2. Архитектурное предложение + блокирующее вето 22% (6 голосов из 25 нод) + отзыв случайного вето
        address nextModule = makeAddr("v2ArchitectureModule");
        vm.prank(vm.addr(1001));
        uint256 pArch = bridge.submitDaoProposal(3, 2, nextModule, "Upgrade bridge cross-chain module");

        for (uint256 i = 2; i <= 14; i++) {
            vm.prank(vm.addr(1000 + i));
            bridge.voteDaoProposal(pArch);
        }

        // Нода #15 накладывает вето и отзывает случайное нажатие, затем #15..#20 (6 нод = 22%) накладывают вето
        vm.prank(vm.addr(1015));
        bridge.vetoDaoProposal(pArch);
        vm.prank(vm.addr(1015));
        bridge.revokeDaoVeto(pArch);

        for (uint256 i = 15; i <= 20; i++) {
            vm.prank(vm.addr(1000 + i));
            bridge.vetoDaoProposal(pArch);
        }

        vm.warp(block.timestamp + 7 days + 1);
        vm.expectRevert("Bridge: Not ready or vetoed");
        bridge.executeDaoProposal(pArch);
    }

    function test_DaoSplitRatioBoundsAndGeneralProposal() public {
        address node1 = vm.addr(1001);

        // Защита границ: комиссия > 500 bps (5%) и доля нод > 10000 bps (100%) отклоняются
        vm.startPrank(node1);
        vm.expectRevert("Bridge: Fee out of bounds (0.00%-5.00%)");
        bridge.submitDaoProposal(1, 501, address(0), "Invalid fee > 5%");

        vm.expectRevert("Bridge: Share out of bounds (0-10000 bps)");
        bridge.submitDaoProposal(2, 10001, address(0), "Invalid split > 100%");

        // Предложение Тип 2: изменить пропорцию 80/20 на 75% пулу / 25% нодам (2500 bps)
        uint256 pSplit = bridge.submitDaoProposal(2, 2500, address(0), "Set pool/nodes split to 75/25");
        // Общий вопрос Тип 0
        uint256 pGen = bridge.submitDaoProposal(0, 0, address(0), "Ratify Bastyon community charter");
        vm.stopPrank();

        for (uint256 i = 2; i <= 14; i++) {
            vm.startPrank(vm.addr(1000 + i));
            bridge.voteDaoProposal(pSplit);
            bridge.voteDaoProposal(pGen);
            vm.stopPrank();
        }

        vm.warp(block.timestamp + 7 days + 1);
        bridge.executeDaoProposal(pSplit);
        bridge.executeDaoProposal(pGen);

        assertEq(bridge.currentNodeRewardShareBps(), 2500);

        // Повторное исполнение невозможно
        vm.expectRevert("Bridge: Not ready or vetoed");
        bridge.executeDaoProposal(pSplit);
    }

    function test_EmergencyPauseGradualCooldownAndReset() public {
        address spammer = vm.addr(1001);
        vm.prank(spammer);
        vm.expectRevert("Bridge: 44-day node tenure required");
        bridge.triggerEmergencyFreeze();

        vm.warp(block.timestamp + 44 days + 1);
        assertEq(bridge.getPauseCooldown(spammer), 0);

        // 1. Обоснованная тревога: мгновенная пауза -> причина в 1ч -> подтверждение 22 другими нодами -> сброс
        vm.prank(spammer);
        uint256 realId = bridge.triggerEmergencyFreeze();
        assertTrue(bridge.mintFrozen());

        vm.prank(spammer);
        vm.expectRevert("Bridge: Invalid voter");
        bridge.approvePauseProposal(realId);

        vm.prank(spammer);
        bridge.submitPauseReason(realId, "Verified critical Z-gateway discrepancy");

        for (uint256 k = 2; k <= 23; k++) {
            vm.prank(vm.addr(1000 + k));
            bridge.approvePauseProposal(realId);
        }
        assertEq(bridge.falseAlarmCount(spammer), 0);
        assertEq(bridge.getPauseCooldown(spammer), 0);

        // Разблокировка моста кворумом 22 других нод
        vm.prank(vm.addr(1002));
        uint256 unfreezeId = bridge.submitPauseProposal(false, "Resolved");
        for (uint256 k = 3; k <= 23; k++) {
            vm.prank(vm.addr(1000 + k));
            bridge.approvePauseProposal(unfreezeId);
        }
        assertFalse(bridge.mintFrozen());

        // 2. Лестница 4 ложных тревог (24ч -> 3д -> 7д -> 30д) + 5-я: конфискация залога в газовый фонд моста
        uint256[4] memory cd = [uint256(24 hours), 3 days, 7 days, 44 days];
        for (uint256 step = 0; step < 4; step++) {
            vm.prank(spammer);
            bridge.triggerEmergencyFreeze();
            assertEq(bridge.getPauseCooldown(spammer), cd[step]);

            vm.prank(vm.addr(1002));
            uint256 uf = bridge.submitPauseProposal(false, "False alarm unfreeze");
            for (uint256 k = 3; k <= 23; k++) {
                vm.prank(vm.addr(1000 + k));
                bridge.approvePauseProposal(uf);
            }
            vm.warp(block.timestamp + cd[step] + 1);
        }

        // 5-я неподтверждённая тревога конфискует 0.01 ETH в gasPoolBalance и разрешает внести залог заново
        uint256 gasBefore = bridge.gasPoolBalance();
        vm.prank(spammer);
        bridge.triggerEmergencyFreeze();
        vm.prank(vm.addr(1002));
        uint256 uf5 = bridge.submitPauseProposal(false, "5th false alarm");
        for (uint256 k = 3; k <= 23; k++) {
            vm.prank(vm.addr(1000 + k));
            bridge.approvePauseProposal(uf5);
        }
        assertEq(bridge.gasPoolBalance(), gasBefore + 0.01 ether);

        // Может внести залог заново, но снова нужен 30-дневный стаж
        vm.prank(spammer);
        bridge.registerNode{value: 0.01 ether}(keccak256("HWID_NODE_1"));
        vm.prank(spammer);
        vm.expectRevert("Bridge: 44-day node tenure required");
        bridge.triggerEmergencyFreeze();
    }
}
