# Glossary

| Term | Meaning |
|---|---|
| **Bounty** | Funds locked by a sponsor to keep a number of copies of a model seeded for a number of epochs. |
| **Slot** | One copy in a bounty. A miner stakes to take a slot. A bounty has 1–16 slots. |
| **Epoch** | One period of a bounty, between 1 hour and 31 days. Each slot is checked and paid once per epoch. |
| **Cell** | One slot for one epoch. Worth budget ÷ (slots × epochs), paid only if that slot passes that epoch. |
| **Replica grid** | The picture of a bounty: one row per slot, one column per epoch, one square per cell. |
| **Sponsor** | Whoever locks the funds. Unspent funds return to them. |
| **Curator** | Confirms that a model's license allows redistribution before a bounty opens. |
| **Miner** | Seeds the model in a slot and is paid per passing epoch. |
| **Verifier** | Staked participant who probes miners when drawn onto a committee. |
| **Committee** | The five verifiers drawn at random for one bounty and one epoch. |
| **Probe** | A check over BitTorrent: 64 random 16 KiB blocks with Merkle proofs, plus a timing test. |
| **Commit–reveal** | Voting in two steps, a hash first and the vote later, so nobody can copy another vote. |
| **Void epoch** | An epoch with fewer than three reveals. Nobody is paid or penalised. |
| **Storage proof** | Two random blocks per slot per epoch, checked by the contract itself against the content commitment. |
| **Hard strike / soft strike** | A failed epoch without / with a valid storage proof. Two hard strikes slash the stake; three soft strikes evict the miner with the stake returned. |
| **Content commitment** | A root over the files' BitTorrent v2 roots, stored in the bounty so the contract can check storage proofs. |
| **Per-file bounty** | A bounty for one file, served by any torrent that contains it. |
| **Sealed endpoint** | A miner address stored on chain only as a commitment and encrypted each epoch to the committee with ML-KEM-768. |
| **ML-KEM-768** | A post-quantum key-encapsulation standard (NIST FIPS 203). |
| **Nym, mixnet** | A network that hides who talks to whom by mixing packets through several nodes with cover traffic. |
| **mixFetch** | Nym's browser library for sending web requests through the mixnet. |
| **Fail closed** | When Nym is unavailable, requests fail instead of falling back to a direct connection. |
| **Relayer** | A service that submits users' signed calls and pays the gas, so their addresses send no transaction. |
| **Forwarder** | The ERC-2771 contract the relayer submits through; the hub recovers the original signer from it. |
| **Permit** | An EIP-2612 signed token approval, used instead of an approval transaction. |
| **Availability index** | A count of independent full copies of each open model in public swarms, one per /24 network. |
