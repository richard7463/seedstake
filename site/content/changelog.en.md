---
title: Changelog
h1: Changelog
description: "Every Seedstake release and what changed, from the first bounty contract to sealed endpoints, Nym routing, relayed transactions and the website."
kicker: Changelog
lead: "All releases so far are prototypes for testnets. Version numbers follow the order the work was done."
toc: "no"
---

## 0.9 · Agents, the new Nym SDK, and fuller evidence

- The browser now uses @nymproject/mix-fetch 3 (smolmix), the SDK Nym released at Devcon 8.
- MCP server for agents (`api mcp`): private_ask, token_balance, get_trial_tokens, list_private_nodes; refuses to start without a Nym proxy.
- Routing report: raw TCP and UDP bypass attempts, and an end-to-end private inference section with zero direct connections.
- deploy/private_api.sh runs the issuer (with anonymous trials) and an inference node on a server.
- Privacy docs mapped against the five exposure areas of BNB Chain's privacy whitepaper.
- Inference node: backend given as a base URL (…/v1) works, the backend's own model name can be set (`--backend-model`, e.g. Ollama's qwen2.5:0.5b), and only a backend on the same machine is accepted unless `--allow-remote-backend`.
- A token is kept if the request never reaches the node (CLI and browser).
- Try page: status read out to screen readers, a retry when Nym cannot be reached, and a note that the Nym client is a one-time download.
- Chinese names throughout the routing page; docs introduction, quick start and FAQ rewritten for private access.

## 0.8 · The private access layer for open AI

- New positioning: private access to open AI, led by private inference; seeding is the layer that keeps models available.
- Try it in the browser (/try/): proof-of-work trial tokens, blind signatures and ML-KEM-768 sealing in the browser, sent through mixFetch, with a panel showing who saw what.
- Anonymous trial tokens: the issuer gives a few tokens for a proof of work, paid from a sponsor deposit; no wallet or identity.
- Nodes publish their ML-KEM key at /v1/key, checked against the on-chain hash (no event-log scans).
- Network page shows credit deposited, redeemed, and live inference nodes.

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
