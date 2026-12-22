---
title: "Seedstake: the private access layer for open AI"
description: "The Seedstake whitepaper: bounty design, random-committee verification over BitTorrent v2, on-chain storage proofs, post-quantum sealed endpoints, Nym routing, economics and a security analysis with its known limits."
kicker: Whitepaper
version: "Version 0.9 · December 2026 · Draft"
pdf: seedstake-whitepaper-en.pdf
---

## Abstract

Open models are becoming infrastructure that people use to write code, ask about their health and plan trades. Access to them has become a surveillance surface: an API provider knows who asked what, a download log shows who uses which model, and even with nothing on chain, network metadata identifies people. Seedstake is a private access layer for open AI. It lets anyone call open models through an API, download them, and keep them available, so that no party can connect what someone uses to who they are, and every claim comes with routing evidence.

On the supply side, open-weight AI models are distributed from a handful of hosts. BitTorrent can spread that load, but volunteers seed what is popular, and the largest or least fashionable models lose their seeders first. Paying seeders fixes the incentive and creates a new problem: a public record of who keeps which model, from which IP address. On the day a model is taken down, that record is a target list.

Seedstake is a protocol that pays stablecoin bounties for copies of a model that are verifiably being served in ordinary BitTorrent v2 swarms, and keeps the people serving them private. A sponsor locks funds for a number of copies over a number of epochs. Miners stake to take slots. Each epoch a randomly drawn committee of verifiers probes every copy with random Merkle-proven block requests and a timing test against on-demand relaying, and votes with commit–reveal. Only passing copies are paid; whatever is not paid returns to the sponsor. Miners can add an on-chain storage proof that makes it impossible for a dishonest committee to take their stake.

On the privacy side, a miner's network address never appears on chain. The chain holds only a commitment; each epoch the address is encrypted with ML-KEM-768 to the five verifiers of that epoch alone. Every request the software makes, including chain reads and the web app's transactions, can travel through the Nym mixnet, with transactions signed offline and submitted by a relayer, so a user's address never sends a transaction or holds gas. The same privacy extends to the people who use the models: a private download mode fetches a model with every tracker and peer connection through Nym, and private inference lets anyone call an open model through an API, paying with blind-signed anonymous tokens and sending prompts sealed with ML-KEM to a random node, so that no party can tie a prompt to the person who asked it. We describe the design, analyse its incentives and attacks, state its limits plainly, and report on a working implementation with 110 automated tests.

## 1. Introduction

Open models are now released at hundreds of gigabytes, and their distribution is concentrated. If a host removes a model, whether through a policy change, a legal order or a business decision, what remains is whatever copies other people happen to hold. Mirrors help, but they are themselves few and visible.

BitTorrent is the natural transport for files of this size. Its weakness is economic: seeding costs disk, bandwidth and attention, and nobody pays for it. Popular models are well seeded for a few weeks; everything else decays.

A bounty system that pays seeders has to answer three questions.

1. **Is the copy real?** A seeder must be holding and serving the whole model, not fetching blocks on demand from someone else when checked.
2. **Who decides?** Checking cannot depend on one trusted party, and a dishonest checker must not be able to rob an honest seeder.
3. **Who can see the seeders?** Paying people on a public chain to serve files from IP addresses produces a list linking wallets, models and addresses. For the models most at risk, that list is the most dangerous artefact the system could create.

Existing storage networks answer the first two questions for their own storage formats. Seedstake answers all three for files served in plain BitTorrent v2 swarms, which is where open models are actually downloaded.

**Contributions.**

- A bounty design where funds are allocated per copy and per epoch, paid only on verification, and refunded otherwise (§3–§4).
- Verification over BitTorrent v2 by random committees, using Merkle-proven random blocks, a timing test against on-demand relaying, and commit–reveal voting (§5, §7).
- An on-chain storage proof that bounds what a dishonest committee can do to an honest miner (§6).
- Sealed endpoints: miner addresses committed on chain and disclosed each epoch only to that epoch's committee, under post-quantum encryption (§9.2).
- End-to-end network privacy through Nym, including gasless relayed transactions from the browser (§9.3–§9.4).
- Private download and private inference for the people who use the models, with anonymous payment tokens redeemed on chain (§9.6–§9.7).
- A quantitative security analysis, including the attacks the current design does not stop (§11, §14).

