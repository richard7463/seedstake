# What is Seedstake

Seedstake pays stablecoin bounties to people who keep seeding open-weight AI models over BitTorrent. Every epoch a randomly drawn committee checks that each copy is really there, and only copies that pass get paid. Its privacy layer keeps the list of who seeds which model off the public record.

## Why it exists

- **Open weights live in a few places.** When a model is taken down from a platform, the copies people seed over BitTorrent are what remain.
- **Volunteers seed what is popular.** Large or unfashionable models lose their seeders first, and nothing pays to keep them.
- **Paying seeders creates a new risk.** A public record of who seeds which model, from which IP, becomes a target list on the day a model is taken down.

Seedstake fixes the first two with bounties that pay only for verified copies, and the third with sealed seeders and the Nym mixnet.

## Who does what

| Role | What they do | What they get |
|---|---|---|
| Sponsor | Locks USDT for N copies of a model over M epochs | Copies that are checked every epoch; unspent money comes back |
| Miner | Stakes, keeps the files seeded, answers checks | USDT for every epoch a copy passes |
| Verifier | Stakes, probes miners when drawn, votes | Half of the protocol fee, shared among those who reveal on time |
| Everyone | Reads the availability index | A public count of independent copies per model |

## What makes it different

- **Pays for proof, not promises.** Each probe asks for 64 random 16 KiB blocks and checks each against the torrent's own Merkle tree. A timing test catches miners who fetch data on demand.
- **Native BitTorrent v2.** Miners use ordinary torrents. A per-file bounty covers one file wherever it appears, so every mirror of a shard can serve one bounty.
- **Miners can prove storage on chain.** A storage proof checked by the contract protects an honest miner from a dishonest committee.
- **Sealed seeders.** A miner's address never goes on chain. It is encrypted each epoch with ML-KEM-768, a post-quantum algorithm, to that epoch's five verifiers only.
- **Every request through Nym.** Miners, verifiers and the web app can send all their traffic through the Nym mixnet, transactions included.

## Status

Seedstake is a working prototype built for the BNB Chain Privacy Hackathon (Nym track). Contracts, verifier, miner tools, relayer and web app are complete, with 110 automated tests. The contracts are unaudited: use them on a testnet only.

Next: [Quick start](#/quickstart) · [How it works](#/how-it-works) · [Privacy](#/privacy)
