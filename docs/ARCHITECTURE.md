# Architecture

```mermaid
flowchart LR
  subgraph User["User's machine"]
    W[Wallet] -->|EIP-712, offline| APP[Web app]
    MIN[Miner CLI + libtorrent]
    VER[Verifier daemon]
    NYM[(Nym SOCKS5 client / mixFetch)]
  end
  APP -->|reads, signed requests| NYM
  MIN -->|RPC, .torrent, HTTP trackers| NYM
  VER -->|RPC, .torrent| NYM
  NYM --> RPC[(BNB Chain RPC)]
  NYM --> REL[Relayer]
  REL -->|ERC-2771| FWD[SeedstakeForwarder]
  FWD --> HUB[SeedstakeHub]
  RPC --> HUB
  VER -. "probe: BitTorrent v2 peer wire (direct by default)" .-> MIN
  HUB --- TOK[(USDT)]
```

## Components

| Component | Code | Role |
|---|---|---|
| `SeedstakeHub` | `contracts/src/SeedstakeHub.sol` | Bounties, slots, verifier set, committee draws, commit–reveal, settlement, storage proofs, sealed endpoints, accounting |
| `SeedstakeForwarder` | `contracts/src/SeedstakeForwarder.sol` | OpenZeppelin ERC-2771 forwarder used by the relayer |
| Miner | `py/seedstake/__main__.py` (miner commands), `seeder.py`, `torrent.py`, `pq.py` | Joins slots, seeds with libtorrent, seals the endpoint to each committee, submits storage proofs |
| Verifier | `py/seedstake/verifier.py`, `peerwire.py`, `tracker.py`, `pq.py` | Registers an ML-KEM key, opens sealed endpoints, probes, commits, reveals, settles |
| Relayer | `py/seedstake/relay.py` | Checks and submits signed user calls through the forwarder |
| Network layer | `py/seedstake/net.py` | Fail-closed SOCKS5 routing and the connection ledger |
| Web app | `web/app.html`, `web/app.js`, `web/torrent.js`, `web/i18n.js` | Static app; torrent parsing and content commitments in the browser; Nym switch; relayed writes |
| Website | `site/` → `web/` via `tools/build_site.py` | Landing, docs, whitepaper, network page, llms.txt |

## One epoch, end to end

1. At the previous settlement the hub draws five verifiers for the bounty and emits `CommitteeDrawn`.
2. Each sealed miner sees the new committee, encrypts `endpoint ‖ salt` to each member's ML-KEM key, and calls `sealEndpoint`.
3. Each verifier decrypts its blob, checks it against the slot's `endpointCommit`, and probes the miner over the BitTorrent v2 wire protocol.
4. Miners with v2 torrents call `proveStorage` with the blocks named by `storageChallenge`.
5. Verifiers `commit`, then `reveal` their pass masks and report hashes.
6. Anyone calls `settle`: payments, strikes, evictions, verifier fees, and the next committee.

## Invariants

- The hub's token balance always equals `totalBountyBalance + totalStaked + totalClaimable + totalVerifierStake + treasuryAccrued` (fuzz-tested in `contracts/test/Invariant.t.sol`).
- A sealed slot's endpoint never appears in calldata, events or verifier reports in clear text.
- With `--nym`, no component opens a direct connection except verifier probes (unless `--probe-via-nym`).