## 2. Background

**BitTorrent v2.** BEP 52 hashes each file separately into a SHA-256 Merkle tree over 16 KiB blocks. The torrent carries each file's root and the tree layer at piece granularity ("piece layers"). Any 16 KiB block can therefore be checked against the file root with a short Merkle path, and peers can exchange those proofs over the wire with `hash request` messages. Seedstake relies on exactly this: a verifier can ask for a random block and its proof from any v2 peer, and the contract can check the same proof on chain.

**Mixnets and Nym.** A mixnet hides who talks to whom by passing packets through several mixing nodes that re-encrypt, delay and reorder them, with cover traffic to hide volume. Nym is a deployed mixnet of this kind, built on Sphinx packets and the Loopix design. A local SOCKS5 client lets ordinary programs use it; `mixFetch` brings the same into a browser.

**ML-KEM.** ML-KEM (NIST FIPS 203, formerly Kyber) is a post-quantum key-encapsulation mechanism. We use ML-KEM-768 with HKDF-SHA256 and AES-256-GCM.

**Meta-transactions.** ERC-2771 lets a trusted forwarder submit a call on behalf of a signer, with the contract recovering the original sender. EIP-712 defines the typed-data signatures; EIP-2612 lets token approvals be signed the same way.

## 3. System overview

<figure class="fig">
<svg viewBox="0 0 640 230" role="img" aria-label="A bounty grid: five rows of slots by twelve columns of epochs">
<g font-size="12" fill="#5A6B7C">
<text x="0" y="18">slot</text><text x="110" y="222">epoch →</text>
</g>
<g id="g1"></g>
<g transform="translate(60,28)">
<g fill="#2E8BD8">
<rect x="0" y="0" width="30" height="30" rx="3"/><rect x="36" y="0" width="30" height="30" rx="3"/><rect x="72" y="0" width="30" height="30" rx="3"/><rect x="108" y="0" width="30" height="30" rx="3"/>
<rect x="0" y="36" width="30" height="30" rx="3"/><rect x="36" y="36" width="30" height="30" rx="3"/><rect x="72" y="36" width="30" height="30" rx="3"/><rect x="108" y="36" width="30" height="30" rx="3"/>
<rect x="0" y="72" width="30" height="30" rx="3"/><rect x="72" y="72" width="30" height="30" rx="3"/><rect x="108" y="72" width="30" height="30" rx="3"/>
<rect x="0" y="108" width="30" height="30" rx="3"/><rect x="36" y="108" width="30" height="30" rx="3"/><rect x="72" y="108" width="30" height="30" rx="3"/><rect x="108" y="108" width="30" height="30" rx="3"/>
<rect x="72" y="144" width="30" height="30" rx="3"/><rect x="108" y="144" width="30" height="30" rx="3"/>
</g>
<rect x="36" y="72" width="30" height="30" rx="3" fill="#E2336B"/>
<rect x="0" y="144" width="30" height="30" rx="3" fill="#E4EAEE"/><rect x="36" y="144" width="30" height="30" rx="3" fill="#E4EAEE"/>
<g fill="#8DC1EC"><rect x="144" y="0" width="30" height="30" rx="3"/><rect x="144" y="36" width="30" height="30" rx="3"/><rect x="144" y="72" width="30" height="30" rx="3"/><rect x="144" y="108" width="30" height="30" rx="3"/><rect x="144" y="144" width="30" height="30" rx="3"/></g>
<g fill="#D5E8F7">
<rect x="180" y="0" width="30" height="30" rx="3"/><rect x="216" y="0" width="30" height="30" rx="3"/><rect x="252" y="0" width="30" height="30" rx="3"/><rect x="288" y="0" width="30" height="30" rx="3"/><rect x="324" y="0" width="30" height="30" rx="3"/><rect x="360" y="0" width="30" height="30" rx="3"/><rect x="396" y="0" width="30" height="30" rx="3"/>
<rect x="180" y="36" width="30" height="30" rx="3"/><rect x="216" y="36" width="30" height="30" rx="3"/><rect x="252" y="36" width="30" height="30" rx="3"/><rect x="288" y="36" width="30" height="30" rx="3"/><rect x="324" y="36" width="30" height="30" rx="3"/><rect x="360" y="36" width="30" height="30" rx="3"/><rect x="396" y="36" width="30" height="30" rx="3"/>
<rect x="180" y="72" width="30" height="30" rx="3"/><rect x="216" y="72" width="30" height="30" rx="3"/><rect x="252" y="72" width="30" height="30" rx="3"/><rect x="288" y="72" width="30" height="30" rx="3"/><rect x="324" y="72" width="30" height="30" rx="3"/><rect x="360" y="72" width="30" height="30" rx="3"/><rect x="396" y="72" width="30" height="30" rx="3"/>
<rect x="180" y="108" width="30" height="30" rx="3"/><rect x="216" y="108" width="30" height="30" rx="3"/><rect x="252" y="108" width="30" height="30" rx="3"/><rect x="288" y="108" width="30" height="30" rx="3"/><rect x="324" y="108" width="30" height="30" rx="3"/><rect x="360" y="108" width="30" height="30" rx="3"/><rect x="396" y="108" width="30" height="30" rx="3"/>
<rect x="180" y="144" width="30" height="30" rx="3"/><rect x="216" y="144" width="30" height="30" rx="3"/><rect x="252" y="144" width="30" height="30" rx="3"/><rect x="288" y="144" width="30" height="30" rx="3"/><rect x="324" y="144" width="30" height="30" rx="3"/><rect x="360" y="144" width="30" height="30" rx="3"/><rect x="396" y="144" width="30" height="30" rx="3"/>
</g>
</g>
<g font-size="12" fill="#0C2036" transform="translate(500,40)">
<rect width="12" height="12" rx="2" fill="#2E8BD8"/><text x="20" y="11">verified, paid</text>
<rect y="24" width="12" height="12" rx="2" fill="#E2336B"/><text x="20" y="35">failed, not paid</text>
<rect y="48" width="12" height="12" rx="2" fill="#E4EAEE"/><text x="20" y="59">no miner yet</text>
<rect y="72" width="12" height="12" rx="2" fill="#8DC1EC"/><text x="20" y="83">current epoch</text>
<rect y="96" width="12" height="12" rx="2" fill="#D5E8F7"/><text x="20" y="107">scheduled</text>
</g>
</svg>
<figcaption>Figure 1. A bounty is a grid of cells: one row per copy ("slot"), one column per epoch. Each cell is paid once, and only if that copy passed that epoch.</figcaption>
</figure>

