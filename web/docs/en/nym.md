# Running with Nym

Every Seedstake component can send its traffic through the [Nym mixnet](https://nym.com), so RPC providers, torrent hosts and trackers see a Nym exit gateway instead of you. This page sets it up and shows how to check it.

## 1. Start the Nym SOCKS5 client

Download `nym-socks5-client` from the [Nym releases](https://github.com/nymtech/nym/releases), then:

```bash
# --provider is an exit gateway's client address, copied from the Nym explorer
./nym-socks5-client init --id seedstake --use-reply-surbs true --provider <exit-gateway-address>
./nym-socks5-client run --id seedstake        # listens on localhost:1080
```

## 2. Miners and verifiers

Add `--nym socks5h://127.0.0.1:1080` to every command, or set `SEEDSTAKE_SOCKS`. Add `--ledger file.json` to record every outbound connection and its route.

```bash
# verifier: the first run creates an ML-KEM key and registers the public key on chain
python -m seedstake --nym socks5h://127.0.0.1:1080 --ledger verifier-ledger.json \
  --key-file verifier.key verifier run

# miner: sealed by default; the seeder announces to no DHT and no tracker
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file miner.key miner join 3 --endpoint 203.0.113.7:6881
python -m seedstake miner seed model.torrent --dir /data/models --sealed
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file miner.key miner seal --watch 300
```

With `--nym` on, routing **fails closed**: if the Nym client is down, requests fail instead of going direct. UDP trackers are skipped, because the SOCKS5 tunnel carries TCP only.

## 3. The web app

Click **Nym off** at the top right and turn the switch on. Chain reads then go through Nym's `mixFetch`, which is bundled with the page and loaded only when you turn it on. The panel shows:

- **Connections from this page:** reads through Nym, direct reads, and transactions sent through the relayer or the wallet. After a reload with Nym on, direct reads should be 0.
- **Exit IP check:** the same IP service asked directly and through Nym. Two different addresses mean the service sees a Nym exit.

If Nym can't be reached, the page stops reading and says so. It never falls back to a direct connection.

## 4. Transactions through a relayer

Deploy with `--relayer https://your-relayer` and run one:

```bash
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file relayer.key relay --port 8790
```

With Nym on, every write in the app (posting, joining, topping up, claiming, registering) becomes an offline EIP-712 signature that travels through Nym to the relayer, which submits it and pays the gas. The relayer forwards only user functions of the hub, can't change what was signed, and can only refuse or delay.

## 5. Evidence for a submission

```bash
python tools/nym_evidence.py --socks socks5h://127.0.0.1:1080 \
  --rpc https://bsc-testnet-dataseed.bnbchain.org --hub <hub-address> --out evidence
```

This writes `evidence/nym-evidence.md` (exit IP direct vs through Nym, RPC calls through Nym with latency, and a fail-closed test) and `nym-ledger.json`. Submit it together with the `--ledger` files from real miner and verifier runs.

## What goes through Nym

| Traffic | Through Nym | Notes |
|---|---|---|
| Miner and verifier RPC calls | Yes | Signed locally, sent through Nym |
| `.torrent` downloads | Yes | |
| HTTP tracker announces | Yes | UDP trackers are skipped |
| Web app reads | Yes, with the switch on | `mixFetch` |
| Web app transactions | Yes, with the switch on and a relayer configured | No transaction or gas from your address |
| Verifier probes | No, by default | The timing test needs real latency; `--probe-via-nym` routes probes too and skips timing |

See [Privacy](#/privacy) for what this does and does not protect.
