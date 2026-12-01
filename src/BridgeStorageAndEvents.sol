// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

abstract contract BridgeStorageAndEvents {
    bytes32 public immutable BASTYON_NETWORK_ID;
    address public immutable oracleMirror;
    address public immutable feeCollector;

    uint256 public constant REGISTRATION_DEPOSIT = 0.01 ether;
    uint256 public constant EXIT_TIMELOCK_BLOCKS = 220;
    uint256 public constant EPOCH_LENGTH_BLOCKS = 100;
    uint256 public constant MAX_BASEFEE_LIMIT = 50 gwei;
    uint256 public constant GAS_COMPENSATION_UNITS = 180_000;

    uint256 public constant BASE_COMMISSION_BPS = 30;    // 0.30%
    uint256 public constant MIN_COMMISSION = 10**13;     // 0.00001 PKOIN
    uint256 public constant MAX_COMMISSION = 5 * 10**18; // 5 PKOIN
    uint256 public constant MAX_SAFE_AMOUNT = type(uint112).max;
    uint256 public constant MAX_SUPPLY = 24_375_000 * 10**18; // Точный предел эмиссии Bastyon (24,375,000 PKOIN)
    uint256 public constant NODE_REWARD_SHARE_BPS = 8000; // 80% подписавшим нодам, 20% в Казначейство
    uint256 public constant PIONEER_DISCOUNT_PERIOD = 365 days;
    uint256 public DEPLOY_TIMESTAMP;

    enum NodeStatus { None, Active, Leaving, Exited }

    struct NodeInfo {
        NodeStatus status;
        bytes32 hwid;
        uint256 deposit;
        uint256 leavingUnlockBlock;
    }

    mapping(address => NodeInfo) public nodes;
    mapping(bytes32 => bool) public usedHWIDs;
    uint256 public currentActiveCount;

    mapping(uint32 => bytes32) public blockRootPocketcoin;
    mapping(uint256 => uint256) public roundValidatorCount;
    mapping(bytes32 => uint256) public voteCounters;
    mapping(bytes32 => mapping(address => bool)) public hasVoted;
    mapping(bytes32 => bool) public finalizedTransfers;

    bool public mintFrozen;
    struct PendingMint {
        address recipient;
        uint256 amount;
        bool exists;
    }
    mapping(bytes32 => PendingMint) public pendingMints;

    uint256 public lockedNodeDeposits;
    uint256 public gasPoolBalance;
    mapping(address => uint256) public accGasCompensation;
    mapping(bytes32 => address[]) public transferSigners;
    mapping(address => uint256) public accNodeRewards;
    mapping(address => bool) public isLiquidityPioneer;
    uint256 public releaseNonce;

    struct PauseProposal {
        bool pauseAction;
        uint256 votesCount;
        bool isExecuted;
    }
    uint256 public pauseProposalNonce;
    mapping(uint256 => PauseProposal) public pauseProposals;
    mapping(uint256 => mapping(address => bool)) public hasVotedPause;

    event NodeRegistered(address indexed wallet, bytes32 indexed hwid);
    event NodeExitInitiated(address indexed wallet, uint256 unlockBlock);
    event NodeExited(address indexed wallet, uint256 depositReturned);
    event NodeSlashed(address indexed wallet, bytes32 indexed voteKey, uint256 slashedAmount);

    event BlockRootSubmitted(uint32 indexed blockHeight, bytes32 indexed root, uint256 indexed roundId, uint256 activeSnapshot);
    event VoteCast(bytes32 indexed voteKey, address indexed validator, uint256 currentVotes, uint256 requiredVotes);
    event TransferFinalized(bytes32 indexed voteKey, bytes32 indexed txHashLE, address indexed recipient, uint256 netAmount, uint256 commission);
    event TransferQueued(bytes32 indexed voteKey, address indexed recipient, uint256 amount);
    event PendingMintSwept(bytes32 indexed voteKey, address indexed recipient, uint256 amount);

    event ReleaseRequested(uint256 indexed nonce, address indexed sender, uint256 amount, string bastyonAddress);
    event CircuitBreakerUpdated(bool frozen);
    event GasFundDeposited(address indexed sender, uint256 amount);
    event GasCompensationClaimed(address indexed validator, uint256 amount);
    event NodeRewardsClaimed(address indexed validator, uint256 amount);
    event LiquidityPioneerUpdated(address indexed pioneer, bool status);

    modifier onlyOracleMirror() {
        require(msg.sender == oracleMirror, "Bridge: Only OracleMirror");
        _;
    }

    modifier onlyActiveNode() {
        require(nodes[msg.sender].status == NodeStatus.Active, "Bridge: Not active node");
        _;
    }
}