**Actors.**

| Actor | Role |
|---|---|
| Sponsor | Locks stablecoin for a model: a number of copies *R*, epochs *M* and an epoch length. Anyone can top up later. |
| Curator | Confirms that the model's license allows redistribution and that the torrent matches the registration. |
| Miner | Stakes to take a slot, seeds the model, and is paid per passing epoch. |
| Verifier | Stakes once to join the verifier set; when drawn onto a committee, probes miners and votes. |
| Relayer | Optional. Submits users' signed calls so their addresses need no gas and send no transaction. |
| Anyone | Can call `settle` once an epoch's reveal window has closed. |

**The grid.** A bounty with budget *B* defines *R × M* cells, each worth *r = B / (R·M)*. A cell is paid at most once, only if its slot passes that epoch. Unpaid cells, whether because a slot was empty, failed or voided, return to the sponsor when the bounty ends.

## 4. Bounty lifecycle

A bounty moves through four states.

1. **Pending.** Created with funds locked; the sponsor may cancel and withdraw in full.
2. **Active.** After the curator approves, epochs start on a fixed schedule. Miners join free slots by staking *2r*. A miner who joins during epoch *e* is counted from epoch *e+1*, so nobody is paid for a partial epoch they could not have been checked on.
3. **Ended.** When all *M* epochs have settled, the remaining balance is withdrawable by the sponsor.
4. **Cancelled.** Only possible while pending.

**Top-ups.** Additional funds are spread over the remaining epochs, raising *r* for the cells that have not been settled. This gives the system a price signal: a model whose slots stay empty can be made more attractive by anyone, without a new bounty.

**Leaving.** A miner may request to leave; the slot is vacated at the next settlement and the stake returned if it is not owed to the bounty.

