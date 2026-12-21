# Seedstake: keep open AI models alive, and keep the people who keep them hidden

**BNB Chain Privacy Hackathon · Nym track (Network Privacy for Wallets, Apps and Agents)**

Seedstake pays USDT bounties to people who keep seeding open-weight AI models over BitTorrent, checks every
epoch that the data is really there, and pays only for copies that pass. Its privacy layer makes sure that
the list of who keeps which model, the most sensitive thing such a network produces, is never public:
miner addresses never touch the chain (they are sealed with post-quantum ML-KEM-768 to each epoch's random
verifier committee), and every request the miners, verifiers and the web app make goes through the Nym
mixnet, transactions included.

## The problem

Open model weights live on a few platforms. When a model is taken down, the only copies left are the ones
volunteers seed over BitTorrent, and nothing pays or proves those copies. A protocol that pays seeders fixes
the first part, but creates a new risk: an on-chain list of *who seeds which model, from which IP*. On the
day a model is taken down, that list is a target list. For this network, privacy is not a feature; it is
what makes it safe to take part.

## What we built

| Layer | What it does |
|---|---|
| Bounties (Solidity, BNB Chain) | A sponsor locks USDT for N copies × M epochs. Miners stake to take a slot. Each epoch a random committee of 5 staked verifiers commits and reveals pass/fail per slot; passing slots are paid, failing ones lose stake. |
| Verification | BitTorrent v2 block-level checks: 64 random 16 KiB blocks per probe, each with a merkle proof against the torrent's piece layers; a random-read timing test catches relays. Miners can post an on-chain storage proof (merkle paths checked with the SHA-256 precompile), which protects them from a dishonest committee. Per-file bounties let any mirror of a shard share one bounty. |
| **Sealed endpoints (post-quantum)** | The chain stores only `keccak256(abi.encode(endpoint, salt))`. Each epoch the miner encrypts its endpoint separately to each committee member: ML-KEM-768 (FIPS 203) encapsulation → HKDF-SHA256 → AES-256-GCM, bound to chain, contract, bounty, slot, epoch and recipient. Verifiers re-derive the commitment, so a miner cannot show different verifiers different addresses. Published reports carry only `sealed:<commitment>`. Sealed miners never announce to DHT or trackers. |
| **Nym routing** | CLI: `--nym socks5h://127.0.0.1:1080` sends every RPC call (transactions are signed locally and sent through Nym), .torrent download and HTTP tracker announce through a Nym SOCKS5 client. Web: a Nym switch routes every chain read through Nym's `mixFetch`. Both fail closed. |
| **Transactions through Nym (web)** | With Nym on, the wallet only *signs* (EIP-712, offline; signing makes no network request). The signed call goes through `mixFetch` to a relayer, which submits it via an ERC-2771 forwarder and pays the gas; approvals are EIP-2612 permits signed the same way. The user's address never sends a transaction and needs no gas. |
| **Private inference / API** | Deposit once into `CreditVault`, buy Chaum RSA blind-signed anonymous tokens, then send each prompt encrypted with ML-KEM-768 through Nym to a randomly chosen registered inference node. The node redeems the token on chain with the modexp precompile. An OpenAI-compatible local proxy lets existing applications switch with a URL change. |
| **Private download** | `seedstake get` routes `.torrent`, tracker announces and all peer connections through Nym, with DHT/uTP/UPnP disabled and fail-closed behavior. |

## Mixnet coverage

| Traffic | Through Nym | How it is shown |
|---|---|---|
| Miner and verifier chain reads | Yes | connection ledger (`--ledger`), `test_rpc_and_downloads_go_through_the_proxy` |
| Miner and verifier transactions | Yes: signed locally, sent through Nym | same |
| .torrent downloads | Yes | same |
| HTTP tracker announces | Yes; UDP trackers are skipped, never sent direct | `test_udp_trackers_are_skipped_not_leaked` |
| Web chain reads | Yes (Nym switch on) | in-page connection log; browser test: after a reload with Nym on, **0 direct reads** |
| Web transactions | Yes: offline signature → mixFetch → relayer | browser test: a user with **0 BNB** tops up a bounty, wallet sends **0** transactions |
| Proxy down | Requests fail; nothing falls back to direct | `test_fails_closed_when_the_proxy_is_down`, web shows "reading stopped" |
| Verifier → miner data probe | Direct by default; `--probe-via-nym` routes it too | see "Deliberate exception" |
| Private inference: token purchase and prompts | Yes: signed offline, sent through Nym to the issuer and node | `test_private_api.py`; issuer holds no serials |
| Private download: torrent, trackers, peers | Yes | `test_private_download.py`; proxy down means no fallback |
| Bypass attempts (TCP, UDP, DNS, browser XHR) | Blocked and logged, never silently direct | `test_tripwire_blocks_any_bypass`, `web/tests/guard.mjs` |

