---
title: Privacy policy
h1: Privacy policy
description: "What the Seedstake website collects (nothing), what stays in your browser, what third parties can see when you use the app, and what is public on chain."
kicker: Legal
lead: "Draft for the testnet prototype. Last updated December 2026."
toc: "no"
---

## The short version

This website has no accounts, no analytics, no tracking and no cookies. It is a set of static files. What can be seen about you depends on the services your browser and wallet talk to, and Seedstake is designed so that you can route those through the Nym mixnet.

## What stays in your browser

The site stores a few settings in your browser's local storage. They never leave your device unless you copy them.

| Key | What it holds |
|---|---|
| `seedstake.lang` | Your language choice |
| `seedstake.nym` | Whether the Nym switch is on |
| `seedstake.minerState` | For sealed slots you joined in the browser: the address and salt behind each commitment. Treat it as secret, and clear it if others use the browser. |

## Who can see what

- **The host serving this website** can see your IP address in its server logs, like any website. Open the app from a local copy or IPFS if that matters.
- **Blockchain RPC providers** see your chain reads. With the Nym switch on, they see requests from a Nym exit, not from you.
- **The relayer**, if you use it, sees which wallet signed a request and when, not your IP address.
- **Your wallet** may contact its own servers in the background. This is outside Seedstake's control.
- **The blockchain** is public and permanent: wallet addresses, stakes, payouts, commitments and sealed ciphertexts. Seedstake never puts a miner's network address on chain in sealed mode.
- **Verifiers** drawn for a bounty's committee can open the sealed address of the miners they check during that epoch.

## Node software

The command-line tools contact the chain, trackers and other BitTorrent peers. With `--nym`, they send those requests through the Nym network and refuse to connect directly. With `--ledger`, they write a local record of every connection so you can check.

## Contact

Questions about this policy: use the project's repository. Security issues: see [Report a vulnerability](../security/#disclosure).
