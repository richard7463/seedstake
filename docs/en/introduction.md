# What is Seedstake

Seedstake is the private access layer for open AI, on BNB Chain and the Nym mixnet. It lets anyone **use** open models (ask them questions), **get** them (download the weights) and **keep** them available (pay people to seed them), without anyone on the path being able to tie what they do to who they are.

## Use, get, keep

| | What you do | What stays private | How |
|---|---|---|---|
| **Use** | Ask an open model, from the [browser](../try/), the API or an agent ([MCP](#/agents)) | Who asked | Nym mixnet, blind-signed anonymous tokens, prompts sealed with ML-KEM-768 to a random node registered on BSC |
| **Get** | Download a model's torrent | Who downloads which model | Tracker and peer traffic through Nym; DHT, uTP and UPnP off ([private download](#/private-download)) |
| **Keep** | Seed a model for stablecoin bounties | Who keeps which model, from which IP | Miners' addresses sealed to each epoch's verifiers; every request through Nym |

Every claim about routing is backed by a public [routing report](../routing/).

## Why paid seeding exists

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

- **Private inference with a public proof.** Anonymous tokens are blind-signed, so the issuer cannot recognise them when they are spent. The node is picked at random and its key is checked against the chain. The routing report shows a private question answered with zero direct connections.
- **Built for agents too.** An MCP server gives Claude and other agents a `private_ask` tool, and refuses to start without Nym.

- **Pays for proof, not promises.** Each probe asks for 64 random 16 KiB blocks and checks each against the torrent's own Merkle tree. A timing test catches miners who fetch data on demand.
- **Native BitTorrent v2.** Miners use ordinary torrents. A per-file bounty covers one file wherever it appears, so every mirror of a shard can serve one bounty.
- **Miners can prove storage on chain.** A storage proof checked by the contract protects an honest miner from a dishonest committee.
- **Sealed seeders.** A miner's address never goes on chain. It is encrypted each epoch with ML-KEM-768, a post-quantum algorithm, to that epoch's five verifiers only.
- **Every request through Nym.** Miners, verifiers and the web app can send all their traffic through the Nym mixnet, transactions included.

## Status

Seedstake is a working prototype built for the BNB Chain Privacy Hackathon (Nym track). Contracts, private inference (issuer, node, client, try page, MCP server), private download, verifier, miner tools, relayer and web app are complete, with 116 automated tests. The contracts are unaudited: use them on a testnet only.

Next: [Try it](../try/) · [Private inference](#/private-api) · [For agents](#/agents) · [Quick start](#/quickstart) · [Privacy](#/privacy)
