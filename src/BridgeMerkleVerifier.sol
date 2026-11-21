// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {BridgeNodeRegistry} from "./BridgeNodeRegistry.sol";

abstract contract BridgeMerkleVerifier is BridgeNodeRegistry {
    function roundIdFromBlockHeight(uint32 _blockHeight) public pure returns (uint256) {
        return uint256(_blockHeight) / EPOCH_LENGTH_BLOCKS;
    }

    function requiredVotesFromSnapshot(uint256 _roundId) public view returns (uint256) {
        uint256 active = roundValidatorCount[_roundId];
        uint256 req = (active * 22) / 100;
        if (req < 22) return 22;
        if (req > 55) return 55;
        return req;
    }

    function submitBlockRoot(
        uint32 _blockHeight,
        bytes32 _root,
        uint256 _roundId
    ) external onlyOracleMirror {
        require(_root != bytes32(0), "Bridge: Empty root");
        require(blockRootPocketcoin[_blockHeight] == bytes32(0), "Bridge: Root already set");
        require(_roundId == roundIdFromBlockHeight(_blockHeight), "Bridge: Invalid roundId");

        blockRootPocketcoin[_blockHeight] = _root;
        if (roundValidatorCount[_roundId] == 0) {
            roundValidatorCount[_roundId] = currentActiveCount;
        }

        emit BlockRootSubmitted(_blockHeight, _root, _roundId, roundValidatorCount[_roundId]);
    }

    function computeRoot(
        bytes32 _txHashLE,
        address _recipient,
        uint256 _amount,
        uint256 _leafIndex,
        bytes32[] calldata _merkleProof
    ) public pure returns (bytes32) {
        bytes32 cur = sha256(abi.encodePacked(sha256(abi.encodePacked(_txHashLE, _recipient, _amount))));

        for (uint256 i = 0; i < _merkleProof.length; i++) {
            bytes32 sibling = _merkleProof[i];
            if (((_leafIndex >> i) & 1) == 0) {
                cur = sha256(abi.encodePacked(sha256(abi.encodePacked(cur, sibling))));
            } else {
                cur = sha256(abi.encodePacked(sha256(abi.encodePacked(sibling, cur))));
            }
        }
        return cur;
    }
}
