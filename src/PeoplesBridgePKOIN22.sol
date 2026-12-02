// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {ERC20} from "@openzeppelin/contracts/token/ERC20/ERC20.sol";
import {ERC20Burnable} from "@openzeppelin/contracts/token/ERC20/extensions/ERC20Burnable.sol";
import {BridgeMerkleVerifier} from "./BridgeMerkleVerifier.sol";

contract PeoplesBridgePKOIN22 is ERC20, ERC20Burnable, BridgeMerkleVerifier {
    constructor(
        address _oracleMirror,
        address _feeCollector,
        bytes32 _bastyonGenesisHash
    ) ERC20("People's PKOIN22", "PKOIN22") {
        require(_oracleMirror != address(0), "Bridge: Invalid oracle");
        require(_feeCollector != address(0), "Bridge: Invalid fee collector");
        require(_bastyonGenesisHash != bytes32(0), "Bridge: Invalid genesis");

        oracleMirror = _oracleMirror;
        feeCollector = _feeCollector;
        BASTYON_NETWORK_ID = keccak256(abi.encodePacked(_bastyonGenesisHash));
        DEPLOY_TIMESTAMP = block.timestamp;
    }

    function processBridgeTransfer(
        bytes32 _txHashLE,
        uint32 _blockHeight,
        uint256 _leafIndex,
        bytes32[] calldata _merkleProof,
        address _recipient,
        uint256 _amount,
        uint256 _roundId
    ) external nonReentrant onlyActiveNode {
        require(_roundId == roundIdFromBlockHeight(_blockHeight), "Bridge: Invalid roundId");
        bytes32 publishedRoot = blockRootPocketcoin[_blockHeight];
        require(publishedRoot != bytes32(0), "Bridge: Block root not published");
        require(_recipient != address(0), "Bridge: Zero recipient");
        require(_amount > 0 && _amount <= MAX_SAFE_AMOUNT, "Bridge: Invalid amount");

        bytes32 voteKey = keccak256(
            abi.encodePacked(
                _txHashLE,
                _blockHeight,
                _recipient,
                _amount,
                block.chainid,
                BASTYON_NETWORK_ID,
                "PKOIN22_V1"
            )
        );

        if (finalizedTransfers[voteKey]) return;
        require(!hasVoted[voteKey][msg.sender], "Bridge: Double vote");

        bytes32 computed = computeRoot(_txHashLE, _recipient, _amount, _leafIndex, _merkleProof);
        if (computed != publishedRoot) {
            _slashNodeNoRevert(msg.sender, voteKey);
            return;
        }

        hasVoted[voteKey][msg.sender] = true;
        transferSigners[voteKey].push(msg.sender);
        voteCounters[voteKey] += 1;
        _accrueGasCompensation(msg.sender);

        uint256 reqVotes = requiredVotesFromSnapshot(_roundId);
        emit VoteCast(voteKey, msg.sender, voteCounters[voteKey], reqVotes);

        if (voteCounters[voteKey] >= reqVotes) {
            finalizedTransfers[voteKey] = true;
            if (mintFrozen) {
                pendingMints[voteKey] = PendingMint({recipient: _recipient, amount: _amount, exists: true});
                emit TransferQueued(voteKey, _recipient, _amount);
            } else {
                _executeMintWithFee(voteKey, _txHashLE, _recipient, _amount);
            }
        }
    }

    uint256 public constant DAILY_MINT_LIMIT = 500_000 ether;
    uint256 public mintWindowStart;
    uint256 public mintedInWindow;

    function _executeMintWithFee(bytes32 _voteKey, bytes32 _txHashLE, address _recipient, uint256 _amount) internal {
        require(totalSupply() + _amount <= MAX_SUPPLY, "Bridge: Total emission cap exceeded");
        uint256 commission = 0;
        bool pioneerFree = isLiquidityPioneer[_recipient] && (block.timestamp <= DEPLOY_TIMESTAMP + PIONEER_DISCOUNT_PERIOD);

        if (!pioneerFree) {
            if (block.timestamp >= mintWindowStart + 1 days) {
                mintWindowStart = block.timestamp;
                mintedInWindow = 0;
            }
            require(mintedInWindow + _amount <= DAILY_MINT_LIMIT, "Bridge: Daily mint rate limit exceeded");
            mintedInWindow += _amount;
        }

        if (!pioneerFree) {
            commission = (_amount * BASE_COMMISSION_BPS) / 10_000;
            if (commission < MIN_COMMISSION) commission = MIN_COMMISSION;
            if (commission > MAX_COMMISSION) commission = MAX_COMMISSION;
            if (commission > _amount) commission = _amount;
        }

        uint256 netAmount = _amount - commission;
        if (netAmount > 0) _mint(_recipient, netAmount);

        if (commission > 0) {
            address[] storage signers = transferSigners[_voteKey];
            uint256 count = signers.length;
            uint256 nodesPool = (commission * NODE_REWARD_SHARE_BPS) / 10_000;
            uint256 perNode = count > 0 ? nodesPool / count : 0;
            uint256 distributed = perNode * count;

            for (uint256 i = 0; i < count; i++) {
                accNodeRewards[signers[i]] += perNode;
            }

            uint256 treasuryShare = commission - distributed;
            if (treasuryShare > 0) _mint(feeCollector, treasuryShare);
        }

        emit TransferFinalized(_voteKey, _txHashLE, _recipient, netAmount, commission);
    }

    function claimNodeRewards() external nonReentrant onlyActiveNode {
        uint256 reward = accNodeRewards[msg.sender];
        require(reward > 0, "Bridge: No rewards to claim");
        accNodeRewards[msg.sender] = 0;
        _mint(msg.sender, reward);
        emit NodeRewardsClaimed(msg.sender, reward);
    }

    function setLiquidityPioneers(address[] calldata _pioneers, bool _status) external {
        require(msg.sender == oracleMirror || msg.sender == feeCollector, "Bridge: Unauthorized");
        for (uint256 i = 0; i < _pioneers.length; i++) {
            isLiquidityPioneer[_pioneers[i]] = _status;
            emit LiquidityPioneerUpdated(_pioneers[i], _status);
        }
    }

    function burnAndRelease(uint256 _amount, string calldata _bastyonAddress) external nonReentrant {
        require(!mintFrozen, "Bridge: Bridge is frozen");
        require(_amount >= MIN_COMMISSION * 10, "Bridge: Amount below minimum");

        bytes calldata addrBytes = bytes(_bastyonAddress);
        require(addrBytes.length >= 26 && addrBytes.length <= 35, "Bridge: Invalid Bastyon address length");
        bytes1 prefix = bytes1(addrBytes);
        require(prefix == bytes1("P") || prefix == bytes1("Z"), "Bridge: Invalid Bastyon address prefix");

        _burn(msg.sender, _amount);
        uint256 currentNonce = ++releaseNonce;

        emit ReleaseRequested(currentNonce, msg.sender, _amount, _bastyonAddress);
    }

    function submitPauseProposal(bool _freeze) external onlyActiveNode returns (uint256) {
        uint256 propId = ++pauseProposalNonce;
        pauseProposals[propId] = PauseProposal({pauseAction: _freeze, votesCount: 1, isExecuted: false});
        hasVotedPause[propId][msg.sender] = true;
        return propId;
    }

    function approvePauseProposal(uint256 _propId) external onlyActiveNode {
        PauseProposal storage prop = pauseProposals[_propId];
        require(!prop.isExecuted, "Bridge: Already executed");
        require(!hasVotedPause[_propId][msg.sender], "Bridge: Already voted");

        hasVotedPause[_propId][msg.sender] = true;
        prop.votesCount += 1;

        uint256 req = (currentActiveCount * 22) / 100;
        if (req < 22) req = 22;
        if (req > 55) req = 55;

        if (prop.votesCount >= req) {
            prop.isExecuted = true;
            mintFrozen = prop.pauseAction;
            emit CircuitBreakerUpdated(mintFrozen);
        }
    }

    function sweepPendingMints(bytes32[] calldata _voteKeys) external nonReentrant {
        require(!mintFrozen, "Bridge: Still frozen");
        for (uint256 i = 0; i < _voteKeys.length; i++) {
            bytes32 key = _voteKeys[i];
            PendingMint memory pm = pendingMints[key];
            if (pm.exists) {
                delete pendingMints[key];
                _executeMintWithFee(key, bytes32(0), pm.recipient, pm.amount);
                emit PendingMintSwept(key, pm.recipient, pm.amount);
            }
        }
    }
}