## 5. Verification

<figure class="fig">
<svg viewBox="0 0 640 120" role="img" aria-label="One epoch: probing, then commit window, then reveal window, then settlement">
<g font-size="12">
<rect x="0" y="40" width="360" height="22" rx="4" fill="#CFE6F8"/><text x="10" y="56" fill="#0C2036">probing: the committee checks every slot, several times</text>
<rect x="364" y="40" width="120" height="22" rx="4" fill="#F6D88B"/><text x="374" y="56" fill="#0C2036">commit (hash)</text>
<rect x="488" y="40" width="120" height="22" rx="4" fill="#F4B7C9"/><text x="498" y="56" fill="#0C2036">reveal (vote)</text>
<line x1="612" y1="30" x2="612" y2="72" stroke="#0C2036" stroke-width="2"/><text x="590" y="90" fill="#0C2036">settle</text>
<text x="0" y="22" fill="#5A6B7C">committee of 5 drawn at the previous settlement</text>
<text x="0" y="110" fill="#5A6B7C">epoch length: 1 hour to 31 days · commit and reveal: 12 hours each</text>
</g>
</svg>
<figcaption>Figure 2. One epoch. Probing runs through the epoch; votes are committed, then revealed, then anyone settles.</figcaption>
</figure>

### 5.1 Committee selection

At each settlement the contract draws the next epoch's committee of *k = 5* verifiers, without replacement, from the set of registered verifiers, using the seed

`seed = keccak256(blockhash(n − 1), prevrandao, bountyId, epoch)`.

Each verifier has posted the same fixed stake, so the draw is uniform over verifiers rather than stake-weighted. A fresh committee per bounty per epoch means no verifier can plan to check a given miner, and no miner can plan for a given verifier.

### 5.2 The probe

A probe is an ordinary BitTorrent v2 peer connection. For each slot the verifier:

1. Opens a connection and records the TCP connect time as a round-trip estimate.
2. Requests **64 blocks of 16 KiB** at uniformly random positions across the whole file set, each with a Merkle proof, and checks every block against the torrent's own piece layers. A miner holding a fraction *h* of the data passes all 64 with probability *h⁶⁴*: holding 95% passes about 3.7% of single probes, holding 90% passes 0.1%. Probes repeat during the epoch.
3. Reads **8 further random blocks sequentially** and computes, for each, the time beyond the round trip and the transfer time at the throughput floor. If the median excess exceeds **150 ms**, the copy looks like it is being fetched on demand from elsewhere (§7).
4. Fails a miner that cannot sustain **2 MB/s**.

Version-1 torrents are supported with whole pieces checked against their SHA-1 hashes, but they cannot use storage proofs.

### 5.3 Commit–reveal voting

During the commit window each committee member publishes `commit = keccak256(bountyId, epoch, passMask, reportHash, salt, verifier)`, where *passMask* has one bit per slot and *reportHash* commits to the full probe report. In the reveal window the member opens it. Because commitments are bound to the verifier's address, no member can copy another's vote. A member who commits but does not reveal loses **10%** of their stake.

### 5.4 Verdict and settlement

Let *v* be the number of reveals. If *v < 3* the epoch is **void**: nobody is paid or penalised, and the cells' value stays in the bounty. Otherwise a slot passes if its passing votes reach two thirds of the reveals (`passes × 10,000 ≥ v × 6,667`): 3 of 3, 3 of 4 or 4 of 5. Settlement pays each passing slot *r* minus the protocol fee, records a strike against each failing slot, applies evictions and slashing (§6), and draws the next committee.

## 6. Storage proofs and the honest-miner guarantee

A committee vote alone would let a colluding committee fail an honest miner. Seedstake gives v2 miners a way out that does not depend on any verifier.

Each epoch the contract derives **two random block indices per slot** from the epoch's committee seed: `index_j = keccak256(seed, slot, j) mod totalBlocks`. The miner submits those blocks with their Merkle paths up to the bounty's content commitment, and the contract recomputes the root with the SHA-256 precompile. The cost is two 16 KiB blocks of calldata and a few dozen hashes per slot per epoch.

Failures are then counted in two kinds:

