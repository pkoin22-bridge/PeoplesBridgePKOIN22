// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {BridgeStorageAndEvents} from "./BridgeStorageAndEvents.sol";

abstract contract BridgeNodeRegistry is BridgeStorageAndEvents, ReentrancyGuard {
    function registerNode(bytes32 _hwid) external payable {
        require(_hwid != bytes32(0), "Bridge: Invalid HWID");
        require(!usedHWIDs[_hwid], "Bridge: HWID already active");
        require(
            nodes[msg.sender].status == NodeStatus.None || nodes[msg.sender].status == NodeStatus.Exited,
            "Bridge: Invalid node state"
        );
        require(msg.value == REGISTRATION_DEPOSIT, "Bridge: Exact 0.01 ETH required");

        nodes[msg.sender] = NodeInfo({
            status: NodeStatus.Active,
            hwid: _hwid,
            deposit: msg.value,
            leavingUnlockBlock: 0
        });

        usedHWIDs[_hwid] = true;
        nodeRegisteredAt[msg.sender] = block.timestamp;
        lockedNodeDeposits += msg.value;
        currentActiveCount += 1;

        emit NodeRegistered(msg.sender, _hwid);
    }

    function exitBridgeInitiate() external onlyActiveNode {
        NodeInfo storage node = nodes[msg.sender];
        node.status = NodeStatus.Leaving;
        node.leavingUnlockBlock = block.number + EXIT_TIMELOCK_BLOCKS;
        currentActiveCount -= 1;

        emit NodeExitInitiated(msg.sender, node.leavingUnlockBlock);
    }

    function exitBridgeWithdrawDeposit() external nonReentrant {
        NodeInfo storage node = nodes[msg.sender];
        require(node.status == NodeStatus.Leaving, "Bridge: Not in Leaving state");
        require(block.number >= node.leavingUnlockBlock, "Bridge: Timelock active");

        uint256 refund = node.deposit;
        bytes32 hwid = node.hwid;

        node.status = NodeStatus.Exited;
        node.deposit = 0;
        usedHWIDs[hwid] = false;
        nodeRegisteredAt[msg.sender] = 0;
        lockedNodeDeposits -= refund;

        (bool ok, ) = payable(msg.sender).call{value: refund}("");
        require(ok, "Bridge: Deposit refund failed");

        emit NodeExited(msg.sender, refund);
    }

    function _slashNodeNoRevert(address _maliciousNode, bytes32 _voteKey) internal {
        NodeInfo storage node = nodes[_maliciousNode];
        if (node.status == NodeStatus.Active) {
            uint256 forfeitedDeposit = node.deposit;
            node.status = NodeStatus.None;
            node.deposit = 0;
            currentActiveCount -= 1;

            lockedNodeDeposits -= forfeitedDeposit;
            gasPoolBalance += forfeitedDeposit;
            accGasCompensation[_maliciousNode] = 0;

            emit NodeSlashed(_maliciousNode, _voteKey, forfeitedDeposit);
        }
    }

    function _slashFalseAlarmDeposit(address _node, uint256 _propId) internal {
        NodeInfo storage node = nodes[_node];
        if (node.status == NodeStatus.Active || node.status == NodeStatus.Leaving) {
            uint256 forfeitedDeposit = node.deposit;
            bytes32 hwid = node.hwid;
            if (node.status == NodeStatus.Active) {
                currentActiveCount -= 1;
            }
            node.status = NodeStatus.None;
            node.deposit = 0;
            usedHWIDs[hwid] = false;
            nodeRegisteredAt[_node] = 0;

            lockedNodeDeposits -= forfeitedDeposit;
            gasPoolBalance += forfeitedDeposit;
            accGasCompensation[_node] = 0;

            emit PauseFalseAlarmSlashed(_node, _propId, forfeitedDeposit);
        }
    }

    function _accrueGasCompensation(address _validator) internal {
        uint256 baseFee = block.basefee > MAX_BASEFEE_LIMIT ? MAX_BASEFEE_LIMIT : block.basefee;
        accGasCompensation[_validator] += GAS_COMPENSATION_UNITS * baseFee;
    }

    function depositGasFund() external payable {
        require(msg.value > 0, "Bridge: Zero ETH");
        gasPoolBalance += msg.value;
        emit GasFundDeposited(msg.sender, msg.value);
    }

    function claimGasCompensation() external nonReentrant onlyActiveNode {
        uint256 amount = accGasCompensation[msg.sender];
        require(amount > 0, "Bridge: Nothing to claim");
        require(gasPoolBalance >= amount, "Bridge: Insufficient gas fund");

        accGasCompensation[msg.sender] = 0;
        gasPoolBalance -= amount;

        (bool ok, ) = payable(msg.sender).call{value: amount}("");
        require(ok, "Bridge: ETH payout failed");

        emit GasCompensationClaimed(msg.sender, amount);
    }
}
