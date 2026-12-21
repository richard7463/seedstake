---
title: Security
h1: "Security: where the project stands, and how to report a problem"
description: "Seedstake's security status: unaudited, testnet only. Test coverage, Slither static-analysis results with triage, trusted roles, known limits, and how to report a vulnerability."
kicker: Security
lead: "The contracts have not been audited. Use testnets and test wallets only, and do not send real funds to any Seedstake contract until an audit report is published on this page."
---

<div class="callout" markdown="1">
**Status: testnet only, unaudited.** Everything on this page describes a prototype. The design's known weaknesses are listed below and in the [whitepaper](../whitepaper/#s11), with numbers.
</div>

## At a glance

| | |
|---|---|
| External audit | <span class="chip warn">Not yet</span> Required before mainnet |
| Automated tests | <span class="chip done">110 passing</span> 46 contract, 64 Python |
| Contract line coverage | About 95% |
| Invariant fuzzing | Token balance always equals tracked liabilities |
| Static analysis | Slither 0.11, 102 detectors, findings triaged below |
| Bug bounty | <span class="chip next">Planned</span> Published before real funds |

## Tests

**Contracts (Foundry, 46 tests in 6 suites).** The main suite covers the bounty lifecycle, committees, commit–reveal, settlement, strikes, slashing, storage proofs, top-ups and refunds. Separate suites cover per-file bounties, sealed endpoints and relayed calls (signer attribution, tampered, expired and replayed requests). An invariant test drives random sequences of user actions and checks after each step that the hub's token balance equals the sum of bounty balances, miner stakes, verifier stakes, claimable amounts and accrued fees.

**Node software (pytest, 64 tests).** Unit tests for the probe and the BitTorrent v2 Merkle code against libtorrent-made torrents; real seeding and probing over loopback; end-to-end bounties on a local chain with five verifiers; the privacy layer (ML-KEM sealing, fail-closed routing, nothing leaking into reports); the relayer; and browser tests of the web app in both languages.

## Static analysis

[Slither](https://github.com/crytic/slither) was run on `SeedstakeHub.sol` with OpenZeppelin excluded. Every finding was reviewed:

| Detector | Count | Assessment |
|---|---|---|
| `weak-prng` (High) | 2 | **Known limitation.** Committee draws and storage challenges derive from `blockhash` and `prevrandao`, which a block producer can bias. Documented in the whitepaper (§11.3); a VRF is on the roadmap. |
| `divide-before-multiply` (Medium) | 2 | Accepted. Rounding of 18-decimal amounts loses at most a few wei per operation, and the dust is accounted for: it stays in the bounty or goes to the treasury. |
| `uninitialized-local` (Medium) | 3 | False positive. The masks and pool start at zero by design. |
| `timestamp` (Low) | 6 | Accepted. Windows last hours to days; seconds of drift do not matter. |
| `costly-loop` (Informational) | 9 | Accepted. Loops are bounded by hard caps: at most 16 copies and 32 committee members (5 by default). |
| `dead-code` (Informational) | 1 | False positive. `_msgData` is a required override for ERC-2771. |
| `cyclomatic-complexity` (Informational) | 2 | Noted. `settle` is the most complex function and the most heavily tested. |

The full report is in the repository at `docs/audits/slither.md`.

## Trusted roles

| Role | Can | Cannot |
|---|---|---|
| Admin | Pause and unpause; change parameters within hard limits; set the treasury; withdraw accrued protocol fees | Move bounty balances, stakes or claimable funds |
| Curator | Approve or reject pending bounties | Touch funds |
| Relayer (off chain) | Refuse or delay requests | Change or forge a signed request |

The plan is to put the admin role behind a multisig and a timelock before mainnet.

## Known limits

The [privacy documentation](../docs/#/privacy) and the [whitepaper](../whitepaper/#s14) list these in full. The most important:

- Sybil verifiers can collect sealed miner addresses over time.
- Committee randomness can be biased by block producers.
- The ML-KEM implementation is not hardened against side channels.
- Tests use stand-ins for the live Nym network.

## Report a vulnerability {#disclosure}

Please report security problems privately, not in public issues.

- Use the repository's private vulnerability reporting ("Report a vulnerability" on the Security tab).
- Include the affected component (contracts, node software, relayer, web app), the steps to reproduce, and the impact you expect.
- We will confirm receipt, keep you informed while we fix the issue, and credit you when it is disclosed, unless you prefer not to be named.

**In scope:** the contracts in `contracts/src`, the sealing and routing code in `py/seedstake`, the relayer, and the web app. **Out of scope:** third-party services (Nym, RPC providers, wallets), and denial of service by spending gas.

## Bug bounty

A paid bug bounty will start before any real funds are accepted. Its scope and amounts will be published here first.

## Audit reports

None yet. Reports will be listed here with their date, scope and commit.
