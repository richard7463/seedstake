// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Test} from "forge-std/Test.sol";
import {SeedstakeHub} from "../src/SeedstakeHub.sol";
import {MockUSD} from "../src/MockUSD.sol";
import {SeedstakeForwarder} from "../src/SeedstakeForwarder.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";

/// Random sequences of every state-changing call, including verifier churn and
/// partial commit/reveal participation.
contract Handler is Test {
    SeedstakeHub public hub;
    MockUSD public usd;
    address admin;
    address[] public actors;
    uint256[] public ids;

    constructor(SeedstakeHub hub_, MockUSD usd_, address admin_) {
        hub = hub_;
        usd = usd_;
        admin = admin_;
        for (uint256 i; i < 10; i++) {
            address a = address(uint160(0x1000 + i));
            actors.push(a);
            usd.mint(a, 1e30);
            vm.prank(a);
            usd.approve(address(hub), type(uint256).max);
        }
        for (uint256 i = 6; i < 10; i++) {
            vm.prank(actors[i]);
            hub.registerVerifier();
        }
    }

    function _actor(uint256 s) internal view returns (address) {
        return actors[s % actors.length];
    }

    function _id(uint256 s) internal view returns (uint256) {
        return ids.length == 0 ? 0 : ids[s % ids.length];
    }

    function create(uint256 s, uint8 replicas, uint16 epochs, uint256 budget) external {
        SeedstakeHub.NewBounty memory p;
        p.infohash = bytes32(s | 1);
        p.metaURI = "m";
        p.sizeBytes = 1000;
        p.replicas = uint8(bound(replicas, 1, 4));
        p.epochs = uint16(bound(epochs, 1, 4));
        p.epochLength = 1 hours;
        p.budget = bound(budget, 1e18, 1e24);
        vm.prank(_actor(s));
        try hub.createBounty(p) returns (uint256 id) {
            ids.push(id);
            vm.prank(admin);
            hub.curate(id, s % 5 != 0);
        } catch {}
    }

    function join(uint256 s, uint8 slot) external {
        uint256 id = _id(s);
        if (id == 0) return;
        vm.prank(_actor(s >> 8));
        try hub.join(id, slot % 4, string(abi.encodePacked("ep", vm.toString(s % 1000))), bytes32(0), "") {} catch {}
    }

    function topUp(uint256 s, uint256 amount) external {
        uint256 id = _id(s);
        if (id == 0) return;
        vm.prank(_actor(s >> 4));
        try hub.topUp(id, bound(amount, 1e18, 1e22)) {} catch {}
    }

    function voteAndSettle(uint256 s, uint256 mask, uint256 silent) external {
        uint256 id = _id(s);
        if (id == 0) return;
        SeedstakeHub.Bounty memory b = hub.getBounty(id);
        if (b.status != SeedstakeHub.Status.Active) return;
        uint256 e = b.settledEpochs;
        address[] memory c = hub.getCommittee(id, e);
        uint256 end = hub.epochEnd(id, e);
        if (block.timestamp < end) vm.warp(end);
        for (uint256 j; j < c.length; j++) {
            if (silent & (1 << j) != 0) continue;
            bytes32 cm = hub.commitmentOf(id, e, mask & 0xf, 0, bytes32(j), c[j]);
            vm.prank(c[j]);
            try hub.commit(id, e, cm) {} catch {}
        }
        if (block.timestamp < end + hub.commitWindow()) vm.warp(end + hub.commitWindow());
        for (uint256 j; j < c.length; j++) {
            vm.prank(c[j]);
            try hub.reveal(id, e, mask & 0xf, 0, bytes32(j)) {} catch {}
        }
        uint256 done = end + hub.commitWindow() + hub.revealWindow();
        if (block.timestamp < done) vm.warp(done);
        try hub.settle(id) {} catch {}
    }

    function leave(uint256 s, uint8 slot) external {
        uint256 id = _id(s);
        if (id == 0) return;
        SeedstakeHub.Slot memory sl = hub.getSlot(id, slot % 4);
        if (sl.miner == address(0)) return;
        vm.prank(sl.miner);
        try hub.requestLeave(id, slot % 4) {} catch {}
    }

    function verifierChurn(uint256 s) external {
        address a = _actor(s);
        vm.startPrank(a);
        try hub.registerVerifier() {}
        catch {
            try hub.exitVerifier() {}
            catch {
                try hub.withdrawVerifierStake() {} catch {}
            }
        }
        vm.stopPrank();
    }

    function claim(uint256 s) external {
        vm.prank(_actor(s));
        try hub.claim() {} catch {}
    }

    function withdraw(uint256 s) external {
        uint256 id = _id(s);
        if (id == 0) return;
        vm.prank(hub.getBounty(id).sponsor);
        try hub.withdrawRemainder(id) {} catch {}
    }
}

contract SeedstakeInvariantTest is Test {
    SeedstakeHub hub;
    MockUSD usd;
    Handler handler;
    address admin = makeAddr("admin");

    function setUp() public {
        usd = new MockUSD();
        hub = new SeedstakeHub(IERC20(address(usd)), admin, makeAddr("treasury"), address(new SeedstakeForwarder()));
        bytes32 role = hub.CURATOR_ROLE();
        vm.prank(admin);
        hub.grantRole(role, admin);
        handler = new Handler(hub, usd, admin);
        targetContract(address(handler));
    }

    function invariant_solvent() public view {
        assertEq(usd.balanceOf(address(hub)), hub.accounted());
    }
}
