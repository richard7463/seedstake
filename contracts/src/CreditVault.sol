// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";
import {AccessControl} from "@openzeppelin/contracts/access/AccessControl.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {ERC2771Context} from "@openzeppelin/contracts/metatx/ERC2771Context.sol";
import {Context} from "@openzeppelin/contracts/utils/Context.sol";

/// @title CreditVault: anonymous prepaid credit for private inference
/// @notice Users deposit stablecoin, then obtain bearer tokens blind-signed by the issuer (Chaum RSA blind
///         signatures with a full-domain hash). Inference nodes accept tokens as payment and redeem them here.
///         The issuer never sees a token's serial when signing, so a redeemed token cannot be linked to the
///         deposit that paid for it. Redemption is verified on chain with the modexp precompile, and each
///         serial can be redeemed once. The issuer only signs: it cannot redeem or move funds.
contract CreditVault is AccessControl, ReentrancyGuard, ERC2771Context {
    using SafeERC20 for IERC20;

    bytes32 public constant ISSUER_ROLE = keccak256("ISSUER_ROLE");
    uint256 public constant E = 65537;

    struct Key {
        bytes modulus; // RSA modulus, big-endian, 128..512 bytes
        uint128 value; // token value in stablecoin units
        uint64 issueUntil; // the issuer stops signing with this key after this time
        uint64 redeemUntil; // tokens of this key can be redeemed until this time
    }

    struct Spend {
        bytes32 serial;
        bytes sig;
    }

    IERC20 public immutable token;
    bytes32 public immutable domain; // binds tokens to this vault (and the chain id) so they cannot be replayed

    mapping(uint256 => Key) internal _keys;
    mapping(bytes32 => bool) public spent; // keccak256(keyId, serial)
    mapping(address => uint256) public deposited;
    uint256 public totalDeposited;
    uint256 public totalRedeemed;

    event Deposited(address indexed account, uint256 amount);
    event KeyAdded(uint256 indexed keyId, uint256 value, uint64 issueUntil, uint64 redeemUntil, bytes modulus);
    event Redeemed(address indexed to, uint256 indexed keyId, uint256 count, uint256 amount);

    error KeyExists();
    error BadKey();
    error UnknownKey();
    error KeyExpired();
    error AlreadySpent(bytes32 serial);
    error BadSignature(bytes32 serial);
    error Insolvent();
    error NothingToRedeem();

    constructor(IERC20 token_, address admin, address forwarder_, bytes32 domain_) ERC2771Context(forwarder_) {
        token = token_;
        domain = domain_;
        _grantRole(DEFAULT_ADMIN_ROLE, admin);
        _grantRole(ISSUER_ROLE, admin);
    }

    // ------------------------------------------------------------------ deposits and keys

    function deposit(uint256 amount) external nonReentrant {
        address from = _msgSender();
        token.safeTransferFrom(from, address(this), amount);
        deposited[from] += amount;
        totalDeposited += amount;
        emit Deposited(from, amount);
    }

    function addKey(uint256 keyId, bytes calldata modulus, uint128 value, uint64 issueUntil, uint64 redeemUntil)
        external
        onlyRole(ISSUER_ROLE)
    {
        if (_keys[keyId].modulus.length != 0) revert KeyExists();
        if (modulus.length < 128 || modulus.length > 512 || value == 0 || redeemUntil < issueUntil) revert BadKey();
        if (uint8(modulus[0]) == 0) revert BadKey(); // canonical big-endian encoding
        _keys[keyId] = Key(modulus, value, issueUntil, redeemUntil);
        emit KeyAdded(keyId, value, issueUntil, redeemUntil, modulus);
    }

    function keyOf(uint256 keyId) external view returns (Key memory) {
        return _keys[keyId];
    }

    // ------------------------------------------------------------------ redemption

    /// @notice Redeem spent tokens of one key and pay their value to `to`. Anyone holding a token may redeem it.
    function redeem(uint256 keyId, Spend[] calldata tokens, address to) external nonReentrant returns (uint256 amount) {
        Key storage k = _keys[keyId];
        if (k.modulus.length == 0) revert UnknownKey();
        if (block.timestamp > k.redeemUntil) revert KeyExpired();
        if (tokens.length == 0) revert NothingToRedeem();
        bytes memory n = k.modulus;
        for (uint256 i = 0; i < tokens.length; i++) {
            bytes32 id = keccak256(abi.encode(keyId, tokens[i].serial));
            if (spent[id]) revert AlreadySpent(tokens[i].serial);
            if (!verify(keyId, tokens[i].serial, tokens[i].sig, n)) revert BadSignature(tokens[i].serial);
            spent[id] = true;
        }
        amount = uint256(k.value) * tokens.length;
        if (totalRedeemed + amount > totalDeposited) revert Insolvent();
        totalRedeemed += amount;
        token.safeTransfer(to, amount);
        emit Redeemed(to, keyId, tokens.length, amount);
    }

    function isSpent(uint256 keyId, bytes32 serial) external view returns (bool) {
        return spent[keccak256(abi.encode(keyId, serial))];
    }

    /// @notice sig^e mod n == FDH(serial) mod n
    function verify(uint256 keyId, bytes32 serial, bytes calldata sig, bytes memory n) public view returns (bool) {
        if (sig.length != n.length) return false;
        bytes memory m = _modexp(fdh(serial, keyId), 1, n);
        bytes memory s = _modexp(sig, E, n);
        return keccak256(m) == keccak256(s);
    }

    /// @notice Full-domain hash: eight SHA-256 blocks over (msg || counter), 256 bytes.
    function fdh(bytes32 serial, uint256 keyId) public view returns (bytes memory h) {
        bytes memory m = abi.encodePacked("seedstake.credit.v1", serial, keyId, domain, block.chainid);
        h = new bytes(256);
        for (uint8 i = 0; i < 8; i++) {
            bytes32 b = sha256(abi.encodePacked(m, i));
            assembly {
                mstore(add(add(h, 32), mul(i, 32)), b)
            }
        }
    }

    function _modexp(bytes memory base, uint256 exponent, bytes memory modulus)
        internal
        view
        returns (bytes memory out)
    {
        bytes memory input = abi.encodePacked(base.length, uint256(32), modulus.length, base, exponent, modulus);
        out = new bytes(modulus.length);
        bool ok;
        assembly {
            ok := staticcall(gas(), 0x05, add(input, 32), mload(input), add(out, 32), mload(modulus))
        }
        require(ok, "modexp");
    }

    // ------------------------------------------------------------------ ERC-2771 plumbing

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
