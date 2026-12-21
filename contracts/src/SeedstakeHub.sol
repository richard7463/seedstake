// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {Pausable} from "@openzeppelin/contracts/utils/Pausable.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {Context} from "@openzeppelin/contracts/utils/Context.sol";
import {ERC2771Context} from "@openzeppelin/contracts/metatx/ERC2771Context.sol";

/// @title SeedstakeHub
/// @notice Stablecoin bounties that pay miners to keep seeding a BitTorrent swarm.
///
/// Verification is open: anyone who stakes can be a verifier. Each epoch a random
/// committee probes every slot over the BitTorrent peer wire protocol, then commits
/// a hash of its result and reveals it later, so members cannot copy each other.
/// Committee members who do not reveal lose part of their stake; members who do
/// reveal share part of the protocol fee.
///
/// Miners are protected from a dishonest committee by on-chain storage proofs: for
/// v2 torrents the bounty records a commitment to every file's merkle root, the chain
/// picks random 16 KiB blocks, and a miner who submits them with merkle paths cannot
/// be slashed that epoch. Verifiers can withhold payment; they cannot take a stake.
/// Every user action can also arrive through the trusted ERC-2771 forwarder: the user signs the call
/// offline (EIP-712) and a relayer submits it, so a user who reaches the relayer through the Nym mixnet
/// never sends a transaction from their own network address. `_msgSender()` is the signer either way.
contract SeedstakeHub is AccessControl, Pausable, ReentrancyGuard, ERC2771Context {
    using SafeERC20 for IERC20;

    bytes32 public constant CURATOR_ROLE = keccak256("CURATOR_ROLE");

    uint8 public constant MAX_REPLICAS = 16;
    uint8 public constant MAX_COMMITTEE = 32;
    uint16 public constant MAX_FEE_BPS = 2000;
    uint16 public constant BPS = 10_000;
    uint256 public constant MAX_ENDPOINT_LEN = 128;
    uint256 public constant BLOCK_SIZE = 16 * 1024;

    enum Status {
        None,
        Pending,
        Active,
        Rejected,
        Ended
    }

    struct Bounty {
        address sponsor;
        Status status;
        uint8 replicas;
        uint8 contentDepth; // depth of the file-commitment tree (v2 torrents)
        bool perFile; // true: `infohash` holds one file's v2 pieces root, served by any torrent
        uint16 epochs;
        uint16 settledEpochs;
        uint16 feeBps;
        uint32 epochLength;
        uint64 startTime;
        uint64 sizeBytes;
        uint64 totalBlocks; // 16 KiB blocks across all files (v2 torrents), 0 for v1
        bytes32 infohash; // torrent infohash, or for per-file bounties the file's pieces root
        bytes32 contentRoot; // root over sha256(fileRoot | length | startBlock), 0 for v1
        uint256 rewardPerSlot;
        uint256 stakePerSlot;
        uint256 balance;
        string metaURI;
    }

    struct Slot {
        address miner;
        uint16 activeFromEpoch;
        uint8 strikes; // failed epochs without a storage proof
        uint8 softStrikes; // failed epochs with a storage proof
        bool leaving;
        bytes32 torrent; // per-file bounties: infohash of the torrent this miner seeds
        string endpoint;
        string torrentURI; // per-file bounties: where verifiers fetch that torrent
        bytes32 endpointCommit; // sealed slots: keccak256(abi.encode(endpoint, salt)); endpoint stays empty
    }

    struct Verifier {
        uint256 stake;
        uint64 unlockAt;
        bool active;
        uint32 index;
    }

    struct EpochState {
        address[] committee;
        uint8 reveals;
        bytes32 seed;
    }

    struct BlockProof {
        bytes32 fileRoot;
        uint64 fileLength;
        uint64 startBlock;
        uint64 fileIndex;
        bytes32[] contentPath;
        bytes32[] blockPath;
        bytes data;
    }

    IERC20 public immutable token;
    address public treasury;

    // ---- protocol parameters (bounded setters below)
    uint16 public feeBps = 1000;
    uint16 public verifierShareBps = 5000; // share of the fee paid to revealing verifiers
    uint16 public quorumBps = 6667; // share of reveals needed to pass a slot
    uint16 public stakeMultiplierBps = 20_000; // miner stake = 2x gross reward
    uint16 public missPenaltyBps = 1000; // verifier stake lost for not revealing
    uint8 public committeeSize = 5;
    uint8 public minReveals = 3;
    uint8 public maxStrikes = 2;
    uint8 public maxSoftStrikes = 3;
    uint8 public proofBlocks = 2;
    uint32 public commitWindow = 12 hours;
    uint32 public revealWindow = 12 hours;
    uint32 public minEpochLength = 1 hours;
    uint32 public maxEpochLength = 31 days;
    uint32 public unbonding = 35 days;
    uint256 public verifierStake = 1000e18;

    uint256 public nextBountyId = 1;
    mapping(uint256 => Bounty) internal _bounties;
    mapping(uint256 => mapping(uint256 => Slot)) internal _slots;
    mapping(uint256 => mapping(uint256 => EpochState)) internal _epochs;
    mapping(uint256 => mapping(uint256 => mapping(uint256 => uint8))) public passCount;
    mapping(uint256 => mapping(uint256 => mapping(address => bytes32))) public commitments;
    mapping(uint256 => mapping(uint256 => mapping(address => bool))) public revealed;
    mapping(uint256 => mapping(uint256 => mapping(uint256 => bool))) public storageProven;
    mapping(address => uint256) public claimable;

    address[] public verifierList;
    mapping(address => Verifier) public verifiers;

    uint256 public totalBountyBalance;
    uint256 public totalStaked;
    uint256 public totalClaimable;
    uint256 public totalVerifierStake;
    uint256 public treasuryAccrued;

    event BountyCreated(
        uint256 indexed id,
        address indexed sponsor,
        bytes32 indexed infohash,
        uint8 replicas,
        uint16 epochs,
        uint256 budget
    );
    event BountyCurated(uint256 indexed id, bool approved, uint64 startTime);
    event BountyCancelled(uint256 indexed id);
    event ToppedUp(uint256 indexed id, address indexed from, uint256 amount, uint256 newRewardPerSlot);
    event Joined(
        uint256 indexed id, uint8 indexed slot, address indexed miner, string endpoint, uint16 activeFromEpoch
    );
    event LeaveRequested(uint256 indexed id, uint8 indexed slot, address indexed miner);
    event SlotVacated(uint256 indexed id, uint8 indexed slot, address indexed miner, bool slashed);
    event CommitteeDrawn(uint256 indexed id, uint256 indexed epoch, address[] committee, bytes32 seed);
    event Committed(uint256 indexed id, uint256 indexed epoch, address indexed verifier);
    event Revealed(
        uint256 indexed id, uint256 indexed epoch, address indexed verifier, uint256 passMask, bytes32 reportHash
    );
    event StorageProven(uint256 indexed id, uint256 indexed epoch, uint8 indexed slot);
    event VerifierPenalized(address indexed verifier, uint256 indexed id, uint256 indexed epoch, uint256 amount);
    event Settled(uint256 indexed id, uint256 indexed epoch, uint256 paidMask, uint256 failedMask, bool voided);
    event BountyEnded(uint256 indexed id, uint256 remainder);
    event Claimed(address indexed account, uint256 amount);
    event RemainderWithdrawn(uint256 indexed id, address indexed sponsor, uint256 amount);
    event VerifierRegistered(address indexed verifier, uint256 stake);
    event VerifierExited(address indexed verifier, uint64 unlockAt);
    event ParamsUpdated();

    error BadParams();
    error BadStatus();
    error NotSponsor();
    error NotMiner();
    error SlotTaken();
    error AlreadyInBounty();
    error DuplicateEndpoint();

    uint256 public constant KEM_KEY_LEN = 1184; // ML-KEM-768 encapsulation key
    mapping(address => bytes32) public kemKeyHash;
    event KemKeySet(address indexed verifier, bytes key);
    event EndpointSealed(uint256 indexed id, uint8 indexed slot, uint64 indexed epoch, address[] to, bytes[] blobs);
    error TooLate();
    error WrongEpoch();
    error WrongWindow();
    error NotInCommittee();
    error AlreadyCommitted();
    error BadReveal();
    error NothingToClaim();
    error NoContentRoot();
    error BadProof();
    error VerifierState();

    constructor(IERC20 token_, address admin, address treasury_, address forwarder_) ERC2771Context(forwarder_) {
        if (address(token_) == address(0) || admin == address(0) || treasury_ == address(0)) revert BadParams();
        token = token_;
        treasury = treasury_;
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
    }

    // ================================================================== sponsor

    struct NewBounty {
        bytes32 infohash;
        string metaURI;
        uint64 sizeBytes;
        uint8 replicas;
        uint16 epochs;
        uint32 epochLength;
        uint256 budget;
        bytes32 contentRoot; // 0 for v1 torrents
        uint8 contentDepth;
        uint64 totalBlocks;
        bool perFile;
    }

    function createBounty(NewBounty calldata p) external whenNotPaused nonReentrant returns (uint256 id) {
        if (p.infohash == bytes32(0) || bytes(p.metaURI).length == 0 || p.sizeBytes == 0) revert BadParams();
        if (p.replicas == 0 || p.replicas > MAX_REPLICAS || p.epochs == 0) revert BadParams();
        if (p.epochLength < minEpochLength || p.epochLength > maxEpochLength) revert BadParams();
        if ((p.contentRoot == bytes32(0)) != (p.totalBlocks == 0) || p.contentDepth > 32) revert BadParams();
        if (p.perFile) {
            // One file: the commitment is fully determined by its root and length, so the
            // contract checks it instead of trusting the curator.
            uint64 nblocks = uint64((uint256(p.sizeBytes) + BLOCK_SIZE - 1) / BLOCK_SIZE);
            if (p.contentDepth != 0 || p.totalBlocks != nblocks) revert BadParams();
            if (p.contentRoot != sha256(abi.encodePacked(p.infohash, p.sizeBytes, uint64(0)))) revert BadParams();
        }
        uint256 reward = p.budget / (uint256(p.replicas) * p.epochs);
        if (reward == 0) revert BadParams();

        id = nextBountyId++;
        Bounty storage b = _bounties[id];
        b.sponsor = _msgSender();
        b.status = Status.Pending;
        b.replicas = p.replicas;
        b.contentDepth = p.contentDepth;
        b.perFile = p.perFile;
        b.epochs = p.epochs;
        b.feeBps = feeBps;
        b.epochLength = p.epochLength;
        b.sizeBytes = p.sizeBytes;
        b.totalBlocks = p.totalBlocks;
        b.infohash = p.infohash;
        b.contentRoot = p.contentRoot;
        b.rewardPerSlot = reward;
        b.stakePerSlot = (reward * stakeMultiplierBps) / BPS;
        b.balance = p.budget;
        b.metaURI = p.metaURI;
        totalBountyBalance += p.budget;

        token.safeTransferFrom(_msgSender(), address(this), p.budget);
        emit BountyCreated(id, _msgSender(), p.infohash, p.replicas, p.epochs, p.budget);
    }

    function topUp(uint256 id, uint256 amount) external whenNotPaused nonReentrant {
        Bounty storage b = _bounties[id];
        if (b.status != Status.Pending && b.status != Status.Active) revert BadStatus();
        uint256 inc = amount / (uint256(b.replicas) * (b.epochs - b.settledEpochs));
        if (inc == 0) revert BadParams();
        b.rewardPerSlot += inc;
        b.balance += amount;
        totalBountyBalance += amount;
        token.safeTransferFrom(_msgSender(), address(this), amount);
        emit ToppedUp(id, _msgSender(), amount, b.rewardPerSlot);
    }

    function cancel(uint256 id) external {
        Bounty storage b = _bounties[id];
        if (_msgSender() != b.sponsor) revert NotSponsor();
        if (b.status != Status.Pending) revert BadStatus();
        b.status = Status.Rejected;
        emit BountyCancelled(id);
    }

    function withdrawRemainder(uint256 id) external nonReentrant {
        Bounty storage b = _bounties[id];
        if (_msgSender() != b.sponsor) revert NotSponsor();
        if (b.status != Status.Ended && b.status != Status.Rejected) revert BadStatus();
        uint256 amount = b.balance;
        if (amount == 0) revert NothingToClaim();
        b.balance = 0;
        totalBountyBalance -= amount;
        token.safeTransfer(_msgSender(), amount);
        emit RemainderWithdrawn(id, _msgSender(), amount);
    }

    // ================================================================== curator

    /// @dev The curator checks off-chain that the torrent's license allows redistribution
    ///      and that contentRoot matches the torrent's file roots (`seedstake sponsor verify`).
    function curate(uint256 id, bool approve) external onlyRole(CURATOR_ROLE) {
        Bounty storage b = _bounties[id];
        if (b.status != Status.Pending) revert BadStatus();
        if (approve) {
            b.status = Status.Active;
            b.startTime = uint64(block.timestamp);
            _drawCommittee(id, 0);
        } else {
            b.status = Status.Rejected;
        }
        emit BountyCurated(id, approve, b.startTime);
    }

    // ================================================================== verifiers

    function registerVerifier() external whenNotPaused nonReentrant {
        Verifier storage v = verifiers[_msgSender()];
        if (v.active || v.stake != 0) revert VerifierState();
        uint256 amount = verifierStake;
        v.stake = amount;
        v.active = true;
        v.index = uint32(verifierList.length);
        verifierList.push(_msgSender());
        totalVerifierStake += amount;
        token.safeTransferFrom(_msgSender(), address(this), amount);
        emit VerifierRegistered(_msgSender(), amount);
    }

    /// @notice Leave the verifier set. The stake stays locked for `unbonding` so that
    ///         committees already drawn can still penalize a missing reveal.
    function exitVerifier() external {
        Verifier storage v = verifiers[_msgSender()];
        if (!v.active) revert VerifierState();
        uint32 i = v.index;
        address last = verifierList[verifierList.length - 1];
        verifierList[i] = last;
        verifiers[last].index = i;
        verifierList.pop();
        v.active = false;
        v.unlockAt = uint64(block.timestamp) + unbonding;
        emit VerifierExited(_msgSender(), v.unlockAt);
    }

    function withdrawVerifierStake() external nonReentrant {
        Verifier storage v = verifiers[_msgSender()];
        if (v.active || v.unlockAt == 0 || block.timestamp < v.unlockAt || v.stake == 0) revert VerifierState();
        uint256 amount = v.stake;
        v.stake = 0;
        v.unlockAt = 0;
        totalVerifierStake -= amount;
        token.safeTransfer(_msgSender(), amount);
    }

    function commit(uint256 id, uint256 epoch, bytes32 commitment) external whenNotPaused {
        Bounty storage b = _bounties[id];
        if (b.status != Status.Active) revert BadStatus();
        if (epoch != b.settledEpochs) revert WrongEpoch();
        uint256 end = epochEnd(id, epoch);
        if (block.timestamp < end || block.timestamp >= end + commitWindow) revert WrongWindow();
        if (!isCommitteeMember(id, epoch, _msgSender())) revert NotInCommittee();
        if (commitments[id][epoch][_msgSender()] != bytes32(0) || commitment == bytes32(0)) revert AlreadyCommitted();
        commitments[id][epoch][_msgSender()] = commitment;
        emit Committed(id, epoch, _msgSender());
    }

    function commitmentOf(
        uint256 id,
        uint256 epoch,
        uint256 passMask,
        bytes32 reportHash,
        bytes32 salt,
        address verifier
    ) public pure returns (bytes32) {
        return keccak256(abi.encode(id, epoch, passMask, reportHash, salt, verifier));
    }

    function reveal(uint256 id, uint256 epoch, uint256 passMask, bytes32 reportHash, bytes32 salt)
        external
        whenNotPaused
    {
        Bounty storage b = _bounties[id];
        if (b.status != Status.Active) revert BadStatus();
        if (epoch != b.settledEpochs) revert WrongEpoch();
        uint256 open = epochEnd(id, epoch) + commitWindow;
        if (block.timestamp < open || block.timestamp >= open + revealWindow) revert WrongWindow();
        bytes32 c = commitments[id][epoch][_msgSender()];
        if (c == bytes32(0) || revealed[id][epoch][_msgSender()]) revert BadReveal();
        if (c != commitmentOf(id, epoch, passMask, reportHash, salt, _msgSender())) revert BadReveal();
        revealed[id][epoch][_msgSender()] = true;
        _epochs[id][epoch].reveals += 1;
        for (uint256 i = 0; i < b.replicas; i++) {
            if (passMask & (1 << i) != 0) passCount[id][epoch][i] += 1;
        }
        emit Revealed(id, epoch, _msgSender(), passMask, reportHash);
    }

    // ================================================================== miners

    /// @param torrent    per-file bounties: infohash of the torrent you seed (it must contain the file)
    /// @param torrentURI per-file bounties: where verifiers can fetch that .torrent
    /// Public endpoint: anyone can read where this replica is served from.
    function join(uint256 id, uint8 slot, string calldata endpoint, bytes32 torrent, string calldata torrentURI)
        external
        whenNotPaused
        nonReentrant
    {
        uint256 len = bytes(endpoint).length;
        if (len == 0 || len > MAX_ENDPOINT_LEN) revert BadParams();
        _join(id, slot, endpoint, bytes32(0), torrent, torrentURI);
    }

    /// Sealed endpoint: only a salted commitment goes on chain. Each epoch the miner posts the endpoint
    /// encrypted (ML-KEM-768 + AES-GCM) to that epoch's committee with sealEndpoint; verifiers check it
    /// against this commitment, so a miner cannot show different committee members different endpoints.
    function joinSealed(uint256 id, uint8 slot, bytes32 endpointCommit, bytes32 torrent, string calldata torrentURI)
        external
        whenNotPaused
        nonReentrant
    {
        if (endpointCommit == bytes32(0)) revert BadParams();
        _join(id, slot, "", endpointCommit, torrent, torrentURI);
    }

    function _join(
        uint256 id,
        uint8 slot,
        string memory endpoint,
        bytes32 endpointCommit,
        bytes32 torrent,
        string memory torrentURI
    ) internal {
        Bounty storage b = _bounties[id];
        if (b.status != Status.Active) revert BadStatus();
        if (slot >= b.replicas) revert BadParams();
        if (b.perFile) {
            uint256 ul = bytes(torrentURI).length;
            if (torrent == bytes32(0) || ul == 0 || ul > 256) revert BadParams();
        } else if (torrent != bytes32(0) || bytes(torrentURI).length != 0) {
            revert BadParams();
        }
        if (_slots[id][slot].miner != address(0)) revert SlotTaken();
        bool pub = bytes(endpoint).length != 0;
        bytes32 eh = keccak256(bytes(endpoint));
        for (uint8 i = 0; i < b.replicas; i++) {
            Slot storage s = _slots[id][i];
            if (s.miner == address(0)) continue;
            if (s.miner == _msgSender()) revert AlreadyInBounty();
            if (pub ? keccak256(bytes(s.endpoint)) == eh : s.endpointCommit == endpointCommit) {
                revert DuplicateEndpoint();
            }
        }
        uint256 activeFrom = currentEpoch(id) + 1;
        if (activeFrom >= b.epochs) revert TooLate();

        Slot storage n = _slots[id][slot];
        n.miner = _msgSender();
        n.activeFromEpoch = uint16(activeFrom);
        n.endpoint = endpoint;
        n.torrent = torrent;
        n.torrentURI = torrentURI;
        n.endpointCommit = endpointCommit;
        totalStaked += b.stakePerSlot;
        token.safeTransferFrom(_msgSender(), address(this), b.stakePerSlot);
        emit Joined(id, slot, _msgSender(), endpoint, uint16(activeFrom));
    }

    /// Verifiers publish an ML-KEM-768 encapsulation key; only its hash is stored, the key is in the event.
    function setKemKey(bytes calldata key) external {
        if (key.length != KEM_KEY_LEN) revert BadParams();
        kemKeyHash[_msgSender()] = keccak256(key);
        emit KemKeySet(_msgSender(), key);
    }

    /// Post this slot's endpoint, encrypted separately to each committee member of `epoch`.
    /// Nothing is checked here beyond ownership: verifiers ignore blobs not addressed to them and
    /// fail a slot whose blob is missing or does not open to the committed endpoint.
    function sealEndpoint(uint256 id, uint8 slot, uint64 epoch, address[] calldata to, bytes[] calldata blobs)
        external
    {
        Slot storage s = _slots[id][slot];
        if (s.miner != _msgSender()) revert NotMiner();
        if (s.endpointCommit == bytes32(0) || to.length == 0 || to.length > 16 || to.length != blobs.length) {
            revert BadParams();
        }
        emit EndpointSealed(id, slot, epoch, to, blobs);
    }

    function requestLeave(uint256 id, uint8 slot) external {
        Slot storage s = _slots[id][slot];
        if (s.miner != _msgSender()) revert NotMiner();
        s.leaving = true;
        emit LeaveRequested(id, slot, _msgSender());
    }

    /// @notice Blocks the chain asks slot `slot` to prove for `epoch` (global 16 KiB block indices).
    function storageChallenge(uint256 id, uint256 epoch, uint8 slot) public view returns (uint64[] memory out) {
        Bounty storage b = _bounties[id];
        if (b.totalBlocks == 0) revert NoContentRoot();
        bytes32 seed = _epochs[id][epoch].seed;
        out = new uint64[](proofBlocks);
        for (uint256 j = 0; j < proofBlocks; j++) {
            out[j] = uint64(uint256(keccak256(abi.encode(seed, slot, j))) % b.totalBlocks);
        }
    }

    /// @notice Prove possession of this epoch's challenged blocks. A slot with a valid proof
    ///         is not slashed for failing the committee's probes in this epoch.
    function proveStorage(uint256 id, uint8 slot, BlockProof[] calldata proofs) external whenNotPaused {
        Bounty storage b = _bounties[id];
        if (b.status != Status.Active) revert BadStatus();
        if (b.contentRoot == bytes32(0)) revert NoContentRoot();
        if (_slots[id][slot].miner != _msgSender()) revert NotMiner();
        uint256 epoch = b.settledEpochs;
        uint64[] memory want = storageChallenge(id, epoch, slot);
        if (proofs.length != want.length) revert BadProof();
        for (uint256 j = 0; j < want.length; j++) {
            _checkBlock(b, proofs[j], want[j]);
        }
        storageProven[id][epoch][slot] = true;
        emit StorageProven(id, epoch, slot);
    }

    function _checkBlock(Bounty storage b, BlockProof calldata p, uint64 globalBlock) internal view {
        uint64 nblocks = uint64((uint256(p.fileLength) + BLOCK_SIZE - 1) / BLOCK_SIZE);
        if (p.fileLength == 0 || globalBlock < p.startBlock || globalBlock >= p.startBlock + nblocks) {
            revert BadProof();
        }
        uint64 bi = globalBlock - p.startBlock;
        uint256 expectLen = p.fileLength - uint256(bi) * BLOCK_SIZE;
        if (expectLen > BLOCK_SIZE) expectLen = BLOCK_SIZE;
        if (p.data.length != expectLen) revert BadProof();
        if (p.blockPath.length != _ceilLog2(nblocks)) revert BadProof();
        bytes32 node = sha256(p.data);
        node = _fold(node, bi, p.blockPath);
        if (node != p.fileRoot) revert BadProof();
        if (p.contentPath.length != b.contentDepth) revert BadProof();
        bytes32 leaf = sha256(abi.encodePacked(p.fileRoot, p.fileLength, p.startBlock));
        if (_fold(leaf, p.fileIndex, p.contentPath) != b.contentRoot) revert BadProof();
    }

    function _fold(bytes32 node, uint256 index, bytes32[] calldata path) internal pure returns (bytes32) {
        for (uint256 i = 0; i < path.length; i++) {
            node = index & 1 == 0 ? sha256(abi.encodePacked(node, path[i])) : sha256(abi.encodePacked(path[i], node));
            index >>= 1;
        }
        if (index != 0) revert BadProof(); // index beyond the tree
        return node;
    }

    function _ceilLog2(uint256 n) internal pure returns (uint256 d) {
        uint256 x = 1;
        while (x < n) {
            x <<= 1;
            d++;
        }
    }

    function claim() external nonReentrant {
        uint256 amount = claimable[_msgSender()];
        if (amount == 0) revert NothingToClaim();
        claimable[_msgSender()] = 0;
        totalClaimable -= amount;
        token.safeTransfer(_msgSender(), amount);
        emit Claimed(_msgSender(), amount);
    }

    // ================================================================== settlement

    function settle(uint256 id) external whenNotPaused nonReentrant {
        Bounty storage b = _bounties[id];
        if (b.status != Status.Active) revert BadStatus();
        uint256 epoch = b.settledEpochs;
        if (block.timestamp < epochEnd(id, epoch) + commitWindow + revealWindow) revert WrongWindow();
        EpochState storage es = _epochs[id][epoch];

        // 1. Verifiers: penalize committee members who did not reveal.
        uint256 reveals = es.reveals;
        for (uint256 j = 0; j < es.committee.length; j++) {
            address m = es.committee[j];
            if (revealed[id][epoch][m]) continue;
            Verifier storage v = verifiers[m];
            uint256 pen = (v.stake * missPenaltyBps) / BPS;
            if (pen > 0) {
                v.stake -= pen;
                totalVerifierStake -= pen;
                treasuryAccrued += pen;
                emit VerifierPenalized(m, id, epoch, pen);
            }
        }

        // 2. Slots.
        uint256 need = minReveals < es.committee.length ? minReveals : es.committee.length;
        bool voided = need == 0 || reveals < need;
        uint256 reward = b.rewardPerSlot;
        uint256 fee = (reward * b.feeBps) / BPS;
        uint256 verifierPool;
        uint256 paidMask;
        uint256 failedMask;
        for (uint8 i = 0; i < b.replicas; i++) {
            Slot storage s = _slots[id][i];
            if (s.miner == address(0)) continue;
            if (!voided && s.activeFromEpoch <= epoch) {
                if (uint256(passCount[id][epoch][i]) * BPS >= reveals * quorumBps) {
                    b.balance -= reward;
                    totalBountyBalance -= reward;
                    claimable[s.miner] += reward - fee;
                    totalClaimable += reward - fee;
                    uint256 vcut = (fee * verifierShareBps) / BPS;
                    verifierPool += vcut;
                    treasuryAccrued += fee - vcut;
                    s.strikes = 0;
                    s.softStrikes = 0;
                    paidMask |= (1 << i);
                } else {
                    failedMask |= (1 << i);
                    if (storageProven[id][epoch][i]) {
                        s.softStrikes += 1;
                        if (s.softStrikes >= maxSoftStrikes) {
                            _vacate(id, b, i, false);
                            continue;
                        }
                    } else {
                        s.strikes += 1;
                        if (s.strikes >= maxStrikes) {
                            _vacate(id, b, i, true);
                            continue;
                        }
                    }
                }
            }
            if (s.leaving) _vacate(id, b, i, false);
        }

        // 3. Pay revealing verifiers their share of this epoch's fees.
        if (verifierPool > 0) {
            uint256 share = verifierPool / reveals;
            for (uint256 j = 0; j < es.committee.length; j++) {
                address m = es.committee[j];
                if (!revealed[id][epoch][m]) continue;
                claimable[m] += share;
                totalClaimable += share;
                verifierPool -= share;
            }
            treasuryAccrued += verifierPool; // rounding dust
        }

        b.settledEpochs = uint16(epoch + 1);
        emit Settled(id, epoch, paidMask, failedMask, voided);

        if (b.settledEpochs == b.epochs) {
            for (uint8 i = 0; i < b.replicas; i++) {
                if (_slots[id][i].miner != address(0)) _vacate(id, b, i, false);
            }
            b.status = Status.Ended;
            emit BountyEnded(id, b.balance);
        } else {
            _drawCommittee(id, epoch + 1);
        }
    }

    function _vacate(uint256 id, Bounty storage b, uint8 i, bool slash) internal {
        Slot storage s = _slots[id][i];
        address miner = s.miner;
        uint256 stake = b.stakePerSlot;
        totalStaked -= stake;
        if (slash) {
            b.balance += stake;
            totalBountyBalance += stake;
        } else {
            claimable[miner] += stake;
            totalClaimable += stake;
        }
        delete _slots[id][i];
        emit SlotVacated(id, i, miner, slash);
    }

    /// @dev Randomness from the previous block hash and prevrandao. Adequate for a
    ///      testnet; a production deployment should use a VRF so validators cannot bias it.
    function _drawCommittee(uint256 id, uint256 epoch) internal {
        EpochState storage es = _epochs[id][epoch];
        bytes32 seed = keccak256(abi.encode(blockhash(block.number - 1), block.prevrandao, id, epoch));
        es.seed = seed;
        uint256 n = verifierList.length;
        uint256 k = committeeSize < n ? committeeSize : n;
        for (uint256 j = 0; es.committee.length < k && j < k * 8; j++) {
            address cand = verifierList[uint256(keccak256(abi.encode(seed, j))) % n];
            if (!_inArray(es.committee, cand)) es.committee.push(cand);
        }
        for (uint256 j = 0; es.committee.length < k; j++) {
            address cand = verifierList[j];
            if (!_inArray(es.committee, cand)) es.committee.push(cand);
        }
        emit CommitteeDrawn(id, epoch, es.committee, seed);
    }

    function _inArray(address[] storage a, address x) internal view returns (bool) {
        for (uint256 i = 0; i < a.length; i++) {
            if (a[i] == x) return true;
        }
        return false;
    }

    // ================================================================== admin

    struct Params {
        uint16 feeBps;
        uint16 verifierShareBps;
        uint16 quorumBps;
        uint16 stakeMultiplierBps;
        uint16 missPenaltyBps;
        uint8 committeeSize;
        uint8 minReveals;
        uint8 maxStrikes;
        uint8 maxSoftStrikes;
        uint8 proofBlocks;
        uint32 commitWindow;
        uint32 revealWindow;
        uint32 minEpochLength;
        uint32 maxEpochLength;
        uint32 unbonding;
        uint256 verifierStake;
    }

    function setParams(Params calldata p) external onlyRole(DEFAULT_ADMIN_ROLE) {
        if (p.feeBps > MAX_FEE_BPS || p.verifierShareBps > BPS || p.quorumBps == 0 || p.quorumBps > BPS) {
            revert BadParams();
        }
        if (p.missPenaltyBps > BPS || p.committeeSize == 0 || p.committeeSize > MAX_COMMITTEE) revert BadParams();
        if (p.minReveals == 0 || p.minReveals > p.committeeSize || p.maxStrikes == 0 || p.maxSoftStrikes == 0) {
            revert BadParams();
        }
        if (p.proofBlocks == 0 || p.proofBlocks > 8 || p.commitWindow == 0 || p.revealWindow == 0) revert BadParams();
        if (p.minEpochLength == 0 || p.minEpochLength > p.maxEpochLength) revert BadParams();
        // A drawn committee member must still be slashable when its epoch settles.
        if (uint256(p.unbonding) < uint256(p.maxEpochLength) + p.commitWindow + p.revealWindow) revert BadParams();
        feeBps = p.feeBps;
        verifierShareBps = p.verifierShareBps;
        quorumBps = p.quorumBps;
        stakeMultiplierBps = p.stakeMultiplierBps;
        missPenaltyBps = p.missPenaltyBps;
        committeeSize = p.committeeSize;
        minReveals = p.minReveals;
        maxStrikes = p.maxStrikes;
        maxSoftStrikes = p.maxSoftStrikes;
        proofBlocks = p.proofBlocks;
        commitWindow = p.commitWindow;
        revealWindow = p.revealWindow;
        minEpochLength = p.minEpochLength;
        maxEpochLength = p.maxEpochLength;
        unbonding = p.unbonding;
        verifierStake = p.verifierStake;
        emit ParamsUpdated();
    }

    function setTreasury(address t) external onlyRole(DEFAULT_ADMIN_ROLE) {
        if (t == address(0)) revert BadParams();
        treasury = t;
    }

    function withdrawFees() external nonReentrant onlyRole(DEFAULT_ADMIN_ROLE) {
        uint256 amount = treasuryAccrued;
        if (amount == 0) revert NothingToClaim();
        treasuryAccrued = 0;
        token.safeTransfer(treasury, amount);
    }

    function pause() external onlyRole(DEFAULT_ADMIN_ROLE) {
        _pause();
    }

    function unpause() external onlyRole(DEFAULT_ADMIN_ROLE) {
        _unpause();
    }

    // ================================================================== views

    function getBounty(uint256 id) external view returns (Bounty memory) {
        return _bounties[id];
    }

    function getSlot(uint256 id, uint8 slot) external view returns (Slot memory) {
        return _slots[id][slot];
    }

    function getSlots(uint256 id) external view returns (Slot[] memory out) {
        uint8 n = _bounties[id].replicas;
        out = new Slot[](n);
        for (uint8 i = 0; i < n; i++) {
            out[i] = _slots[id][i];
        }
    }

    function getCommittee(uint256 id, uint256 epoch) external view returns (address[] memory) {
        return _epochs[id][epoch].committee;
    }

    function epochInfo(uint256 id, uint256 epoch)
        external
        view
        returns (bytes32 seed, uint8 reveals, uint256 committeeLen)
    {
        EpochState storage es = _epochs[id][epoch];
        return (es.seed, es.reveals, es.committee.length);
    }

    function isCommitteeMember(uint256 id, uint256 epoch, address who) public view returns (bool) {
        return _inArray(_epochs[id][epoch].committee, who);
    }

    function verifierCount() external view returns (uint256) {
        return verifierList.length;
    }

    function currentEpoch(uint256 id) public view returns (uint256) {
        Bounty storage b = _bounties[id];
        if (b.startTime == 0 || block.timestamp < b.startTime) return 0;
        return (block.timestamp - b.startTime) / b.epochLength;
    }

    function epochEnd(uint256 id, uint256 epoch) public view returns (uint256) {
        Bounty storage b = _bounties[id];
        return uint256(b.startTime) + (epoch + 1) * uint256(b.epochLength);
    }

    function accounted() external view returns (uint256) {
        return totalBountyBalance + totalStaked + totalClaimable + totalVerifierStake + treasuryAccrued;
    }

    // ================================================================== ERC-2771 plumbing

    function _msgSender() internal view override(Context, ERC2771Context) returns (address) {
        return ERC2771Context._msgSender();
    }

    function _msgData() internal view override(Context, ERC2771Context) returns (bytes calldata) {
        return ERC2771Context._msgData();
    }

    function _contextSuffixLength() internal view override(Context, ERC2771Context) returns (uint256) {
        return ERC2771Context._contextSuffixLength();
    }
}