- **Hard strike:** failed by the committee *and* no valid storage proof. Two hard strikes slash the stake into the bounty.
- **Soft strike:** failed by the committee *with* a valid storage proof. Three soft strikes evict the miner, and the stake is **returned**.

**Proposition.** A miner who submits a valid storage proof every epoch never loses stake, whatever any committee votes.

*Argument.* Slashing occurs only on hard strikes; a hard strike requires the absence of a valid proof for that epoch, and the contract checks proofs itself. ∎

What a dishonest committee can still do is withhold payment and, after three epochs, evict. §11 quantifies how often that can happen.

## 7. Resistance to outsourcing

The cheapest way to cheat a probe is to hold nothing and, when a request arrives, fetch the block from the public swarm or an HTTP mirror. Random Merkle-proven blocks do not stop this by themselves; timing does most of the work.

An honest miner answers from local disk: time to first byte is one round trip plus a disk read. An outsourcing miner must add a second network fetch, typically a full round trip to another host plus connection or request overhead. By subtracting the measured round trip and transfer time, the verifier isolates that added delay and compares it with a 150 ms threshold.

This is a cost argument, not a proof. A cheater with a very fast, nearby source could stay under the threshold, but would then be paying for storage and bandwidth close by, which is most of the cost of holding the data. We also note that probing through a mixnet would destroy this signal, which is why probes go direct by default (§9.3).

## 8. Per-file bounties

A model is often published in several torrents: the original repository, mirrors, quantised repacks. A bounty can name a single file, such as one shard, instead of a whole torrent. The contract stores that file's v2 root, and each miner names the torrent they actually seed. Because a v2 file root is independent of the torrent it appears in, one bounty covers every torrent containing the file, and probes and storage proofs work unchanged.

## 9. Privacy

### 9.1 Threat model

We consider the following observers, all of whom we assume may cooperate:

- anyone reading the chain, now or in the future, including with a quantum computer;
- RPC providers, tracker operators, DHT crawlers and the host serving the website;
- a network adversary watching the user's connection;
- verifiers, who are honest-but-curious by default and may be sybils;
- the relayer.

The asset to protect is the link between a **network address** and **what that address does with a model**: seeds it, downloads it or asks it something; and, secondarily, the link between an address and a **wallet**.

A key observation: keeping addresses off the chain is not enough. Network metadata gives people away on its own. An address that polls bounty #3 every few minutes tells its RPC provider that it serves model #3; fetching a `.torrent` tells the host which model is wanted; a tracker announce binds an address to an infohash. Seedstake therefore treats the **control plane** (chain reads and writes, metadata fetches, announces, token purchases, prompts) as the thing to route through the mixnet, and keeps the **data plane** (hundreds of gigabytes of model data between a miner and its committee) as a declared, explained exception.

### 9.2 Sealed endpoints

In a sealed slot the contract stores only

`endpointCommit = keccak256(abi.encode(endpoint, salt))`.

Each epoch the miner calls `sealEndpoint` with one ciphertext per committee member. Each ciphertext is produced as:

1. `(ct, ss) = ML-KEM-768.Encaps(pk_verifier)`
2. `key = HKDF-SHA256(ss, info = chainId ‖ hub ‖ bountyId ‖ slot ‖ epoch ‖ verifier)`
3. `blob = ct ‖ AES-256-GCM(key, endpoint ‖ salt)`

Binding the key to the chain, contract, bounty, slot, epoch and recipient prevents a blob from being replayed into another context. Verifiers register their ML-KEM public key once; the contract stores its hash and emits the key in an event.

A verifier decrypts its blob and recomputes the commitment. If it does not match, the slot fails with reason `endpoint_mismatch`. A miner therefore cannot show different verifiers different addresses, and cannot later claim a different one. Verifiers' public reports name sealed slots only as `sealed:<commitment>`. A sealed miner announces to no DHT and no tracker.

We use a post-quantum KEM because the blobs are public forever. An adversary who records them today and obtains a quantum computer later still cannot read them.

### 9.3 Network routing through Nym

All of the node software's outbound traffic can be forced through a local Nym SOCKS5 client: chain reads and transactions, `.torrent` downloads and HTTP tracker announces. UDP trackers, which SOCKS5h cannot carry, are skipped. Routing is **fail-closed**: if the Nym client is down, requests fail rather than fall back to a direct connection. Every command can write a ledger of each outbound connection and its route, so the claim can be checked.

