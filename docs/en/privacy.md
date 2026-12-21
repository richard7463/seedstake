# Privacy

The most sensitive thing a seeding network produces is a list of **who keeps which model, from which IP**. Seedstake removes both halves of that list from public view.

## Sealed endpoints, post-quantum

- A sealed slot stores only a commitment: `keccak256(abi.encode(endpoint, salt))`.
- Each epoch the miner encrypts the endpoint and salt separately to each of that epoch's five committee members, with ML-KEM-768 (NIST FIPS 203), HKDF-SHA256 and AES-256-GCM. The encryption is bound to the chain, contract, bounty, slot, epoch and recipient.
- A verifier decrypts its copy and recomputes the commitment, so a miner can't show different verifiers different addresses.
- Verifiers' public reports carry only `sealed:<commitment>`.
- A sealed miner announces to no DHT and no tracker, so the public swarm never sees it.

Why post-quantum: encrypted endpoints are public on chain forever. ML-KEM keeps them unreadable even to an attacker who records them today and gets a quantum computer later.

## Every request through Nym

| Traffic | Route |
|---|---|
| Miner and verifier chain reads and transactions | Through the Nym SOCKS5 client (`--nym`); transactions are signed locally |
| `.torrent` downloads, HTTP tracker announces | Through Nym; UDP trackers are skipped, never sent direct |
| Web app chain reads | Through Nym's mixFetch when the Nym switch is on |
| Web app transactions | Your wallet only signs offline; the signed call goes through Nym to a relayer, which pays the gas |
| Nym client down | Requests fail; nothing falls back to a direct connection |
| Verifier probing a miner's data | Direct by default (see below); `--probe-via-nym` routes it too |

The timing test that catches relays needs real network latency, and a mixnet adds random delay on purpose. So by default the probe itself goes direct, and it exposes the miner only to that epoch's five verifiers.

## Relayed transactions

With Nym on, every write in the app becomes an EIP-712 signature, made locally by your wallet without touching the network. The signed call travels through mixFetch to the relayer, which submits it through an ERC-2771 forwarder. Approvals are EIP-2612 permits signed the same way. Your address sends no transaction and needs no gas. The relayer can refuse or delay a request, but it cannot change or forge one.

## Showing that it works

- `--ledger file.json` on any command records every outbound connection and its route.
- In the app, the Nym panel counts reads through Nym and direct reads, plus transactions through the relayer and through the wallet. It can also compare the IP an outside service sees directly and through Nym.
- `tools/nym_evidence.py` produces a report: exit IP direct vs through Nym, RPC calls through Nym with latency, and a fail-closed test.

## Known limits

Read these before you rely on it.

- **Verifiers learn endpoints.** Each epoch's five verifiers can open the address. Anyone can become a verifier by staking, so an attacker who registers many verifiers will be drawn often and collect addresses over time. The planned fix: miners reachable only through a Nym address, with no IP exposed to anyone.
- **Wallets are public.** Stakes and payouts are visible on chain. Use a fresh wallet that isn't funded from an exchange account tied to your name.
- **Wallet extensions phone home.** Your wallet may query its own RPC in the background, with your IP and address, whatever this page does. Route the wallet through NymVPN, or use the command line.
- **The site host sees visitors.** Open the app from IPFS or a local copy if that matters.
- **The relayer sees which addresses act,** though not their IPs.
- **Serving the public reveals you.** A sealed miner who later seeds publicly is visible in that swarm.
- **ML-KEM here is `kyber-py`**: pure Python, passes the NIST vectors, not hardened against side channels. Wallet signatures are classical ECDSA.
- **The live mixnet still has to be tested.** Automated tests use a local SOCKS5 proxy and a mixFetch stand-in. Live evidence comes from `tools/nym_evidence.py`.

Setup: `deploy/NYM.md`.
