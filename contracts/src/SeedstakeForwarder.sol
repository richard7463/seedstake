// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {ERC2771Forwarder} from "@openzeppelin/contracts/metatx/ERC2771Forwarder.sol";

/// EIP-712 forwarder (OpenZeppelin): checks the signature, nonce and deadline of a signed call and
/// executes it on the target with the signer appended, so the hub sees the signer as the sender.
contract SeedstakeForwarder is ERC2771Forwarder {
    constructor() ERC2771Forwarder("SeedstakeForwarder") {}
}
