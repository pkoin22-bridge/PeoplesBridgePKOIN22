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
        currentCommissionBps = BASE_COMMISSION_BPS;
        currentNodeRewardShareBps = NODE_REWARD_SHARE_BPS;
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

        if (!pioneerFree && currentCommissionBps > 0) {
            commission = (_amount * currentCommissionBps) / 10_000;
            if (commission < MIN_COMMISSION) commission = MIN_COMMISSION;
            if (commission > MAX_COMMISSION) commission = MAX_COMMISSION;
            if (commission > _amount) commission = _amount;
        }

        uint256 netAmount = _amount - commission;
        if (netAmount > 0) _mint(_recipient, netAmount);

        if (commission > 0) {
            address[] storage signers = transferSigners[_voteKey];
            uint256 count = signers.length;
            uint256 nodesPool = (commission * currentNodeRewardShareBps) / 10_000;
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

    function getPauseCooldown(address _node) public view returns (uint256) {
        uint256 strikes = falseAlarmCount[_node];
        uint256 prevId = lastPauseProposalId[_node];
        if (prevId > 0 && !pauseProposals[prevId].isExecuted) {
            strikes += 1;
        }
        if (strikes == 0) return 24 hours;
        if (strikes == 1) return 3 days;
        if (strikes == 2) return 7 days;
        if (strikes == 3) return 14 days;
        if (strikes == 4) return 21 days;
        uint256 months = strikes - 4;
        if (months >= 12) return 365 days;
        return months * 30 days;
    }

    function submitPauseProposal(bool _freeze, string calldata _reason) external onlyActiveNode returns (uint256) {
        require(bytes(_reason).length > 0 && bytes(_reason).length <= 256, "Bridge: Pause reason required (1..256 chars)");
        if (pauseProposalNonce > 0) {
            PauseProposal storage prev = pauseProposals[pauseProposalNonce];
            require(prev.isExecuted || block.timestamp >= prev.createdAt + PAUSE_WINDOW, "Bridge: Active pause proposal < 24h");
        }
        uint256 cooldown = getPauseCooldown(msg.sender);
        require(
            lastPauseProposalAt[msg.sender] == 0 || block.timestamp >= lastPauseProposalAt[msg.sender] + cooldown,
            "Bridge: Pause proposal cooldown active"
        );
        uint256 prevOwnId = lastPauseProposalId[msg.sender];
        if (prevOwnId > 0 && !pauseProposals[prevOwnId].isExecuted) {
            falseAlarmCount[msg.sender] += 1;
        }

        lastPauseProposalAt[msg.sender] = block.timestamp;
        uint256 propId = ++pauseProposalNonce;
        lastPauseProposalId[msg.sender] = propId;
        pauseProposals[propId] = PauseProposal({
            pauseAction: _freeze,
            createdAt: block.timestamp,
            votesCount: 1,
            isExecuted: false,
            reason: _reason,
            proposer: msg.sender
        });
        hasVotedPause[propId][msg.sender] = true;
        emit PauseProposalSubmitted(propId, _freeze, msg.sender, _reason);
        return propId;
    }

    function approvePauseProposal(uint256 _propId) external onlyActiveNode {
        PauseProposal storage prop = pauseProposals[_propId];
        require(!prop.isExecuted, "Bridge: Already executed");
        require(block.timestamp < prop.createdAt + PAUSE_WINDOW, "Bridge: Pause proposal expired (>24h)");
        require(!hasVotedPause[_propId][msg.sender], "Bridge: Already voted");

        hasVotedPause[_propId][msg.sender] = true;
        prop.votesCount += 1;

        uint256 req = (currentActiveCount * 22) / 100;
        if (req < 22) req = 22;
        if (req > 55) req = 55;

        if (prop.votesCount >= req) {
            prop.isExecuted = true;
            if (prop.proposer != address(0)) {
                falseAlarmCount[prop.proposer] = 0;
            }
            mintFrozen = prop.pauseAction;
            emit CircuitBreakerUpdated(mintFrozen);
        }
    }


    function submitDaoProposal(
        uint8 _pType,
        uint256 _newValue,
        address _targetAddress,
        string calldata _description
    ) external onlyActiveNode returns (uint256) {
        require(_pType <= uint8(DaoProposalType.ArchitectureUpgrade), "Bridge: Invalid proposal type");
        require(bytes(_description).length > 0 && bytes(_description).length <= 256, "Bridge: Invalid description");

        DaoProposalType pType = DaoProposalType(_pType);
        if (pType == DaoProposalType.CommissionRate) {
            require(_newValue >= MIN_COMMISSION_BPS && _newValue <= MAX_COMMISSION_BPS, "Bridge: Fee out of bounds (0.00%-5.00%)");
        } else if (pType == DaoProposalType.RewardShareSplit) {
            require(_newValue <= 10_000, "Bridge: Share out of bounds (0-10000 bps)");
        }

        uint256 propId = ++daoProposalNonce;
        daoProposals[propId] = DaoProposal({
            pType: pType,
            newValue: _newValue,
            targetAddress: _targetAddress,
            description: _description,
            proposer: msg.sender,
            votesCount: 1,
            vetoCount: 0,
            quorumReachedAt: 0,
            approved: false,
            vetoed: false,
            executed: false
        });
        hasVotedDao[propId][msg.sender] = true;

        uint256 req = _daoQuorumVotes();
        emit DaoProposalSubmitted(propId, _pType, _newValue, _targetAddress, msg.sender, _description);
        emit DaoProposalVoted(propId, msg.sender, 1, req);

        if (1 >= req) {
            daoProposals[propId].approved = true;
            daoProposals[propId].quorumReachedAt = block.timestamp;
            emit DaoQuorumReached(propId, 1, block.timestamp + DAO_TIMELOCK);
        }
        return propId;
    }

    function voteDaoProposal(uint256 _propId) external onlyActiveNode {
        DaoProposal storage prop = daoProposals[_propId];
        require(prop.proposer != address(0), "Bridge: Unknown proposal");
        require(!prop.approved && !prop.vetoed && !prop.executed, "Bridge: Quorum already reached");
        require(!hasVotedDao[_propId][msg.sender], "Bridge: Already voted");

        hasVotedDao[_propId][msg.sender] = true;
        prop.votesCount += 1;

        uint256 req = _daoQuorumVotes();
        emit DaoProposalVoted(_propId, msg.sender, prop.votesCount, req);

        if (prop.votesCount >= req) {
            prop.approved = true;
            prop.quorumReachedAt = block.timestamp;
            emit DaoQuorumReached(_propId, prop.votesCount, block.timestamp + DAO_TIMELOCK);
        }
    }

    function revokeDaoVote(uint256 _propId) external onlyActiveNode {
        DaoProposal storage prop = daoProposals[_propId];
        require(prop.proposer != address(0), "Bridge: Unknown proposal");
        require(!prop.approved && !prop.vetoed && !prop.executed, "Bridge: Voting already closed");
        require(hasVotedDao[_propId][msg.sender], "Bridge: Not voted yet");

        hasVotedDao[_propId][msg.sender] = false;
        prop.votesCount -= 1;
        emit DaoVoteRevoked(_propId, msg.sender, prop.votesCount);
    }

    function vetoDaoProposal(uint256 _propId) external onlyActiveNode {
        DaoProposal storage prop = daoProposals[_propId];
        require(prop.proposer != address(0), "Bridge: Unknown proposal");
        require(prop.approved && !prop.vetoed && !prop.executed, "Bridge: Not in veto timelock window");
        require(block.timestamp < prop.quorumReachedAt + DAO_TIMELOCK, "Bridge: 7-day veto window expired");
        require(!hasVetoedDao[_propId][msg.sender], "Bridge: Already vetoed");

        hasVetoedDao[_propId][msg.sender] = true;
        prop.vetoCount += 1;

        uint256 reqVeto = _daoVetoVotes();
        if (prop.vetoCount >= reqVeto) {
            prop.vetoed = true;
        }
        emit DaoProposalVetoed(_propId, msg.sender, prop.vetoCount, reqVeto, prop.vetoed);
    }

    function revokeDaoVeto(uint256 _propId) external onlyActiveNode {
        DaoProposal storage prop = daoProposals[_propId];
        require(prop.proposer != address(0), "Bridge: Unknown proposal");
        require(prop.approved && !prop.vetoed && !prop.executed, "Bridge: Veto window closed");
        require(hasVetoedDao[_propId][msg.sender], "Bridge: Not vetoed yet");

        hasVetoedDao[_propId][msg.sender] = false;
        prop.vetoCount -= 1;
        emit DaoVetoRevoked(_propId, msg.sender, prop.vetoCount);
    }

    function executeDaoProposal(uint256 _propId) external {
        DaoProposal storage prop = daoProposals[_propId];
        require(prop.proposer != address(0), "Bridge: Unknown proposal");
        require(prop.approved && !prop.vetoed && !prop.executed, "Bridge: Not ready or vetoed");
        require(block.timestamp >= prop.quorumReachedAt + DAO_TIMELOCK, "Bridge: 7-day timelock active");

        if (prop.pType == DaoProposalType.CommissionRate) {
            currentCommissionBps = prop.newValue;
        } else if (prop.pType == DaoProposalType.RewardShareSplit) {
            currentNodeRewardShareBps = prop.newValue;
        }

        prop.executed = true;
        emit DaoProposalExecuted(_propId, uint8(prop.pType), prop.newValue, prop.targetAddress);
    }

    function _daoQuorumVotes() internal view returns (uint256) {
        uint256 req = (currentActiveCount * DAO_QUORUM_BPS + 9999) / 10_000;
        return req < 1 ? 1 : req;
    }

    function _daoVetoVotes() internal view returns (uint256) {
        uint256 req = (currentActiveCount * DAO_VETO_BPS + 9999) / 10_000;
        return req < 1 ? 1 : req;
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