In the browser, a Nym switch routes chain reads through `mixFetch`.

The one deliberate exception is the probe itself, which goes direct by default because a mixnet's added latency would erase the timing signal of §7. A probe exposes the miner's address only to that epoch's five verifiers, who already hold it. `--probe-via-nym` routes probes too, at the cost of the timing test.

### 9.4 Gasless private transactions

A transaction from a user's own address reveals that address's activity to the RPC and pins it to the user's network location. With Nym on, the web app never sends one:

1. The wallet signs an EIP-712 `ForwardRequest` locally, without network access. Approvals are EIP-2612 permits signed the same way.
2. The signed request travels through `mixFetch` to a relayer.
3. The relayer checks the target, function allowlist, value, gas limit, deadline and signature, simulates the call, and submits it through the ERC-2771 forwarder, paying the gas.
4. The hub recovers the original signer as `_msgSender()`.

The relayer can refuse or delay a request but cannot alter or forge one. The user's address needs no native token at all.

### 9.5 What each party learns

| Observer | Learns | Does not learn |
|---|---|---|
| Chain readers | Wallets, stakes, payouts, commitments, ciphertexts | Any sealed miner's address |
| RPC, trackers, site host (Nym on) | Requests from a Nym exit | Who sent them |
| Relayer | Which wallet acted | The user's IP address |
| A committee member | Sealed addresses for that epoch's bounty | Addresses from other epochs or bounties |
| Quantum adversary, later | Everything chain readers learn | Sealed addresses |

### 9.6 Private download

`seedstake get` fetches a bounty's `.torrent` through Nym, checks it against the chain, and downloads with libtorrent configured to send every tracker and peer connection through the SOCKS5 client (`proxy_peer_connections`), with DHT, local peer discovery, UPnP, NAT-PMP and uTP disabled, incoming connections refused and `anonymous_mode` on. UDP trackers are dropped because the SOCKS5 path carries TCP only. Without a proxy the command refuses to run, and with a dead proxy nothing downloads. Seeders, trackers and the torrent host see a Nym exit. Large models are slow over five hops; running inside NymVPN's fast mode trades some anonymity for speed.

### 9.7 Private inference

Nodes that hold a model can serve it through an API. They stake in an `InferenceRegistry`, publish an ML-KEM-768 key and an endpoint, and optionally an attestation hash.

**Anonymous payment.** A user deposits stablecoin into a `CreditVault` (through the relayer, without gas), then obtains bearer tokens with Chaum RSA blind signatures: the client picks a random serial *s*, computes *m = FDH(s, key, domain, chain)*, sends *m·rᵉ mod n* and unblinds the signature. Each request carries one token; the node checks *σᵉ ≡ m (mod n)*, refuses serials it has seen, and later redeems tokens in batches. The vault verifies each signature with the modexp precompile, records the serial as spent and pays the node, never more than total deposits. Blinding is perfectly hiding, so the issuer cannot link a redeemed token to the deposit that bought it, even with unbounded computation. A quantum adversary could forge tokens under an old key, which short-lived keys limit, but could not break the unlinkability of tokens already issued.

**Sealed requests.** The prompt, the token and a one-time reply key are sealed to the chosen node with ML-KEM-768, HKDF-SHA256 and AES-256-GCM, bound to the node's address; the answer returns under the one-time key. Requests travel through Nym, carry no account, and go to a node chosen at random, so a node sees unlinkable one-off requests.

**Limit.** The answering node sees the prompt it answers. Hiding it from the node requires confidential-computing hardware with remote attestation; clients can already restrict themselves to nodes with an attestation hash (`--require-tee`), but verifying attestation reports is future work.

## 10. Economics

### 10.1 Parameters

| Parameter | Default |
|---|---|
| Protocol fee | 10% of each payout |
| Verifier share of the fee | 50%, split among the members who revealed |
| Miner stake | 2 × *r* |
| Committee size *k* | 5 |
| Minimum reveals | 3 |
| Pass threshold | 2/3 of reveals (3 of 3, 3 of 4, 4 of 5) |
| Missed reveal | 10% of verifier stake |
| Hard strikes to slash / soft strikes to evict | 2 / 3 |
| Storage-proof blocks per slot per epoch | 2 |
| Commit and reveal windows | 12 hours each |
| Epoch length | 1 hour to 31 days |
| Verifier stake / unbonding | 1,000 USDT / 35 days |