**Deliberate exception.** The anti-outsourcing timing test measures real network latency, and a mixnet adds
random delay on purpose. So by default the probe itself goes direct; with `--probe-via-nym` it goes through
Nym, data and proofs are still verified, and only the timing test is skipped. Because the endpoint is
sealed, the direct probe exposes the miner to the 5 drawn verifiers of that epoch and to nobody else.

## Evidence

1. **Run a Nym client**: `nym-socks5-client init --id seedstake --use-reply-surbs true --provider <exit gateway>` then `run --id seedstake` (listens on 1080). Full steps: `deploy/NYM.md`.
2. **Routing evidence**: `python tools/nym_evidence.py --socks socks5h://127.0.0.1:1080 --rpc <BSC testnet RPC> --hub <hub>` writes `evidence/nym-evidence.md`: the IP a web service sees directly vs through Nym, chain RPC calls through Nym with latency, the fail-closed test, and the connection ledger.
3. **Real runs**: every CLI command accepts `--ledger file.json`, recording each outbound connection and its route.
4. **In the app**: the Nym panel shows reads via Nym / direct, transactions via the relayer / wallet, and an exit-IP check.

## Try it in 5 minutes (local)

```bash
pip install -r py/requirements.txt          # Python 3.11+
anvil --port 8545 &                          # Foundry
python tools/demo_chain.py --rpc http://127.0.0.1:8545 --site /tmp/seedstake-demo
cd /tmp/seedstake-demo && python3 -m http.server 8080   # open http://127.0.0.1:8080 (English follows your browser; toggle at top right)
```

The demo chain holds six model bounties, sealed and public slots, five verifiers and four settled epochs.

## Tests

- Contracts (Foundry): **46 passing** across six suites: storage proofs, committee voting, slashing, per-file bounties, sealed endpoints, relayed calls, `CreditVault` blind-signature redemption (forgery, double spend, over-issue, relayed deposit) and `InferenceRegistry`, plus the accounting invariant fuzz test.
- Python: **64 tests**: v1/v2 probes, relay detection, full end-to-end runs with sealed endpoints, ML-KEM sealing, routing through a SOCKS5 proxy and fail-closed, relayer, private download (`seedstake get`), private inference (issue/buy/ask/redeem, OpenAI-compatible proxy, no-token bypass), bypass tripwire, browser guard and CSP, and headless-Chrome dApp tests. On Linux all 64 pass; on macOS 4 are environment-specific (three e2e tests bind `127.0.1.1`/`127.0.2.1` loopback aliases, and one timeout test expects a different failure reason).

## Honest limitations

- The mixnet itself is not reachable from our build environment, so the automated tests use a local SOCKS5 proxy and a mixFetch stand-in. Real-network evidence comes from `tools/nym_evidence.py` on a machine running a Nym client.
- ML-KEM is `kyber-py` (pure Python, passes the NIST vectors, not hardened against side channels): fine for testnet, to be replaced before mainnet.
- Committee members learn the endpoint for their epoch; that is the price of anyone being able to check.
- The relayer can refuse or delay but cannot alter or forge: the forwarder checks signature, nonce and deadline.
- Committee randomness uses block data; mainnet needs a VRF. Contracts are unaudited; testnet only.

## Read more

- **Whitepaper** (`web/whitepaper/`, also as PDF in English and Chinese): design, economics, and a security analysis with numbers, including collusion odds and how quickly sybil verifiers could collect sealed addresses.
- **Website** (`web/`, static): landing page, live network page, docs (13 pages, English and Chinese), roadmap, security page, changelog, brand kit, `llms.txt`.
- **Security**: `SECURITY.md` and a triaged Slither report in `docs/audits/slither.md`. CI runs formatting, tests, a gas snapshot and Slither on every change.

## Repository map

| Path | |
|---|---|
| `contracts/src/SeedstakeHub.sol` | bounties, committees, storage proofs, sealed endpoints, ERC-2771 |
| `contracts/src/SeedstakeForwarder.sol`, `MockUSD.sol` | EIP-712 forwarder; test USDT with permit |
| `py/seedstake/pq.py` | ML-KEM-768 endpoint sealing |
| `py/seedstake/net.py` | Nym SOCKS5 routing, fail-closed, connection ledger |
| `py/seedstake/relay.py` | relayer for signed web transactions |
| `py/seedstake/verifier.py`, `peerwire.py` | committee verifier, BitTorrent v2 probes |
| `web/` | dApp (Nym switch, relayed writes, English / Chinese) |
| `tools/nym_evidence.py` | routing evidence |
| `deploy/` | deployment script, docker-compose, `NYM.md` |
