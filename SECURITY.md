# Security policy

**Status: prototype, testnet only, not audited.** Do not send real funds to any Seedstake contract until an audit report is listed below.

## Reporting a vulnerability

Please report security problems privately. Do not open a public issue.

1. Use GitHub's private vulnerability reporting: **Security → Report a vulnerability** on this repository.
2. Describe the affected component (contracts, node software, relayer, web app), the steps to reproduce, and the impact you expect.
3. We will confirm receipt, keep you informed while we work on a fix, and credit you when the issue is disclosed, unless you prefer not to be named.

### Scope

| In scope | Out of scope |
|---|---|
| `contracts/src/*` | Third-party services: Nym, RPC providers, wallets |
| Endpoint sealing and routing in `py/seedstake/` (`pq.py`, `net.py`, `verifier.py`, `relay.py`) | Denial of service by spending gas |
| The relayer service | Findings that need a compromised user device |
| The web app in `web/` | Issues already listed under known limits |

## Known limits

These are documented design limits, not vulnerabilities. They are explained in `web/whitepaper/` (§11, §14) and on the website's security page.

- Sybil verifiers can collect sealed miner addresses over time.
- Committee randomness (`blockhash`, `prevrandao`) can be biased by block producers.
- The ML-KEM implementation (`kyber-py`) is not hardened against side channels.
- Admin and curator roles are trusted.

## Assurance so far

- 46 Foundry tests including an accounting invariant fuzz test; about 95% line coverage.
- 64 Python tests: end to end on a local chain, real BitTorrent probing, the privacy layer, the relayer and browser flows.
- Slither static analysis, every finding triaged: [`docs/audits/slither.md`](docs/audits/slither.md).

## Audits

None yet.

## Bug bounty

Planned before any real funds are accepted. Scope and amounts will be published here first.