### 10.2 Worked example

A DAO posts *B* = 10,000 USDT for *R* = 5 copies over *M* = 12 monthly epochs. Each cell is worth *r* = 166.67 USDT. A passing miner receives 150.00 per epoch; 8.33 goes to the revealing verifiers and 8.33 to the treasury. A miner stakes 333.33. If every cell passes, miners earn 9,000, verifiers 500 and the treasury 500. If one slot stays empty for two epochs, 333.33 returns to the DAO.

### 10.3 Incentives

- **Miners** are paid only for copies that pass, and lose stake only for repeated failures they cannot explain with a storage proof.
- **Verifiers** are paid only when they reveal, cannot copy each other's votes, and are penalised for committing without revealing.
- **Sponsors** pay only for verified cells and recover the rest.
- **Neglect raises the price.** Top-ups increase *r* on remaining cells, which draws miners to unseeded models.

## 11. Security analysis

### 11.1 Collusion within a committee

Let a fraction *f* of registered verifiers collude. With *k* = 5 and all members revealing, the number of colluders on a committee is approximately binomial *X ~ Bin(5, f)*.

- **False pass** of a miner who does not hold the data needs at least 4 passing votes, so *X ≥ 4*.
- **False fail** of an honest miner needs only 2 failing votes, so *X ≥ 2*.

| Colluding fraction *f* | P(false pass) | P(false fail) |
|---|---|---|
| 10% | 0.05% | 8.2% |
| 20% | 0.67% | 26.3% |
| 33% | 4.5% | 53.9% |
| 50% | 18.8% | 81.3% |

The threshold is deliberately asymmetric: paying for missing data is hard to force, while failing honest data is easy to force. §6 is what makes the second case tolerable. A false fail against a miner with storage proofs costs only that epoch's payment, never the stake. Colluders who instead withhold reveals to void epochs lose 10% of their stake each time.

### 11.2 Sybil verifiers and address exposure

This is the most important open problem. Anyone can register as a verifier by staking, and each committee member can read that epoch's sealed address. If a fraction *f* of verifiers belong to one adversary, the probability that at least one of them sits on a given committee is *1 − (1 − f)⁵*: 41% per epoch at *f* = 10%, 67% at 20%. Over a year of monthly epochs, exposure of a given sealed address is close to certain even at *f* = 10%.

Sealed endpoints therefore protect miners from the public, from chain archives and from future quantum adversaries, but **not** from a well-funded adversary who registers many verifiers. The planned fix is to let miners be reachable only through a Nym address, so verifiers can probe them without ever learning an IP (§14).

### 11.3 Randomness

The committee seed uses the previous block hash and `prevrandao`. A block producer can bias it by choosing whether to publish a block, which is a limited but real influence on committee composition. A VRF or the chain's native randomness service is on the roadmap.

### 11.4 Administrative trust

The deployment has an admin role that can pause the hub, change parameters, set the treasury and withdraw protocol fees, and a curator role that approves bounties. These are trusted roles in the current version. Pausing does not let the admin take bounty or stake funds, and an accounting invariant (the token balance equals the sum of all bounty balances, stakes, claimable amounts and fees) is fuzz-tested.

### 11.5 The relayer

A relayer sees which wallet acts and when, and could censor. It cannot forge or modify requests, because the forwarder verifies EIP-712 signatures and nonces and the hub checks deadlines. Anyone can run a relayer, and users can always fall back to sending transactions themselves.

## 12. Implementation

The reference implementation is open source.

- **Contracts:** Solidity 0.8.24 with OpenZeppelin 5.0.2 (AccessControl, Pausable, ReentrancyGuard, ERC2771Context, ERC2771Forwarder). The hub is about 810 lines.
- **Node software:** about 3,000 lines of Python: miner (seeding through libtorrent, sealing, storage proofs), verifier (probes, ML-KEM, commit–reveal), relayer, deployment tools and the availability index.
- **Web app:** a static site with no build step. It computes torrent infohashes and content commitments in the browser, signs relayed calls, and is fully bilingual.
- **Tests:** 46 contract tests including invariant fuzzing (about 95% line coverage) and 64 Python tests covering end-to-end bounties on a local chain, real BitTorrent seeding and probing, the privacy layer and browser flows.

