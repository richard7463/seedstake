// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Test} from "forge-std/Test.sol";
import {SeedstakeHub} from "../src/SeedstakeHub.sol";
import {MockUSD} from "../src/MockUSD.sol";
import {SeedstakeForwarder} from "../src/SeedstakeForwarder.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";

/// Shared fixture: hub, stablecoin, sponsor, three miners, four staked verifiers,
/// and a two-file "v2 model" whose merkle trees are built in Solidity for storage proofs.
abstract contract Base is Test {
    SeedstakeHub hub;
    MockUSD usd;
    SeedstakeForwarder fwd;

    address admin = makeAddr("admin");
    address treasury = makeAddr("treasury");
    address curator = makeAddr("curator");
    address sponsor = makeAddr("sponsor");
    address m1 = makeAddr("m1");
    address m2 = makeAddr("m2");
    address m3 = makeAddr("m3");
    address[] vs;

    bytes32 constant IH = bytes32(uint256(0xabcdef) << 96);
    uint32 constant EPOCH = 30 days;
    uint256 constant BUDGET = 10_000e18;
    uint256 constant BS = 16384;

    // Two files: A = 3 full blocks + 100 bytes (4 blocks), B = 500 bytes (1 block).
    uint64 constant LEN_A = 3 * 16384 + 100;
    uint64 constant LEN_B = 500;
    bytes32 rootA;
    bytes32 rootB;
    bytes32 contentRoot;

    function setUp() public virtual {
        usd = new MockUSD();
        fwd = new SeedstakeForwarder();
        hub = new SeedstakeHub(IERC20(address(usd)), admin, treasury, address(fwd));
        bytes32 role = hub.CURATOR_ROLE();
        vm.prank(admin);
        hub.grantRole(role, curator);
        address[4] memory people = [sponsor, m1, m2, m3];
        for (uint256 i; i < people.length; i++) {
            _fund(people[i]);
        }
        for (uint256 i; i < 4; i++) {
            address v = makeAddr(string(abi.encodePacked("v", vm.toString(i))));
            _fund(v);
            vm.prank(v);
            hub.registerVerifier();
            vs.push(v);
        }
        rootA = _fileRoot(1, LEN_A);
        rootB = _fileRoot(2, LEN_B);
        contentRoot = sha256(abi.encodePacked(_contentLeaf(rootA, LEN_A, 0), _contentLeaf(rootB, LEN_B, 4)));
    }

    function _fund(address a) internal {
        usd.mint(a, 1_000_000e18);
        vm.prank(a);
        usd.approve(address(hub), type(uint256).max);
    }

    // ------------------------------------------------------------- bounties

    function _params(uint8 replicas, uint16 epochs, bool v2) internal view returns (SeedstakeHub.NewBounty memory p) {
        p.infohash = IH;
        p.metaURI = "file:///model.torrent";
        p.sizeBytes = LEN_A + LEN_B;
        p.replicas = replicas;
        p.epochs = epochs;
        p.epochLength = EPOCH;
        p.budget = BUDGET;
        if (v2) {
            p.contentRoot = contentRoot;
            p.contentDepth = 1;
            p.totalBlocks = 5;
        }
    }

    function _create(uint8 replicas, uint16 epochs, bool v2) internal returns (uint256 id) {
        vm.prank(sponsor);
        id = hub.createBounty(_params(replicas, epochs, v2));
    }

    function _active(uint8 replicas, uint16 epochs, bool v2) internal returns (uint256 id) {
        id = _create(replicas, epochs, v2);
        vm.prank(curator);
        hub.curate(id, true);
    }

    function _join(uint256 id, address m, uint8 slot, string memory ep) internal {
        vm.prank(m);
        hub.join(id, slot, ep, bytes32(0), "");
    }

    // ------------------------------------------------------------- verification

    /// Every committee member commits and reveals `mask`, except members listed in `silent`.
    function _vote(uint256 id, uint256 epoch, uint256 mask, uint256 silentMask) internal {
        address[] memory c = hub.getCommittee(id, epoch);
        uint256 end = hub.epochEnd(id, epoch);
        vm.warp(end);
        for (uint256 j; j < c.length; j++) {
            if (silentMask & (1 << j) != 0) continue;
            bytes32 salt = keccak256(abi.encode(j, epoch));
            bytes32 cm = hub.commitmentOf(id, epoch, mask, bytes32(j), salt, c[j]);
            vm.prank(c[j]);
            hub.commit(id, epoch, cm);
        }
        vm.warp(end + hub.commitWindow());
        for (uint256 j; j < c.length; j++) {
            if (silentMask & (1 << j) != 0) continue;
            vm.prank(c[j]);
            hub.reveal(id, epoch, mask, bytes32(j), keccak256(abi.encode(j, epoch)));
        }
    }

    function _settle(uint256 id, uint256 epoch) internal {
        vm.warp(hub.epochEnd(id, epoch) + hub.commitWindow() + hub.revealWindow());
        hub.settle(id);
    }

    function _epoch(uint256 id, uint256 epoch, uint256 mask) internal {
        _vote(id, epoch, mask, 0);
        _settle(id, epoch);
    }

    function _net(uint256 id) internal view returns (uint256) {
        SeedstakeHub.Bounty memory b = hub.getBounty(id);
        return b.rewardPerSlot - (b.rewardPerSlot * b.feeBps) / 10_000;
    }

    function _solvent() internal view {
        assertEq(usd.balanceOf(address(hub)), hub.accounted(), "ledger != token balance");
    }

    // ------------------------------------------------------------- merkle (BEP 52 style)

    function _blockData(uint256 fileSeed, uint256 i, uint256 len) internal pure returns (bytes memory d) {
        d = new bytes(len);
        for (uint256 k; k < len; k += 32) {
            bytes32 w = keccak256(abi.encode(fileSeed, i, k));
            for (uint256 t; t < 32 && k + t < len; t++) {
                d[k + t] = w[t];
            }
        }
    }

    function _blockLen(uint64 fileLen, uint256 i) internal pure returns (uint256) {
        uint256 rem = uint256(fileLen) - i * BS;
        return rem > BS ? BS : rem;
    }

    function _leaves(uint256 fileSeed, uint64 fileLen) internal pure returns (bytes32[] memory l) {
        uint256 n = (uint256(fileLen) + BS - 1) / BS;
        uint256 p = 1;
        while (p < n) p <<= 1;
        l = new bytes32[](p);
        for (uint256 i; i < n; i++) {
            l[i] = sha256(_blockData(fileSeed, i, _blockLen(fileLen, i)));
        }
    }

    function _fileRoot(uint256 fileSeed, uint64 fileLen) internal pure returns (bytes32) {
        bytes32[] memory layer = _leaves(fileSeed, fileLen);
        while (layer.length > 1) {
            bytes32[] memory up = new bytes32[](layer.length / 2);
            for (uint256 i; i < up.length; i++) {
                up[i] = sha256(abi.encodePacked(layer[2 * i], layer[2 * i + 1]));
            }
            layer = up;
        }
        return layer[0];
    }

    function _path(uint256 fileSeed, uint64 fileLen, uint256 index) internal pure returns (bytes32[] memory path) {
        bytes32[] memory layer = _leaves(fileSeed, fileLen);
        uint256 depth;
        for (uint256 x = 1; x < layer.length; x <<= 1) {
            depth++;
        }
        path = new bytes32[](depth);
        for (uint256 d; d < depth; d++) {
            path[d] = layer[index ^ 1];
            bytes32[] memory up = new bytes32[](layer.length / 2);
            for (uint256 i; i < up.length; i++) {
                up[i] = sha256(abi.encodePacked(layer[2 * i], layer[2 * i + 1]));
            }
            layer = up;
            index >>= 1;
        }
    }

    function _contentLeaf(bytes32 root, uint64 len, uint64 start) internal pure returns (bytes32) {
        return sha256(abi.encodePacked(root, len, start));
    }

    /// Honest proof for global block g of the two-file model.
    function _proof(uint64 g) internal view returns (SeedstakeHub.BlockProof memory p) {
        bytes32[] memory cpath = new bytes32[](1);
        if (g < 4) {
            p.fileRoot = rootA;
            p.fileLength = LEN_A;
            p.startBlock = 0;
            p.fileIndex = 0;
            cpath[0] = _contentLeaf(rootB, LEN_B, 4);
            p.blockPath = _path(1, LEN_A, g);
            p.data = _blockData(1, g, _blockLen(LEN_A, g));
        } else {
            p.fileRoot = rootB;
            p.fileLength = LEN_B;
            p.startBlock = 4;
            p.fileIndex = 1;
            cpath[0] = _contentLeaf(rootA, LEN_A, 0);
            p.blockPath = new bytes32[](0);
            p.data = _blockData(2, 0, LEN_B);
        }
        p.contentPath = cpath;
    }

    function _prove(uint256 id, address miner, uint8 slot) internal {
        uint64[] memory want = hub.storageChallenge(id, hub.getBounty(id).settledEpochs, slot);
        SeedstakeHub.BlockProof[] memory ps = new SeedstakeHub.BlockProof[](want.length);
        for (uint256 j; j < want.length; j++) {
            ps[j] = _proof(want[j]);
        }
        vm.prank(miner);
        hub.proveStorage(id, slot, ps);
    }
}
