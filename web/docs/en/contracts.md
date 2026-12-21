# Contracts

Solidity 0.8.24, OpenZeppelin 5. Source in `contracts/src/`.

## SeedstakeHub

**Sponsors**

| Function | |
|---|---|
| `createBounty(NewBounty)` | Lock USDT for a torrent or a single file |
| `topUp(id, amount)` | Add funds for the remaining epochs |
| `cancel(id)` | Withdraw a bounty that is still pending |
| `withdrawRemainder(id)` | Collect unspent funds after the bounty ends |

**Miners**

| Function | |
|---|---|
| `join(id, slot, endpoint, torrent, torrentURI)` | Take a slot with a public endpoint |
| `joinSealed(id, slot, endpointCommit, torrent, torrentURI)` | Take a slot with only a commitment on chain |
| `sealEndpoint(id, slot, epoch, to[], blobs[])` | Post the endpoint encrypted to this epoch's committee |
| `storageChallenge(id, slot)` / `proveStorage(...)` | Read the epoch's challenge and submit a storage proof |
| `requestLeave(id, slot)` | Leave after the current epoch; the stake is returned |
| `claim()` | Withdraw everything credited to you |

**Verifiers**

| Function | |
|---|---|
| `registerVerifier()` | Stake and become eligible for committees |
| `setKemKey(bytes)` | Publish an ML-KEM-768 key (1,184 bytes) |
| `commit(id, epoch, hash)` / `reveal(id, epoch, passMask, reportHash, salt)` | Vote |
| `settle(id)` | Close a due epoch (anyone) |
| `exitVerifier()` / `withdrawVerifierStake()` | Leave and collect the stake after unbonding |

**Views:** `getBounty`, `getSlots`, `getSlot`, `getCommittee`, `epochInfo`, `currentEpoch`, `claimable`, `verifiers`, `verifierCount`, `kemKeyHash`, `commitmentOf`, `totalBountyBalance`.

**Admin:** `curate` (curator role), `setParams`, `setTreasury`, `withdrawFees`, `pause`, `unpause`.

**Events used by the app:** `Settled(id, epoch, paidMask, failedMask, voided)`, `KemKeySet(verifier, key)`, `EndpointSealed(id, slot, epoch, to, blobs)`.

## SeedstakeForwarder

An OpenZeppelin `ERC2771Forwarder`. It checks the EIP-712 signature, nonce and deadline of a signed call, then executes it on the hub with the signer appended. The hub treats the signer as the sender.

## MockUSD

A testnet stablecoin with 18 decimals, an open `mint` (the faucet) and EIP-2612 `permit`.

## Addresses

The testnet deployment is pending. `deploy/deploy.py` writes the addresses to `deploy/deployments/<chainId>.json` and `web/config.json`, and they will be listed here once deployed.

## Security

The contracts are unaudited. Committee randomness uses block data; production needs a VRF. Use a testnet.