Automated tests use a local SOCKS5 proxy and a `mixFetch` stand-in for Nym. Evidence from the live mixnet is produced separately with `tools/nym_evidence.py`.

## 13. Related work

**Filecoin** proves storage of sealed replicas with Proof-of-Replication and Proof-of-Spacetime, and makes retrieval a separate market. Seedstake does not change how data is stored; it pays for copies already being served over BitTorrent, the format the models are downloaded in.

**Arweave** sells permanent storage for a one-time fee backed by an endowment. It suits small, permanent records; it does not provide BitTorrent swarms for hundred-gigabyte models, nor seeder privacy.

**Paid storage networks** such as Storj and Sia pay hosts for encrypted, erasure-coded storage behind their own clients.

**Token-incentivised BitTorrent** systems pay for bandwidth within their own clients and networks; they do not verify full copies of a specific file set or hide seeders.

**Mirrors and hosts** such as model hubs remain the main distribution channel; Seedstake is designed to sit alongside them as a backstop.

## 14. Limitations and future work

- **Sybil verifiers can collect addresses** (§11.2). Planned: Nym-only miner endpoints, verifier reputation, and higher stakes for verifiers who see sealed slots.
- **Committee randomness** can be biased by block producers (§11.3). Planned: VRF-based draws.
- **Admin and curator roles are trusted** (§11.4). Planned: timelocks, then governance.
- **ML-KEM implementation.** The current Python implementation passes the NIST test vectors but is not hardened against side channels. Wallet signatures remain classical ECDSA.
- **Live-mixnet evaluation.** The design has been tested end to end against stand-ins; measurements on the live Nym network are the next step.
- **Inference nodes see prompts.** Until attested confidential computing is supported, a node sees each prompt it answers, though not who sent it.
- **The token issuer is trusted for issuance limits.** It cannot redeem or link tokens, but it decides how many tokens a deposit buys. Planned: several issuers with threshold signing.
- **No external audit yet.** The contracts must not hold real funds until audited.

## 15. Conclusion

Paying people to keep open models available is easy to propose and hard to make safe. Seedstake pays only for copies that a random committee can verify block by block, protects honest miners with on-chain storage proofs, and keeps miners' addresses off the chain and their traffic inside a mixnet. The remaining gaps, chiefly sybil verifiers, are stated with numbers above, and the roadmap addresses them before any mainnet deployment.

## References

1. A. Norberg. *BEP 52: The BitTorrent Protocol Specification v2.* BitTorrent.org, 2017.
2. NIST. *FIPS 203: Module-Lattice-Based Key-Encapsulation Mechanism Standard.* 2024.
3. H. Krawczyk, P. Eronen. *RFC 5869: HMAC-based Extract-and-Expand Key Derivation Function (HKDF).* IETF, 2010.
4. M. Dworkin. *NIST SP 800-38D: Galois/Counter Mode (GCM) and GMAC.* 2007.
5. C. Diaz, H. Halpin, A. Kiayias. *The Nym Network.* 2021.
6. A. M. Piotrowska, J. Hayes, T. Elahi, S. Meiser, G. Danezis. *The Loopix Anonymity System.* USENIX Security, 2017.
7. G. Danezis, I. Goldberg. *Sphinx: A Compact and Provably Secure Mix Format.* IEEE S&P, 2009.
8. R. Bloemen, L. Logvinov, J. Evans. *EIP-712: Typed structured data hashing and signing.* 2017.
9. M. Lundfall. *EIP-2612: Permit extension for EIP-20 signed approvals.* 2020.
10. R. Bulgakov et al. *ERC-2771: Secure protocol for native meta transactions.* 2020.
11. Protocol Labs. *Filecoin: A Decentralized Storage Network.* 2017.
12. S. Williams et al. *Arweave: A Protocol for Economically Sustainable Information Permanence.* 2019.
