// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Base} from "./Base.t.sol";
import {SeedstakeHub} from "../src/SeedstakeHub.sol";

/// Sealed endpoints: the chain only holds a salted commitment of where a replica is served;
/// the endpoint itself reaches each epoch's committee encrypted to its ML-KEM keys.
contract SealedTest is Base {
    event EndpointSealed(uint256 indexed id, uint8 indexed slot, uint64 indexed epoch, address[] to, bytes[] blobs);
    event KemKeySet(address indexed verifier, bytes key);

    function _commit(string memory ep, bytes32 salt) internal pure returns (bytes32) {
        return keccak256(abi.encode(ep, salt));
    }

    function test_kemKeyLengthChecked() public {
        vm.prank(vs[0]);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.setKemKey(new bytes(800));

        bytes memory key = new bytes(1184);
        key[0] = 0x42;
        vm.expectEmit(true, false, false, true);
        emit KemKeySet(vs[0], key);
        vm.prank(vs[0]);
        hub.setKemKey(key);
        assertEq(hub.kemKeyHash(vs[0]), keccak256(key));
    }

    function test_sealedJoinStoresNoEndpoint() public {
        uint256 id = _active(3, 6, true);
        bytes32 c = _commit("203.0.113.7:6881", bytes32(uint256(7)));
        vm.prank(m1);
        hub.joinSealed(id, 0, c, bytes32(0), "");
        SeedstakeHub.Slot[] memory s = hub.getSlots(id);
        assertEq(s[0].miner, m1);
        assertEq(bytes(s[0].endpoint).length, 0);
        assertEq(s[0].endpointCommit, c);

        // the same endpoint with a different salt is a different commitment: the chain cannot tell,
        // verifiers catch duplicates after decrypting
        vm.prank(m2);
        hub.joinSealed(id, 1, _commit("203.0.113.7:6881", bytes32(uint256(8))), bytes32(0), "");
        // reusing the exact commitment is refused
        vm.prank(m3);
        vm.expectRevert(SeedstakeHub.DuplicateEndpoint.selector);
        hub.joinSealed(id, 2, c, bytes32(0), "");
        // an empty commitment is refused
        vm.prank(m3);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.joinSealed(id, 2, bytes32(0), bytes32(0), "");
    }

    function test_publicAndSealedSlotsMix() public {
        uint256 id = _active(3, 6, true);
        _join(id, m1, 0, "198.51.100.1:6881");
        vm.prank(m2);
        hub.joinSealed(id, 1, _commit("198.51.100.1:6881", bytes32(uint256(1))), bytes32(0), "");
        _join(id, m3, 2, "198.51.100.3:6881");
        SeedstakeHub.Slot[] memory s = hub.getSlots(id);
        assertEq(s[0].endpointCommit, bytes32(0));
        assertTrue(s[1].endpointCommit != bytes32(0));
    }

    function test_sealEndpointOnlyByMinerOfSealedSlot() public {
        uint256 id = _active(2, 6, true);
        vm.prank(m1);
        hub.joinSealed(id, 0, _commit("a:1", bytes32(uint256(1))), bytes32(0), "");
        _join(id, m2, 1, "b:2");

        address[] memory to = hub.getCommittee(id, 0);
        bytes[] memory blobs = new bytes[](to.length);
        for (uint256 i; i < to.length; i++) {
            blobs[i] = new bytes(1200);
        }

        vm.prank(m2);
        vm.expectRevert(SeedstakeHub.NotMiner.selector);
        hub.sealEndpoint(id, 0, 0, to, blobs);

        vm.prank(m2); // a public slot has nothing to seal
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.sealEndpoint(id, 1, 0, to, blobs);

        vm.prank(m1);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.sealEndpoint(id, 0, 0, to, new bytes[](0));

        vm.expectEmit(true, true, true, true);
        emit EndpointSealed(id, 0, 1, to, blobs);
        vm.prank(m1);
        hub.sealEndpoint(id, 0, 1, to, blobs);
    }

    function test_sealedSlotSettlesLikeAnyOther() public {
        uint256 id = _active(2, 4, true);
        vm.prank(m1);
        hub.joinSealed(id, 0, _commit("a:1", bytes32(uint256(1))), bytes32(0), "");
        _epoch(id, 0, 0); // joined during epoch 0, active from epoch 1
        _epoch(id, 1, 1);
        assertEq(hub.claimable(m1), _net(id));
    }
}
