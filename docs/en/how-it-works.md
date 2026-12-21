# How it works

## The life of a bounty

```
create ─▶ curate ─▶ active: epoch 1 ─▶ epoch 2 ─▶ … ─▶ epoch M ─▶ ended
 sponsor   license      miners join; each epoch is checked and settled    leftover funds
 locks     check                                                           return to sponsor
 USDT
```

1. **Create.** A sponsor locks USDT and names a torrent, the number of copies (1–16), the number of epochs and the epoch length.
2. **Curate.** A curator confirms that the model's license allows redistribution and that the torrent matches what was registered. A pending bounty can be withdrawn in full.
3. **Active.** Miners stake to take slots. A miner who joins during an epoch is counted from the next one.
4. **Ended.** When every epoch has settled, whatever was not paid out goes back to the sponsor.

## One epoch

```
│◀────────── probing ──────────▶│◀─ commit ─▶│◀─ reveal ─▶│ settle
  the committee probes miners      sealed votes   votes opened   anyone can call
```

- **Committee.** Five verifiers are drawn at random from all staked verifiers, for each bounty and epoch.
- **Probing.** Each committee member probes every slot several times during the epoch.
- **Commit, then reveal.** Members first publish a hash of their pass/fail vote, then open it. Nobody can copy another member's vote.
- **Verdict.** A slot passes if at least two thirds of the revealed votes pass it. With fewer than three reveals the epoch is void: nobody is paid or penalised.
- **Settle.** Anyone can call settle once the reveal window closes. Passing slots are paid, failing ones get a strike, and the next committee is drawn.

## What a probe checks

For BitTorrent v2 torrents (the default):

1. The verifier connects to the miner like any BitTorrent peer.
2. It asks for **64 random 16 KiB blocks** spread across the whole model, plus a Merkle proof for each, and checks them against the torrent's own piece layers.
3. It reads **8 random blocks one after another** and measures how much slower each is than the network alone explains. More than 150 ms extra looks like a relay fetching data on demand.
4. A miner too slow to serve at 2 MB/s fails.

Older v1 torrents are checked with whole pieces against their SHA-1 hashes. They work, but they can't use storage proofs.

## Storage proofs

A v2 miner can also post an on-chain storage proof each epoch. The contract picks two random blocks per slot, and the miner submits the data with Merkle paths to the bounty's content commitment. The contract verifies them with the SHA-256 precompile.

A miner with a valid proof who is still voted down gets a **soft strike**: three of them evict the miner, but the stake is returned. Without a proof it is a **hard strike**: two of them slash the stake into the bounty. A dishonest committee can't take an honest miner's stake.

## Per-file bounties

A bounty can protect one file, such as one shard of a model, instead of a whole torrent. The contract stores that file's v2 root and checks the commitment itself. Each miner names the torrent they seed, which can be the original repository, a mirror or a repackage. One bounty covers every copy of the file.

## The availability index

The index probes the public swarm of each model with light v2 checks and counts **independent full copies**, one per /24 network. It answers a public question: if the main host disappeared today, how many copies would be left?

Continue with [Privacy](#/privacy) or [Economics](#/economics).
