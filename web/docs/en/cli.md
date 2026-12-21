# Command line

```bash
pip install -r py/requirements.txt
python -m seedstake [global options] <group> <command> [options]
```

## Global options

| Option | |
|---|---|
| `--rpc`, `--hub` | Chain RPC and hub address (or `SEEDSTAKE_RPC`, `SEEDSTAKE_HUB`) |
| `--key-file` | Private key file (or `SEEDSTAKE_KEY`); keys are never taken from the command line |
| `--nym socks5h://127.0.0.1:1080` | Route every RPC call, download and tracker request through a Nym SOCKS5 client (or `SEEDSTAKE_SOCKS`) |
| `--ledger file.json` | Record every outbound connection and its route |
| `--cache` | Where downloaded `.torrent` files are kept |

## Commands

| Command | What it does |
|---|---|
| `sponsor create <torrent> --budget N [--replicas 5] [--epochs 12] [--epoch-length 2592000] [--meta-uri URL] [--file PATH]` | Post a bounty |
| `sponsor topup <id> <amount>` · `sponsor withdraw <id>` · `sponsor list` | Manage bounties |
| `miner jobs` | Bounties with open slots |
| `miner check <id> --endpoint host:port [--torrent-uri URL]` | Run the verifiers' check against yourself |
| `miner join <id> --endpoint host:port [--slot N] [--public-endpoint] [--state FILE] [--torrent-uri URL]` | Stake and take a slot (sealed by default) |
| `miner seal [--state FILE] [--watch SECONDS]` | Encrypt your endpoint to each new committee |
| `miner seed <torrent> --dir DIR [--sealed] [--listen 0.0.0.0:6881]` | Seed with the built-in client |
| `miner prove <id> --dir DIR` | Submit this epoch's storage proof |
| `miner status` · `miner claim` · `miner leave <id>` | Your slots, payouts, leaving |
| `verifier register` · `verifier run` | Join, then run the daemon ([options](#/verifiers)) |
| `verifier round` · `verifier vote` · `verifier settle` | Single steps of the daemon, for debugging |
| `verifier exit` · `verifier withdraw` | Leave and collect the stake |
| `index build <catalog> [--out FILE]` | Build the availability index |
| `relay [--host 0.0.0.0] [--port 8790]` | Run the relayer for signed web transactions |
| `admin deploy` · `admin grant` · `admin curate <id> [--torrent FILE] [--reject]` · `admin params` · `admin fees` | Operator commands |

## Other tools

| | |
|---|---|
| `deploy/deploy.py` | One-command deployment with testnet or mainnet profiles |
| `tools/demo_chain.py` | Fill a local chain with demo data |
| `tools/nym_evidence.py` | Generate Nym routing evidence |
