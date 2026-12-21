// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Base} from "./Base.t.sol";
import {SeedstakeHub} from "../src/SeedstakeHub.sol";
import {ERC2771Forwarder} from "@openzeppelin/contracts/metatx/ERC2771Forwarder.sol";

/// Relayed calls: the user signs offline (EIP-712), anyone submits through the forwarder, and the hub
/// treats the signer as the sender. This is what lets a web user act without sending a transaction from
/// their own network address: the signature travels through Nym to a relayer.
contract RelayTest is Base {
    uint256 constant ALICE_PK = 0xA11CE;
    address alice;
    address relayer = makeAddr("relayer");

    bytes32 constant REQ_TYPEHASH = keccak256(
        "ForwardRequest(address from,address to,uint256 value,uint256 gas,uint256 nonce,uint48 deadline,bytes data)"
    );
    bytes32 constant PERMIT_TYPEHASH =
        keccak256("Permit(address owner,address spender,uint256 value,uint256 nonce,uint256 deadline)");

    function setUp() public override {
        super.setUp();
        alice = vm.addr(ALICE_PK);
        _fund(alice);
        vm.prank(alice);
        usd.approve(address(hub), 0); // start without an allowance: the permit must provide it
    }

    function _domain(string memory name, address verifying) internal view returns (bytes32) {
        return keccak256(
            abi.encode(
                keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
                keccak256(bytes(name)),
                keccak256("1"),
                block.chainid,
                verifying
            )
        );
    }

    function _request(uint256 pk, bytes memory data, uint48 deadline)
        internal
        view
        returns (ERC2771Forwarder.ForwardRequestData memory r)
    {
        address from = vm.addr(pk);
        bytes32 structHash = keccak256(
            abi.encode(REQ_TYPEHASH, from, address(hub), 0, 1_500_000, fwd.nonces(from), deadline, keccak256(data))
        );
        bytes32 digest =
            keccak256(abi.encodePacked("\x19\x01", _domain("SeedstakeForwarder", address(fwd)), structHash));
        (uint8 v, bytes32 rr, bytes32 s) = vm.sign(pk, digest);
        r = ERC2771Forwarder.ForwardRequestData({
            from: from,
            to: address(hub),
            value: 0,
            gas: 1_500_000,
            deadline: deadline,
            data: data,
            signature: abi.encodePacked(rr, s, v)
        });
    }

    function _permit(uint256 pk, uint256 value) internal {
        address owner = vm.addr(pk);
        uint256 deadline = block.timestamp + 1 hours;
        bytes32 structHash =
            keccak256(abi.encode(PERMIT_TYPEHASH, owner, address(hub), value, usd.nonces(owner), deadline));
        bytes32 digest = keccak256(abi.encodePacked("\x19\x01", usd.DOMAIN_SEPARATOR(), structHash));
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(pk, digest);
        vm.prank(relayer);
        usd.permit(owner, address(hub), value, deadline, v, r, s);
    }

    function test_relayedCreateBountyIsAttributedToTheSigner() public {
        _permit(ALICE_PK, BUDGET);
        bytes memory data = abi.encodeCall(SeedstakeHub.createBounty, (_params(3, 6, true)));
        ERC2771Forwarder.ForwardRequestData memory r = _request(ALICE_PK, data, uint48(block.timestamp + 1 hours));
        uint256 before = usd.balanceOf(alice);
        vm.prank(relayer);
        fwd.execute(r);
        (address sponsorOf,,,,,,,,,,,,,,,,,) = _bountyTuple(1);
        assertEq(sponsorOf, alice);
        assertEq(before - usd.balanceOf(alice), BUDGET);
        assertEq(usd.balanceOf(relayer), 0); // the relayer only paid gas
    }

    function test_relayedJoinAndSeal() public {
        uint256 id = _active(2, 6, true);
        _permit(ALICE_PK, type(uint256).max);
        bytes32 commit = keccak256(abi.encode("203.0.113.7:6881", bytes32(uint256(9))));
        bytes memory data = abi.encodeCall(SeedstakeHub.joinSealed, (id, 0, commit, bytes32(0), ""));
        vm.prank(relayer);
        fwd.execute(_request(ALICE_PK, data, uint48(block.timestamp + 1 hours)));
        assertEq(hub.getSlots(id)[0].miner, alice);

        address[] memory to = hub.getCommittee(id, 0);
        bytes[] memory blobs = new bytes[](to.length);
        for (uint256 i; i < to.length; i++) {
            blobs[i] = hex"01";
        }
        data = abi.encodeCall(SeedstakeHub.sealEndpoint, (id, 0, 0, to, blobs));
        vm.prank(relayer);
        fwd.execute(_request(ALICE_PK, data, uint48(block.timestamp + 1 hours)));
    }

    function test_relayedVerifierRegistration() public {
        _permit(ALICE_PK, type(uint256).max);
        bytes memory data = abi.encodeCall(SeedstakeHub.registerVerifier, ());
        vm.prank(relayer);
        fwd.execute(_request(ALICE_PK, data, uint48(block.timestamp + 1 hours)));
        (,, bool active,) = hub.verifiers(alice);
        assertTrue(active);
    }

    function test_tamperedExpiredAndReplayedRequestsFail() public {
        _permit(ALICE_PK, BUDGET * 3);
        bytes memory data = abi.encodeCall(SeedstakeHub.createBounty, (_params(3, 6, true)));
        ERC2771Forwarder.ForwardRequestData memory r = _request(ALICE_PK, data, uint48(block.timestamp + 1 hours));

        // someone swaps in another call under Alice's signature
        ERC2771Forwarder.ForwardRequestData memory bad = r;
        bad.data = abi.encodeCall(SeedstakeHub.createBounty, (_params(1, 1, true)));
        vm.prank(relayer);
        vm.expectRevert();
        fwd.execute(bad);

        // expired
        ERC2771Forwarder.ForwardRequestData memory old = _request(ALICE_PK, data, uint48(block.timestamp + 10));
        vm.warp(block.timestamp + 11);
        vm.prank(relayer);
        vm.expectRevert(abi.encodeWithSelector(ERC2771Forwarder.ERC2771ForwarderExpiredRequest.selector, old.deadline));
        fwd.execute(old);

        // valid once, then the nonce is spent
        r = _request(ALICE_PK, data, uint48(block.timestamp + 1 hours));
        vm.prank(relayer);
        fwd.execute(r);
        vm.prank(relayer);
        vm.expectRevert();
        fwd.execute(r);
    }

    function test_directCallsStillWork() public {
        vm.prank(alice);
        usd.approve(address(hub), BUDGET);
        vm.prank(alice);
        uint256 id = hub.createBounty(_params(2, 4, true));
        (address sponsorOf,,,,,,,,,,,,,,,,,) = _bountyTuple(id);
        assertEq(sponsorOf, alice);
        assertTrue(hub.isTrustedForwarder(address(fwd)));
    }

    function _bountyTuple(uint256 id)
        internal
        view
        returns (
            address,
            uint8,
            uint8,
            uint8,
            bool,
            uint16,
            uint16,
            uint16,
            uint32,
            uint64,
            uint64,
            uint64,
            bytes32,
            bytes32,
            uint256,
            uint256,
            uint256,
            string memory
        )
    {
        SeedstakeHub.Bounty memory b = hub.getBounty(id);
        return (
            b.sponsor,
            uint8(b.status),
            b.replicas,
            b.contentDepth,
            b.perFile,
            b.epochs,
            b.settledEpochs,
            b.feeBps,
            b.epochLength,
            b.startTime,
            b.sizeBytes,
            b.totalBlocks,
            b.infohash,
            b.contentRoot,
            b.rewardPerSlot,
            b.stakePerSlot,
            b.balance,
            b.metaURI
        );
    }
}
