// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Base} from "./Base.t.sol";
import {SeedstakeHub} from "../src/SeedstakeHub.sol";

/// Per-file bounties: the bounty protects one file (its v2 pieces root). Each miner may
/// seed any torrent that contains it, so mirrors and repackaged repos share one bounty.
contract PerFileTest is Base {
    bytes32 constant TORRENT_X = bytes32(uint256(0x111) << 96);
    bytes32 constant TORRENT_Y = bytes32(uint256(0x222) << 96);

    function _fileParams() internal view returns (SeedstakeHub.NewBounty memory p) {
        p.infohash = rootA; // the file's pieces root
        p.metaURI = "file:///shard.json";
        p.sizeBytes = LEN_A;
        p.replicas = 2;
        p.epochs = 4;
        p.epochLength = EPOCH;
        p.budget = BUDGET;
        p.contentRoot = sha256(abi.encodePacked(rootA, LEN_A, uint64(0)));
        p.contentDepth = 0;
        p.totalBlocks = 4;
        p.perFile = true;
    }

    function _activeFile() internal returns (uint256 id) {
        SeedstakeHub.NewBounty memory p = _fileParams(); // sha256 is a call: build before prank
        vm.prank(sponsor);
        id = hub.createBounty(p);
        vm.prank(curator);
        hub.curate(id, true);
    }

    function _fileProof(uint64 g) internal view returns (SeedstakeHub.BlockProof memory p) {
        p.fileRoot = rootA;
        p.fileLength = LEN_A;
        p.startBlock = 0;
        p.fileIndex = 0;
        p.contentPath = new bytes32[](0);
        p.blockPath = _path(1, LEN_A, g);
        p.data = _blockData(1, g, _blockLen(LEN_A, g));
    }

    function test_contractChecksTheFileCommitment() public {
        SeedstakeHub.NewBounty memory p = _fileParams();
        vm.prank(sponsor);
        hub.createBounty(p); // valid

        p = _fileParams();
        p.contentRoot = bytes32(uint256(1));
        vm.prank(sponsor);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.createBounty(p);

        p = _fileParams();
        p.totalBlocks = 5;
        vm.prank(sponsor);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.createBounty(p);

        p = _fileParams();
        p.contentDepth = 1;
        vm.prank(sponsor);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.createBounty(p);
    }

    function test_joinNeedsTheTorrentYouSeed() public {
        uint256 id = _activeFile();
        vm.prank(m1);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.join(id, 0, "1.1.1.1:6881", bytes32(0), "");
        vm.prank(m1);
        hub.join(id, 0, "1.1.1.1:6881", TORRENT_X, "https://example.org/x.torrent");
        SeedstakeHub.Slot memory s = hub.getSlot(id, 0);
        assertEq(s.torrent, TORRENT_X);
        assertEq(s.torrentURI, "https://example.org/x.torrent");

        // Torrent bounties take no per-slot torrent.
        uint256 t = _active(1, 3, false);
        vm.prank(m2);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.join(t, 0, "2.2.2.2:6881", TORRENT_Y, "https://example.org/y.torrent");
    }

    function test_twoMirrorsShareOneBounty() public {
        uint256 id = _activeFile();
        vm.prank(m1);
        hub.join(id, 0, "1.1.1.1:6881", TORRENT_X, "https://example.org/x.torrent");
        vm.prank(m2);
        hub.join(id, 1, "2.2.2.2:6881", TORRENT_Y, "https://example.org/y.torrent");
        _epoch(id, 0, 0);
        _epoch(id, 1, 3);
        assertEq(hub.claimable(m1), _net(id));
        assertEq(hub.claimable(m2), _net(id));
        _solvent();
    }

    function test_perFileStorageProof() public {
        uint256 id = _activeFile();
        vm.prank(m1);
        hub.join(id, 0, "1.1.1.1:6881", TORRENT_X, "https://example.org/x.torrent");
        uint64[] memory want = hub.storageChallenge(id, 0, 0);
        SeedstakeHub.BlockProof[] memory ps = new SeedstakeHub.BlockProof[](want.length);
        for (uint256 j; j < want.length; j++) {
            assertLt(want[j], 4);
            ps[j] = _fileProof(want[j]);
        }
        vm.prank(m1);
        hub.proveStorage(id, 0, ps);
        assertTrue(hub.storageProven(id, 0, 0));
    }
}
