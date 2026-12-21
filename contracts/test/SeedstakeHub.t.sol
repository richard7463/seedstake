// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Base} from "./Base.t.sol";
import {SeedstakeHub} from "../src/SeedstakeHub.sol";

contract SeedstakeHubTest is Base {
    // ================================================================ bounties

    function test_create_matchesPitchExample() public {
        uint256 id = _create(5, 12, false);
        SeedstakeHub.Bounty memory b = hub.getBounty(id);
        assertEq(uint8(b.status), uint8(SeedstakeHub.Status.Pending));
        assertEq(b.rewardPerSlot, BUDGET / 60);
        assertApproxEqAbs(_net(id), 150e18, 1e3);
        assertEq(b.stakePerSlot, b.rewardPerSlot * 2);
        _solvent();
    }

    function test_create_guards() public {
        SeedstakeHub.NewBounty memory p = _params(2, 2, false);
        p.infohash = bytes32(0);
        vm.prank(sponsor);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.createBounty(p);

        p = _params(17, 2, false);
        vm.prank(sponsor);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.createBounty(p);

        p = _params(2, 2, false);
        p.epochLength = 10 minutes;
        vm.prank(sponsor);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.createBounty(p);

        p = _params(2, 2, true);
        p.totalBlocks = 0; // content root without block count
        vm.prank(sponsor);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.createBounty(p);

        p = _params(2, 2, false);
        p.budget = 3; // reward rounds to zero
        vm.prank(sponsor);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.createBounty(p);
    }

    function test_rejectAndCancelRefund() public {
        uint256 id = _create(2, 2, false);
        vm.prank(curator);
        hub.curate(id, false);
        uint256 before = usd.balanceOf(sponsor);
        vm.prank(sponsor);
        hub.withdrawRemainder(id);
        assertEq(usd.balanceOf(sponsor) - before, BUDGET);

        uint256 id2 = _create(2, 2, false);
        vm.prank(sponsor);
        hub.cancel(id2);
        vm.prank(sponsor);
        hub.withdrawRemainder(id2);

        uint256 id3 = _active(2, 2, false);
        vm.prank(sponsor);
        vm.expectRevert(SeedstakeHub.BadStatus.selector);
        hub.withdrawRemainder(id3);
        _solvent();
    }

    function test_onlyCuratorCurates() public {
        uint256 id = _create(2, 2, false);
        vm.prank(sponsor);
        vm.expectRevert();
        hub.curate(id, true);
    }

    // ================================================================ verifiers

    function test_verifierLifecycle() public {
        address v = vs[0];
        vm.prank(v);
        vm.expectRevert(SeedstakeHub.VerifierState.selector);
        hub.registerVerifier(); // already registered
        assertEq(hub.verifierCount(), 4);

        vm.prank(v);
        hub.exitVerifier();
        assertEq(hub.verifierCount(), 3);
        vm.prank(v);
        vm.expectRevert(SeedstakeHub.VerifierState.selector);
        hub.withdrawVerifierStake(); // still unbonding

        vm.warp(block.timestamp + hub.unbonding());
        uint256 before = usd.balanceOf(v);
        vm.prank(v);
        hub.withdrawVerifierStake();
        assertEq(usd.balanceOf(v) - before, hub.verifierStake());
        _solvent();
    }

    function test_committeeDrawnAtCurationAndEachSettlement() public {
        uint256 id = _active(2, 3, false);
        address[] memory c0 = hub.getCommittee(id, 0);
        assertEq(c0.length, 4); // committeeSize 5 > 4 verifiers
        for (uint256 i; i < c0.length; i++) {
            for (uint256 j = i + 1; j < c0.length; j++) {
                assertTrue(c0[i] != c0[j], "duplicate member");
            }
        }
        assertEq(hub.getCommittee(id, 1).length, 0);
        _epoch(id, 0, 0);
        assertEq(hub.getCommittee(id, 1).length, 4);
    }

    function test_committeeIsRandomSubsetWhenManyVerifiers() public {
        for (uint256 i; i < 6; i++) {
            address v = makeAddr(string(abi.encodePacked("extra", vm.toString(i))));
            _fund(v);
            vm.prank(v);
            hub.registerVerifier();
        }
        uint256 id = _active(1, 2, false);
        assertEq(hub.getCommittee(id, 0).length, 5);
    }

    function test_commitRevealGuards() public {
        uint256 id = _active(2, 3, false);
        address v = hub.getCommittee(id, 0)[0];
        bytes32 c = hub.commitmentOf(id, 0, 1, bytes32(0), bytes32("s"), v);

        vm.prank(v);
        vm.expectRevert(SeedstakeHub.WrongWindow.selector);
        hub.commit(id, 0, c); // epoch not over

        vm.warp(hub.epochEnd(id, 0));
        address outsider = makeAddr("outsider");
        vm.prank(outsider);
        vm.expectRevert(SeedstakeHub.NotInCommittee.selector);
        hub.commit(id, 0, c);

        vm.prank(v);
        hub.commit(id, 0, c);
        vm.prank(v);
        vm.expectRevert(SeedstakeHub.AlreadyCommitted.selector);
        hub.commit(id, 0, c);

        vm.prank(v);
        vm.expectRevert(SeedstakeHub.WrongWindow.selector);
        hub.reveal(id, 0, 1, bytes32(0), bytes32("s")); // reveal window not open

        vm.warp(hub.epochEnd(id, 0) + hub.commitWindow());
        vm.prank(v);
        vm.expectRevert(SeedstakeHub.BadReveal.selector);
        hub.reveal(id, 0, 3, bytes32(0), bytes32("s")); // different mask than committed
        vm.prank(v);
        hub.reveal(id, 0, 1, bytes32(0), bytes32("s"));
        vm.prank(v);
        vm.expectRevert(SeedstakeHub.BadReveal.selector);
        hub.reveal(id, 0, 1, bytes32(0), bytes32("s"));
        assertEq(hub.passCount(id, 0, 0), 1);
    }

    function test_lateCommitRejected() public {
        uint256 id = _active(1, 3, false);
        address v = hub.getCommittee(id, 0)[0];
        vm.warp(hub.epochEnd(id, 0) + hub.commitWindow());
        vm.prank(v);
        vm.expectRevert(SeedstakeHub.WrongWindow.selector);
        hub.commit(id, 0, bytes32("x"));
    }

    // ================================================================ settlement

    function test_fullLifecycle() public {
        uint256 id = _active(3, 4, false);
        _join(id, m1, 0, "1.1.1.1:6881");
        _join(id, m2, 1, "2.2.2.2:6881");
        _join(id, m3, 2, "3.3.3.3:6881");
        SeedstakeHub.Bounty memory b = hub.getBounty(id);
        uint256 net = _net(id);
        uint256 fee = b.rewardPerSlot - net;
        uint256 vcut = (fee * 5000) / 10_000;

        _epoch(id, 0, 7); // nobody active yet
        assertEq(hub.claimable(m1), 0);
        _epoch(id, 1, 3); // m3 fails
        _epoch(id, 2, 3); // m3 fails again -> slashed
        assertEq(hub.claimable(m1), 2 * net);
        assertEq(hub.getSlot(id, 2).miner, address(0));
        // 4 paid slot-epochs; verifier cut split over 4 revealers each time.
        assertEq(hub.claimable(vs[0]) + hub.claimable(vs[1]) + hub.claimable(vs[2]) + hub.claimable(vs[3]), 4 * vcut);
        assertEq(hub.treasuryAccrued(), 4 * (fee - vcut));
        _solvent();

        _epoch(id, 3, 1); // m2 fails once in the last epoch, no slash
        assertEq(uint8(hub.getBounty(id).status), uint8(SeedstakeHub.Status.Ended));
        assertEq(hub.claimable(m1), 3 * net + b.stakePerSlot);
        assertEq(hub.claimable(m2), 2 * net + b.stakePerSlot);
        _solvent();
    }

    function test_silentVerifierIsPenalized() public {
        uint256 id = _active(1, 3, false);
        _join(id, m1, 0, "1.1.1.1:6881");
        address[] memory c = hub.getCommittee(id, 0);
        _vote(id, 0, 1, 1); // member 0 stays silent
        _settle(id, 0);
        (uint256 stake,,,) = hub.verifiers(c[0]);
        assertEq(stake, hub.verifierStake() - hub.verifierStake() / 10);
        (uint256 stake1,,,) = hub.verifiers(c[1]);
        assertEq(stake1, hub.verifierStake());
        assertEq(hub.treasuryAccrued(), hub.verifierStake() / 10);
        _solvent();
    }

    function test_tooFewRevealsVoidsEpoch() public {
        uint256 id = _active(1, 4, false);
        _join(id, m1, 0, "1.1.1.1:6881");
        _epoch(id, 0, 0);
        _vote(id, 1, 0, 14); // only one of four reveals; minReveals = 3
        _settle(id, 1);
        assertEq(hub.getSlot(id, 0).strikes, 0, "void epoch: no strike");
        assertEq(hub.claimable(m1), 0, "void epoch: no pay");
    }

    function test_quorumTwoThirds() public {
        uint256 id = _active(1, 4, false);
        _join(id, m1, 0, "1.1.1.1:6881");
        _epoch(id, 0, 0);
        address[] memory c = hub.getCommittee(id, 1);
        uint256 end = hub.epochEnd(id, 1);
        vm.warp(end);
        uint256[4] memory masks = [uint256(1), 1, 1, 0]; // 3 of 4 pass = 75% >= 66.67%
        for (uint256 j; j < 4; j++) {
            bytes32 cm = hub.commitmentOf(id, 1, masks[j], 0, bytes32(j), c[j]);
            vm.prank(c[j]);
            hub.commit(id, 1, cm);
        }
        vm.warp(end + hub.commitWindow());
        for (uint256 j; j < 4; j++) {
            vm.prank(c[j]);
            hub.reveal(id, 1, masks[j], 0, bytes32(j));
        }
        _settle(id, 1);
        assertEq(hub.claimable(m1), _net(id));
    }

    function test_leaveAndRejoin() public {
        uint256 id = _active(1, 4, false);
        _join(id, m1, 0, "1.1.1.1:6881");
        _epoch(id, 0, 0);
        vm.prank(m1);
        hub.requestLeave(id, 0);
        _epoch(id, 1, 1);
        assertEq(hub.claimable(m1), _net(id) + hub.getBounty(id).stakePerSlot);
        _join(id, m2, 0, "2.2.2.2:6881");
        _solvent();
    }

    function test_joinGuards() public {
        uint256 id = _active(3, 3, false);
        _join(id, m1, 0, "1.2.3.4:6881");
        vm.prank(m2);
        vm.expectRevert(SeedstakeHub.SlotTaken.selector);
        hub.join(id, 0, "5.6.7.8:6881", bytes32(0), "");
        vm.prank(m1);
        vm.expectRevert(SeedstakeHub.AlreadyInBounty.selector);
        hub.join(id, 1, "9.9.9.9:6881", bytes32(0), "");
        vm.prank(m2);
        vm.expectRevert(SeedstakeHub.DuplicateEndpoint.selector);
        hub.join(id, 1, "1.2.3.4:6881", bytes32(0), "");
        vm.warp(hub.epochEnd(id, 1));
        vm.prank(m2);
        vm.expectRevert(SeedstakeHub.TooLate.selector);
        hub.join(id, 1, "5.6.7.8:6881", bytes32(0), "");
    }

    function test_topUp() public {
        uint256 id = _active(2, 4, false);
        _epoch(id, 0, 0);
        uint256 r0 = hub.getBounty(id).rewardPerSlot;
        vm.prank(m3);
        hub.topUp(id, 600e18);
        assertEq(hub.getBounty(id).rewardPerSlot, r0 + 100e18);
        _solvent();
    }

    function test_paramsBounded() public {
        SeedstakeHub.Params memory p = SeedstakeHub.Params({
            feeBps: 1000,
            verifierShareBps: 5000,
            quorumBps: 6667,
            stakeMultiplierBps: 20_000,
            missPenaltyBps: 1000,
            committeeSize: 5,
            minReveals: 3,
            maxStrikes: 2,
            maxSoftStrikes: 3,
            proofBlocks: 2,
            commitWindow: 12 hours,
            revealWindow: 12 hours,
            minEpochLength: 1 hours,
            maxEpochLength: 31 days,
            unbonding: 35 days,
            verifierStake: 1000e18
        });
        vm.prank(admin);
        hub.setParams(p);
        p.unbonding = 30 days; // shorter than an epoch + windows: committees could escape penalties
        vm.prank(admin);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.setParams(p);
        p.unbonding = 35 days;
        p.minReveals = 6; // more than the committee
        vm.prank(admin);
        vm.expectRevert(SeedstakeHub.BadParams.selector);
        hub.setParams(p);
        vm.prank(m1);
        vm.expectRevert();
        hub.setParams(p);
    }

    function test_pauseBlocksJoinButNotClaim() public {
        uint256 id = _active(1, 3, false);
        _join(id, m1, 0, "1.1.1.1:6881");
        vm.prank(m1);
        hub.requestLeave(id, 0);
        _epoch(id, 0, 0);
        vm.prank(admin);
        hub.pause();
        vm.prank(m2);
        vm.expectRevert();
        hub.join(id, 0, "2.2.2.2:6881", bytes32(0), "");
        vm.prank(m1);
        hub.claim(); // stake returned after leaving is still withdrawable
    }

    // ================================================================ storage proofs

    function test_storageProofAcceptsHonestBlocks() public {
        uint256 id = _active(2, 4, true);
        _join(id, m1, 0, "1.1.1.1:6881");
        _prove(id, m1, 0);
        assertTrue(hub.storageProven(id, 0, 0));
        // Every one of the five global blocks has a valid honest proof.
        for (uint64 g; g < 5; g++) {
            SeedstakeHub.BlockProof memory p = _proof(g);
            assertEq(p.data.length, g == 3 ? 100 : (g == 4 ? 500 : 16384));
        }
    }

    function test_storageProofProtectsStakeFromDishonestCommittee() public {
        uint256 id = _active(1, 6, true);
        _join(id, m1, 0, "1.1.1.1:6881");
        uint256 stake = hub.getBounty(id).stakePerSlot;
        _epoch(id, 0, 0);
        for (uint256 e = 1; e <= 2; e++) {
            _prove(id, m1, 0);
            _epoch(id, e, 0); // committee says fail
        }
        SeedstakeHub.Slot memory s = hub.getSlot(id, 0);
        assertEq(s.miner, m1, "not slashed: storage proven");
        assertEq(s.strikes, 0);
        assertEq(s.softStrikes, 2);
        _prove(id, m1, 0);
        _epoch(id, 3, 0); // third soft strike: slot freed, stake returned
        assertEq(hub.getSlot(id, 0).miner, address(0));
        assertEq(hub.claimable(m1), stake);
        _solvent();
    }

    function test_noProofMeansSlash() public {
        uint256 id = _active(1, 5, true);
        _join(id, m1, 0, "1.1.1.1:6881");
        _epoch(id, 0, 0);
        _epoch(id, 1, 0);
        _epoch(id, 2, 0);
        assertEq(hub.getSlot(id, 0).miner, address(0));
        assertEq(hub.claimable(m1), 0);
    }

    function test_storageProofRejectsForgeries() public {
        uint256 id = _active(1, 4, true);
        _join(id, m1, 0, "1.1.1.1:6881");
        uint64[] memory want = hub.storageChallenge(id, 0, 0);
        SeedstakeHub.BlockProof[] memory ps = new SeedstakeHub.BlockProof[](want.length);

        // Wrong data
        for (uint256 j; j < want.length; j++) {
            ps[j] = _proof(want[j]);
        }
        ps[0].data[0] = bytes1(uint8(ps[0].data[0]) ^ 1);
        vm.prank(m1);
        vm.expectRevert(SeedstakeHub.BadProof.selector);
        hub.proveStorage(id, 0, ps);

        // A block that was not challenged
        for (uint256 j; j < want.length; j++) {
            ps[j] = _proof((want[j] + 1) % 5);
        }
        vm.prank(m1);
        vm.expectRevert(SeedstakeHub.BadProof.selector);
        hub.proveStorage(id, 0, ps);

        // Forged content path
        for (uint256 j; j < want.length; j++) {
            ps[j] = _proof(want[j]);
        }
        ps[0].contentPath[0] = bytes32(uint256(1));
        vm.prank(m1);
        vm.expectRevert(SeedstakeHub.BadProof.selector);
        hub.proveStorage(id, 0, ps);

        // Wrong number of proofs
        vm.prank(m1);
        vm.expectRevert(SeedstakeHub.BadProof.selector);
        hub.proveStorage(id, 0, new SeedstakeHub.BlockProof[](1));

        // Not the slot's miner
        for (uint256 j; j < want.length; j++) {
            ps[j] = _proof(want[j]);
        }
        vm.prank(m2);
        vm.expectRevert(SeedstakeHub.NotMiner.selector);
        hub.proveStorage(id, 0, ps);
    }

    function test_v1BountyHasNoStorageProofs() public {
        uint256 id = _active(1, 3, false);
        _join(id, m1, 0, "1.1.1.1:6881");
        vm.expectRevert(SeedstakeHub.NoContentRoot.selector);
        hub.storageChallenge(id, 0, 0);
    }

    // ================================================================ fuzz

    /// forge-config: default.fuzz.runs = 96
    function testFuzz_solvent(uint256 seed) public {
        uint256 id = _active(3, 5, true);
        _join(id, m1, 0, "1.1.1.1:6881");
        _join(id, m2, 1, "2.2.2.2:6881");
        _join(id, m3, 2, "3.3.3.3:6881");
        for (uint256 e; e < 5; e++) {
            uint256 r = uint256(keccak256(abi.encode(seed, e)));
            if (r & 0x100 != 0 && hub.getSlot(id, 0).miner == m1) _prove(id, m1, 0);
            _vote(id, e, r & 7, (r >> 4) & 0xf);
            _settle(id, e);
            _solvent();
        }
        assertEq(uint8(hub.getBounty(id).status), uint8(SeedstakeHub.Status.Ended));
        assertEq(hub.totalStaked(), 0);
    }
}
