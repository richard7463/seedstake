# FAQ

**Can the answering node read my question?**
Yes, it has to in order to answer it. What it cannot learn is who sent it: the request arrives from a Nym exit, the token is blind-signed and cannot be linked to its purchase, and each question goes to a freshly chosen node. Nodes running in confidential-computing hardware, which could not read it either, are on the roadmap. Don't put your name in the prompt.

**Do I need a wallet to try it?**
No. Trial tokens cost a proof of work of a few seconds in your browser. Buying more tokens takes a deposit into the credit vault on BSC.

**Can my agent use it?**
Yes: `seedstake api mcp` is an MCP server with a `private_ask` tool, and `seedstake api proxy` is an OpenAI-compatible endpoint for LangChain, the OpenAI SDK or n8n. Both refuse to run without Nym. See [For AI agents](#/agents).

**How do I know traffic really goes through Nym?**
Read the [routing report](../routing/): every flow and its route, exit IPs with and without the mixnet, bypass attempts that were stopped, latency, and a private question answered with zero direct connections. Run `tools/nym_evidence.py` to produce your own.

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
