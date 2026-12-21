# For verifiers

Verifiers check miners when they are drawn onto a committee, and are paid from the protocol fee.

## Join

```bash
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file verifier.key verifier register
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file verifier.key verifier run
```

- `register` stakes the verifier deposit: 1,000 USDT by default, 100 on the testnet profile. It also publishes your ML-KEM-768 public key, so miners can seal their endpoints to you. The key pair lives in `~/.seedstake/verifier-kem.json` (`--kem-file`), readable only by you.
- `run` is the daemon. It finds every bounty you are drawn for, probes each slot several times per epoch, commits and reveals your votes, and calls settle when an epoch is due. It also serves your probe reports on port 8787.

## Earnings and penalties

| | |
|---|---|
| Reward | Half of the 10% protocol fee on every paid slot, shared equally among the committee members who revealed |
| Missed reveal | Lose 10% of your stake for that epoch |
| Exit | `verifier exit` stops new draws; after the unbonding period (35 days, or about a day on testnet) `verifier withdraw` returns the stake |

Rewards are credited to your claimable balance. Claim them with `miner claim` or the Claim button in the app.

## Useful options

| Option | Default | Meaning |
|---|---|---|
| `--interval`, `--jitter` | 6 h ± 2 h | Time between probe rounds; lower it for short testnet epochs |
| `--min-rounds` | 4 | Probes per slot per epoch before voting |
| `--pass-ratio` | 0.9 | Share of a slot's probes that must pass |
| `--max-excess-ms` | 150 | Relay threshold for the timing test (`0` records it without failing anyone) |
| `--probe-via-nym` | off | Probe through Nym too: data still verified, timing test skipped |
| `--ledger file.json` | off | Record every outbound connection and its route |

## Running it well

Missing a reveal costs stake, so run the daemon on a stable machine with a stable RPC. Several verifiers on one machine is legal but pointless: committees are drawn per verifier, not per machine.
