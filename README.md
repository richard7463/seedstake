<p align="center">
  <img src="web/brand/seedstake-logo.svg" alt="Seedstake" height="48">
</p>

<p align="center"><b>Stablecoin bounties that keep open AI models seeded, verified every epoch, with seeders kept off the record.</b></p>

<p align="center">
  <a href="web/whitepaper/index.en.md">Whitepaper</a> ·
  <a href="web/docs/en/introduction.md">Docs</a> ·
  <a href="web/docs/en/quickstart.md">Quick start</a> ·
  <a href="SECURITY.md">Security</a> ·
  <a href="web/roadmap/index.en.md">Roadmap</a> ·
  <a href="README.zh.md">中文</a>
</p>

> **Status:** working prototype for the BNB Chain Privacy Hackathon (Nym track). The contracts are **not audited**. Use testnets and test wallets only.

## What it does

Open-weight models are distributed from a few hosts. BitTorrent can spread the load, but volunteers seed what's popular, and paying seeders creates a public list of who keeps which model from which IP. Seedstake fixes both halves:

- **Sponsors** lock USDT for *N* copies of a model over *M* epochs. Unspent funds come back.
- **Miners** stake to take a slot and seed the model in an ordinary BitTorrent v2 swarm.
- **Verifiers** are drawn five at a time, per bounty and epoch. They probe each copy with 64 random Merkle-proven 16 KiB blocks and a timing test against on-demand relaying, then vote with commit–reveal. Only passing copies are paid.
- **Storage proofs** let a miner have the contract check its data directly, so a dishonest committee can't take an honest miner's stake.
- **Sealed endpoints:** a miner's address never goes on chain. Only a commitment does, and each epoch the address is encrypted with **ML-KEM-768** to that epoch's committee alone.
- **Nym everywhere:** miners, verifiers and the web app can send every request through the **Nym mixnet**, failing closed. Web transactions are signed offline and relayed (ERC-2771 + EIP-2612), so the user's address sends no transaction and needs no gas.

The [whitepaper](web/whitepaper/index.en.md) has the full design, the economics and a security analysis with numbers, including the attacks the current design does not stop.

## Live (BNB Smart Chain testnet, chain 97)

- Website: <https://richard7463.github.io/seedstake/> · dApp: <https://richard7463.github.io/seedstake/app.html> · routing evidence: <https://richard7463.github.io/seedstake/routing/> (mirror: <http://43.133.140.70:8080>)
- `SeedstakeHub` `0x6eCFE83E0543c7EE201B0EB1482776F51C242109` · `CreditVault` `0xfa13202a0e5912ed2E97aA808795509426c8cb9f` · `InferenceRegistry` `0x3A7E48175AAB78e1Bc003c51b96461328aB46C75` (all sources verified on BscScan)
- [Routing report](ROUTING_REPORT.md) generated from a real Nym run: 80 flows through the mixnet, 0 direct, 0 blocked.
- [Demo video](media/demo.mp4) — landing page, dApp with a live bounty, routing page.

## Quick start

```bash
# tools: Foundry (forge, anvil), Python 3.11+, Node 22+ for browser tests
pip install -r py/requirements.txt
make build abi
make test                 # 46 contract tests + 64 Python tests
make demo                 # local chain with demo bounties at http://127.0.0.1:8080
```

Then open `http://127.0.0.1:8080/` for the site, `/app.html` for the app, `/network/` for live chain data and `/docs/` for the documentation.

## Repository

| Path | Contents |
|---|---|
| [`contracts/`](contracts) | `SeedstakeHub` (bounties, committees, commit–reveal, settlement, storage proofs, sealed endpoints), `SeedstakeForwarder`, Foundry tests |
| [`py/seedstake/`](py/seedstake) | Command line for sponsors, miners, verifiers and admins; BitTorrent v2 prober; ML-KEM sealing; Nym routing; relayer; availability index |
| [`web/`](web) | The static website: landing, app, docs, whitepaper, network page, roadmap, security, brand, `llms.txt` |
| [`site/`](site) | Sources for the generated pages; `make site` writes them into `web/` |
| [`deploy/`](deploy) | One-command deployment, Docker Compose for verifiers, Nym setup |
| [`tools/`](tools) | Site build, demo chain, ABI export, Nym evidence report, demo video |
| [`docs/`](docs) | [Architecture](docs/ARCHITECTURE.md) and the [Slither report](docs/audits/slither.md) |

## Website

`web/` is plain static files and can be hosted anywhere, including IPFS.

| Path | Page |
|---|---|
| `/` | Landing page with live network numbers |
| `/app.html` | The app: bounties, posting, mining, verifying, availability index |
| `/network/` | Bounties, copies, settlements and contract addresses, read from the chain by the browser |
| `/docs/` | 13 pages in English and Chinese, with search |
| `/whitepaper/` | Whitepaper in English and Chinese, as web pages and PDF |
| `/roadmap/` `/security/` `/changelog/` `/brand/` | Project pages |
| `/llms.txt` `/llms-full.txt` | The project for AI agents ([llmstxt.org](https://llmstxt.org)) |

```bash
make site                                      # rebuild pages, llms.txt, robots.txt
make site BASE_URL=https://example.org         # also sitemap.xml and absolute share links
make pdf                                       # also re-render the whitepaper PDFs (Chrome)
```

## Assurance

| | |
|---|---|
| Tests | 46 Foundry tests (including an accounting invariant fuzz test, ~95% line coverage) and 64 Python tests (end to end on a local chain, real BitTorrent probing, privacy layer, relayer, browser) |
| Static analysis | Slither, every finding triaged in [`docs/audits/slither.md`](docs/audits/slither.md) |
| CI | Formatting, build, tests, gas snapshot, Slither and a check that generated pages are committed ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) |
| Audit | Not yet. Required before mainnet. |

## Known limits

Stated plainly, with numbers, in the whitepaper (§11, §14):

- Each epoch's five verifiers can open the sealed address, so **sybil verifiers can collect addresses over time**. Planned fix: Nym-only miner endpoints.
- Committee randomness uses `blockhash` and `prevrandao`, which block producers can bias. Planned fix: a VRF.
- Admin and curator roles are trusted. Planned: multisig and timelock.
- The ML-KEM implementation is not side-channel hardened.
- Automated tests use stand-ins for the live Nym network; `tools/nym_evidence.py` produces live evidence.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) and the [code of conduct](CODE_OF_CONDUCT.md). Report vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE). “Seedstake” is a working name.
