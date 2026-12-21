// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";

/// @title InferenceRegistry: where private-inference nodes announce themselves
/// @notice A node stakes, names the model it serves (a bounty's infohash or a model id), publishes an ML-KEM-768
///         public key so clients can encrypt prompts to it, and an endpoint (an HTTPS URL or a Nym address).
///         An optional attestation hash points to a TEE remote-attestation report; clients can require one.
///         Stakes are held for an unbonding period after exit so that misbehaviour found by canary checks can
///         be acted on; slashing is planned and not part of this version.
contract InferenceRegistry is ReentrancyGuard {
    using SafeERC20 for IERC20;

    uint256 public constant KEM_KEY_LEN = 1184;

    struct Node {
        bytes32 model;
        string endpoint;
        bytes32 kemKeyHash;
        bytes32 attestation;
        uint256 stake;
        uint64 unlockAt; // 0 while active
    }

    IERC20 public immutable token;
    uint256 public immutable stakeAmount;
    uint64 public immutable unbonding;

    mapping(address => Node) public nodes;
    mapping(bytes32 => address[]) internal _byModel;

    event NodeRegistered(
        address indexed node, bytes32 indexed model, string endpoint, bytes kemKey, bytes32 attestation
    );
    event NodeExited(address indexed node, uint64 unlockAt);

    error BadKemKey();
    error AlreadyRegistered();
    error NotRegistered();
    error Locked();

    constructor(IERC20 token_, uint256 stakeAmount_, uint64 unbonding_) {
        token = token_;
        stakeAmount = stakeAmount_;
        unbonding = unbonding_;
    }

    function register(bytes32 model, string calldata endpoint, bytes calldata kemKey, bytes32 attestation)
        external
        nonReentrant
    {
        if (kemKey.length != KEM_KEY_LEN) revert BadKemKey();
        if (nodes[msg.sender].stake != 0) revert AlreadyRegistered();
        token.safeTransferFrom(msg.sender, address(this), stakeAmount);
        nodes[msg.sender] = Node(model, endpoint, keccak256(kemKey), attestation, stakeAmount, 0);
        _byModel[model].push(msg.sender);
        emit NodeRegistered(msg.sender, model, endpoint, kemKey, attestation);
    }

    function exit() external {
        Node storage n = nodes[msg.sender];
        if (n.stake == 0 || n.unlockAt != 0) revert NotRegistered();
        n.unlockAt = uint64(block.timestamp) + unbonding;
        emit NodeExited(msg.sender, n.unlockAt);
    }

    function withdraw() external nonReentrant {
        Node storage n = nodes[msg.sender];
        if (n.unlockAt == 0) revert NotRegistered();
        if (block.timestamp < n.unlockAt) revert Locked();
        uint256 amount = n.stake;
        bytes32 model = n.model;
        delete nodes[msg.sender];
        address[] storage list = _byModel[model];
        for (uint256 i = 0; i < list.length; i++) {
            if (list[i] == msg.sender) {
                list[i] = list[list.length - 1];
                list.pop();
                break;
            }
        }
        token.safeTransfer(msg.sender, amount);
    }

    /// @notice Active nodes serving a model.
    function nodesFor(bytes32 model) external view returns (address[] memory out) {
        address[] storage list = _byModel[model];
        uint256 k;
        out = new address[](list.length);
        for (uint256 i = 0; i < list.length; i++) {
            if (nodes[list[i]].unlockAt == 0) out[k++] = list[i];
        }
        assembly {
            mstore(out, k)
        }
    }
}
