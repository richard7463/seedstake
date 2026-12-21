# For miners

You keep model files seeded and get paid in USDT for every epoch your copy passes.

## What you need

- Disk space for the model and an always-on machine.
- A TCP port reachable from the internet, or a way to forward one.
- Upload speed of at least 2 MB/s, and storage fast enough that random reads add less than 150 ms.
- USDT for the stake, which is 2× one epoch's reward and refunded when you leave.

## Step by step

```bash
# 1. find work
python -m seedstake miner jobs

# 2. get the files and seed them (sealed: no DHT, no trackers, no port mapping)
python -m seedstake miner seed model.torrent --dir /data/models --sealed

# 3. join: checks you from outside first, then stakes. The endpoint is sealed by default
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file miner.key \
  miner join 3 --endpoint 203.0.113.7:6881

# 4. keep these running
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file miner.key miner seal --watch 300
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file miner.key miner prove 3 --dir /data/models

# 5. get paid, and leave when you want
python -m seedstake --key-file miner.key miner claim
python -m seedstake --key-file miner.key miner leave 3
```

- **`join`** runs the same check verifiers will run before it stakes anything. `--skip-check` skips it. For a per-file bounty, add `--torrent-uri` with the torrent you actually seed.
- **The state file.** A sealed join writes your endpoint and a random salt to `~/.seedstake/miner-state.json`, before the transaction is sent. Back it up: without it you can't prove which address your slot committed to.
- **`seal --watch 300`** encrypts your endpoint to each new committee as it is drawn. A committee member who never receives it has to fail you.
- **`prove`** submits the epoch's storage proof (v2 bounties). It's optional, but it protects your stake from a dishonest committee.

You can also join from the app. The browser makes the commitment and gives you the same state file to download.

## Rules that fail a slot

- Unreachable, choked, or missing data.
- A block whose proof doesn't match the torrent.
- Random reads more than 150 ms slower than the network explains, which looks like a relay.
- Two slots of one bounty on the same /24 network: the later one fails.
- A sealed slot with no endpoint posted for this epoch's committee, or one that doesn't match the commitment.

Two failures without a storage proof slash the stake. Three failures with a valid proof evict you and return the stake.

## Earnings

Per epoch you earn `budget ÷ (copies × epochs) × 0.9`. Example: a 10,000 USDT bounty for 5 copies × 12 epochs pays 150 USDT per epoch, and the stake is about 333 USDT. See [Economics](#/economics).
