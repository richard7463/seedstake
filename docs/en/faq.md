# FAQ

**Is this a token?**
No. Bounties and payouts are in a stablecoin (USDT on BNB Chain). There is no Seedstake token.

**Why not just use Filecoin or Arweave?**
They store data in their own networks, and people have to use their tools to get it back. Seedstake pays people to keep ordinary BitTorrent swarms alive, which anyone can download from with any client.

**Can a miner cheat by fetching data from the main host only when checked?**
A probe asks for 64 random blocks with proofs, and a timing test flags reads more than 150 ms slower than the network explains. That makes on-demand fetching hard and easy to spot, but not impossible. Stakes make repeated cheating expensive.

**Can verifiers gang up on an honest miner?**
They can vote a miner down, but a miner who posts a storage proof only gets soft strikes. Three soft strikes evict the miner with the stake returned. Without a valid proof, the stake can be slashed.

**What if too few verifiers show up?**
With fewer than three reveals the epoch is void: nobody is paid and nobody is penalised. Members who don't reveal lose 10% of their stake.

**Which models can have bounties?**
Only models whose license allows redistribution. A curator checks this before a bounty opens.

**Who can see that I'm seeding?**
With a sealed slot and `--nym`: nobody on chain and nobody in the public swarm. The five verifiers drawn for each epoch can open your address. See the limits in [Privacy](#/privacy).

**Do I need gas to use the app?**
With Nym on and a relayer configured, no. You sign offline and the relayer pays. Without a relayer, your wallet sends transactions as usual.

**Is it audited?**
No. Use a testnet.

**What does "Seedstake" mean?**
It's a working name: a stake on seeds.
