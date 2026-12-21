# For sponsors

You want a model to stay downloadable. You lock USDT, and miners are paid only for copies that pass each epoch's checks.

## What to decide

| Setting | Meaning | Tip |
|---|---|---|
| Torrent | The model's `.torrent` file | Prefer a v2 or hybrid torrent: block-level checks and storage proofs |
| Scope | The whole torrent, or one file in it | One file lets every mirror of a shard count |
| Copies | Number of slots, 1–16 | 3–5 is a good start for a large model |
| Epochs and length | How long, in how many paid periods | Testnet epochs are 1 hour; mainnet defaults to 30 days |
| Budget | Total USDT | Split evenly across every copy and epoch |
| Torrent URL | Where verifiers download the `.torrent` | Must stay reachable |

## Where the money goes

Each cell of the grid (one copy for one epoch) is worth `budget ÷ (copies × epochs)`.

- A cell that passes pays the miner, minus a 10% protocol fee. Half of that fee goes to the verifiers who revealed on time.
- A cell that fails or has no miner pays nobody. Its share stays in the bounty and comes back to you at the end.
- Stakes slashed from cheating miners are added to the bounty.

## Post a bounty

**In the app:** open **Post**, drop the `.torrent` (it is read only in your browser), choose the scope, copies, epochs and budget, then approve and post. With Nym on, you only sign; the relayer sends it.

**From the command line:**

```bash
python -m seedstake --key-file sponsor.key sponsor create model.torrent \
  --meta-uri https://example.org/model.torrent --replicas 5 --epochs 12 --budget 10000
# one file only
python -m seedstake --key-file sponsor.key sponsor create model.torrent \
  --file model-00001-of-00004.safetensors --meta-uri https://example.org/model.torrent --budget 3000
```

## After posting

- **Pending:** a curator checks that the license allows redistribution. You can withdraw the bounty in full until then.
- **Active:** watch the replica grid fill in. `sponsor topup <id> <amount>` adds money for the remaining epochs, which raises the price for a model nobody wants to keep.
- **Ended:** `sponsor withdraw <id>` returns whatever was not paid out.
