# Contributing

Thanks for helping. This file explains how the repository is laid out, how to run everything, and what a change needs before it is merged.

## Layout

| Path | What it is |
|---|---|
| `contracts/` | Solidity contracts and Foundry tests |
| `py/seedstake/` | Node software: miner, verifier, relayer, index, deploy |
| `py/tests/` | Python tests, including end-to-end and browser tests |
| `web/` | The static website and app, served as is |
| `site/` | Sources for the generated pages in `web/` (landing, whitepaper, roadmap, …) |
| `tools/` | Site build, demo chain, ABI export, Nym evidence, video |
| `deploy/` | Deployment script, Docker Compose, Nym setup |
| `docs/audits/` | Static-analysis and audit reports |

## Setup

```bash
curl -L https://foundry.paradigm.xyz | bash && foundryup   # forge, anvil
pip install -r py/requirements.txt
cd contracts && npm ci && cd ..
cd web/tests && npm ci && cd ../..                        # browser tests (needs Chrome)
```

## Checks

```bash
make test           # contracts and Python
make fmt-check      # Solidity formatting
make site           # rebuild generated pages and llms.txt
make slither        # static analysis (pip install slither-analyzer)
```

CI runs the same checks on every pull request.

## Rules for changes

- **Keys never on the command line.** Private keys come from `--key-file` or `SEEDSTAKE_KEY` only.
- **Fail closed.** Anything that routes through Nym must refuse to fall back to a direct connection.
- **No addresses in public output.** Reports, logs and events must not contain a sealed miner's endpoint.
- **Tests with the change.** Contract changes need Foundry tests; protocol changes need an end-to-end test.
- **Docs with the change.** If behaviour, parameters or commands change, update `web/docs/en` and `web/docs/zh`, and the whitepaper if the protocol changes. Then run `make site`.
- **Both languages.** User-facing text exists in English and Chinese.
- **Generated files.** Do not edit `web/index.html`, `web/network/`, `web/brand/` or the content pages by hand; edit `site/` and run `make site`.

## Commits and pull requests

Use short, imperative commit subjects ("Add per-file storage proofs"). Describe what changed and how you tested it in the pull request. Security problems go through [SECURITY.md](SECURITY.md), not pull requests.
