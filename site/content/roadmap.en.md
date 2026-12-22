---
title: Roadmap
h1: "What is built, what is next, and what has to happen before mainnet"
description: "Seedstake's roadmap: the working prototype, the testnet phase, the hardening work required before mainnet (Nym-only miner endpoints, VRF committees, an external audit) and later plans."
kicker: Roadmap
lead: "No dates are promised beyond the current phase. Each item moves when it is done and tested, and anything that touches funds waits for an external audit."
---

## Built <span class="chip done">Done</span>

The prototype runs end to end on a local chain and is covered by 116 automated tests.

- **Bounty contracts.** Per-copy, per-epoch payments; top-ups; refunds of unpaid cells; curation of licences.
- **Verification.** An open verifier set; random five-member committees per bounty and epoch; commit–reveal voting; BitTorrent v2 probes with 64 Merkle-proven random blocks and a timing test against relays.
- **Storage proofs.** On-chain SHA-256 Merkle checks that keep an honest miner's stake safe from a dishonest committee.
- **Per-file bounties.** One bounty covers every torrent that contains a given file.
- **Sealed endpoints.** Miner addresses committed on chain and sealed each epoch to the committee with ML-KEM-768.
- **Nym everywhere.** Miner, verifier and web-app traffic through the Nym mixnet, fail-closed, with a connection ledger and an evidence tool.
- **Gasless private transactions.** Offline EIP-712 signing, relaying through `mixFetch`, an ERC-2771 forwarder and EIP-2612 permits.
- **Product.** Bilingual web app, documentation site, whitepaper, network page, deployment tooling.

## Testnet <span class="chip now">Now</span>

- Deploy to BNB Smart Chain testnet and publish the addresses on the [network page](../network/).
- Run the live-mixnet evidence report (`tools/nym_evidence.py`) against the real Nym network and publish the results.
- Public demo bounties for a few well-known open models, with invited miners and verifiers.
- Submission to the BNB Chain Privacy Hackathon (Nym track).

## Hardening before mainnet <span class="chip next">Next</span>

These items close the gaps listed in the [whitepaper](../whitepaper/#s14). Mainnet does not happen without them.

- **Nym-only miner endpoints.** Let miners be reachable only through a Nym address, so verifiers can probe without ever learning an IP. This is the fix for sybil verifiers collecting addresses.
- **Unbiasable committees.** Replace the block-hash seed with a VRF or the chain's native randomness.
- **Timelocked administration.** Put parameter changes, pausing and treasury moves behind a multisig and a timelock.
- **Hardened cryptography.** Move ML-KEM to a reviewed, constant-time implementation.
- **External audit** of the contracts and the sealing code, with the report published on the [security page](../security/).
- **Bug bounty**, with amounts published before any real funds are accepted.

## Private access, next <span class="chip next">Next</span>

- **Attested inference.** Nodes running in confidential-computing hardware, with clients verifying remote attestation before sending a prompt, so the node operator cannot read it either.
- **Nym zk-nym credentials** as the anonymous payment token, in place of our own blind signatures.
- **SDK and agent-framework integrations**, so an agent switches to private inference with one setting.
- **Buying tokens in the browser** with a wallet, through the relayer.
- **Third-party APIs as an optional node backend.** The same private pipeline in front of other providers' models, with the node operator responsible for the provider's terms. The prompt then also reaches that provider, without your identity.
- **Canary checks** that catch a node answering with a cheaper model than it registered.

## Mainnet beta <span class="chip later">Later</span>

- Capped bounty sizes and a small curator multisig.
- A public API for the availability index, so anyone can check how many independent copies of a model exist.
- More relayers, run by different operators.

## Open network <span class="chip later">Later</span>

- Parameters and curation handed to governance.
- Miner reputation that carries across bounties.
- Other EVM chains where sponsors already hold stablecoins.
