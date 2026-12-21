---
title: Changelog
h1: Changelog
description: "Every Seedstake release and what changed, from the first bounty contract to sealed endpoints, Nym routing, relayed transactions and the website."
kicker: Changelog
lead: "All releases so far are prototypes for testnets. Version numbers follow the order the work was done."
toc: "no"
---

## 0.7 · Privacy for the people who use the models

- Private inference: CreditVault (deposit, issuer keys, on-chain redemption of Chaum RSA blind-signature tokens with the modexp precompile), InferenceRegistry, token issuer, inference node, client, and an OpenAI-compatible local proxy. Prompts sealed with ML-KEM-768 and sent through Nym.
- Private download (`seedstake get`): torrent, trackers and peer connections through Nym; DHT, uTP and UPnP off; fail-closed.
- Bypass tripwire: with `--nym`, any connection, UDP datagram or DNS lookup that is not addressed to the proxy is blocked and logged.
- Browser request guard and Content Security Policy: with Nym on, page requests that would bypass mixFetch are blocked and counted.
- Routing report in the four parts the Nym track asks for, a flow inventory, a /routing/ page, and `tools/go_live.py` for a one-command testnet run.
- BNB Greenfield `gnfd://` addresses for torrents; BscScan verification in the deploy script.
- Fix: a sealed seeder no longer stays paused.

## 0.6 · Website, whitepaper and engineering

- New website: landing page, network page with live on-chain data, roadmap, security page, brand kit, terms and privacy policy.
- Documentation site with 13 pages in English and Chinese, including a Nym setup guide and a glossary, with search and an outline for every page.
- Whitepaper in English and Chinese, on the web and as PDF, including a quantitative security analysis.
- `llms.txt` and `llms-full.txt` so AI agents can read the whole project.
- Repository: MIT license, security policy, contribution guide, continuous integration for contracts, node software and the web app, and a triaged Slither report.

## 0.5 · Private transactions and English

- Transactions from the web app no longer come from the user's address: the wallet signs EIP-712 requests offline, they travel through Nym to a relayer, and an ERC-2771 forwarder submits them. Approvals use EIP-2612 permits. Users need no gas.
- Relayer service with a function allowlist, gas and deadline limits, simulation before sending and rate limiting.
- Full English interface, with the language following the browser and shared across the site.
- Hackathon submission document and a demo video.

## 0.4 · Privacy layer

- Sealed endpoints: miner addresses committed on chain and sealed each epoch to the committee with ML-KEM-768, HKDF-SHA256 and AES-256-GCM.
- Verifiers register ML-KEM public keys; reports name sealed slots only by commitment.
- Nym routing for miners and verifiers through the SOCKS5 client, fail-closed, with a connection ledger; UDP trackers skipped.
- Nym switch in the web app, reading the chain through `mixFetch`.
- `tools/nym_evidence.py` for live-mixnet evidence.

## 0.3 · Per-file bounties and the web app

- Bounties can protect a single file, covering every torrent that contains it.
- Web app for posting bounties (torrent parsing and content commitments in the browser), taking slots, claiming, verifier registration and the availability index.
- Deployment tooling for testnets, with Docker Compose for verifiers.
- Redesigned interface built around the replica grid.

## 0.2 · Open verification

- Anyone can join the verifier set by staking; five-member committees are drawn at random per bounty and epoch.
- Commit–reveal voting, missed-reveal penalties and a verifier share of protocol fees.
- On-chain storage proofs with soft and hard strikes, so a dishonest committee cannot take an honest miner's stake.
- Timing test against miners who fetch data on demand.

## 0.1 · First working version

- Bounty contract with per-copy, per-epoch payments and refunds.
- Verifier that probes miners over BitTorrent with random blocks.
- Miner command line and the availability index.
