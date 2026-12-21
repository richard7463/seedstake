# Slither static analysis

- **Tool:** Slither 0.11.6, 102 detectors
- **Target:** `contracts/src/SeedstakeHub.sol` (Solidity 0.8.24, via-IR, optimizer on), OpenZeppelin 5.0.2 excluded
- **Date:** December 2026
- **Raw output:** [`slither-2026-12.json`](slither-2026-12.json)

Reproduce:

```bash
pip install slither-analyzer
cd contracts && npm ci
slither src/SeedstakeHub.sol --compile-force-framework solc \
  --solc-remaps "@openzeppelin/contracts/=node_modules/@openzeppelin/contracts/" \
  --solc-args "--via-ir --optimize" --filter-paths node_modules
```

## Summary

| Detector | Impact | Findings | Assessment |
|---|---|---|---|
| `weak-prng` | High | 2 | Known limitation. Randomness from `blockhash` and `prevrandao` can be biased by a block producer. Disclosed in the whitepaper (§11.3). Fix planned: VRF or native chain randomness before mainnet. |
| `divide-before-multiply` | Medium | 2 | Accepted. 18-decimal amounts; rounding loses at most a few wei per operation and the dust stays accounted for (it remains in the bounty or goes to the treasury). Covered by the accounting invariant test. |
| `uninitialized-local` | Medium | 3 | False positive. Solidity zero-initialises locals; the masks and the verifier pool are meant to start at zero. |
| `timestamp` | Low | 6 | Accepted. Epoch, commit and reveal windows are hours to days long; a few seconds of timestamp drift has no effect. |
| `costly-loop` | Informational | 9 | Accepted. Loops run over at most 16 slots and at most 32 committee members (hard caps in the contract; the default committee is 5). |
| `cyclomatic-complexity` | Informational | 2 | Noted. `settle` and `_join` are the most complex functions and the most heavily tested (unit, end-to-end and invariant tests). |
| `dead-code` | Informational | 1 | False positive. `_msgData` is the override required to resolve `Context` and `ERC2771Context`. |

No finding is open other than the known randomness limitation, which is tracked on the roadmap.

## All findings

| Impact | Confidence | Detector | Location |
|---|---|---|---|
| High | Medium | `weak-prng` | SeedstakeHub.storageChallenge(uint256,uint256,uint8) (src/SeedstakeHub.sol#476-484) uses a weak PRNG: "out[j] = uint64(uint256(keccak256(bytes)(abi.encode(seed,slot,j))) % b.totalBlocks) (src/SeedstakeHub.sol#482)" |
| High | Medium | `weak-prng` | SeedstakeHub._drawCommittee(uint256,uint256) (src/SeedstakeHub.sol#657-672) uses a weak PRNG: "cand = verifierList[uint256(keccak256(bytes)(abi.encode(seed,j))) % n] (src/SeedstakeHub.sol#664)" |
| Medium | Medium | `divide-before-multiply` | SeedstakeHub.createBounty(SeedstakeHub.NewBounty) (src/SeedstakeHub.sol#212-249) performs a multiplication on the result of a division: |
| Medium | Medium | `divide-before-multiply` | SeedstakeHub.settle(uint256) (src/SeedstakeHub.sol#547-637) performs a multiplication on the result of a division: |
| Medium | Medium | `uninitialized-local` | SeedstakeHub.settle(uint256).failedMask (src/SeedstakeHub.sol#576) is a local variable never initialized |
| Medium | Medium | `uninitialized-local` | SeedstakeHub.settle(uint256).paidMask (src/SeedstakeHub.sol#575) is a local variable never initialized |
| Medium | Medium | `uninitialized-local` | SeedstakeHub.settle(uint256).verifierPool (src/SeedstakeHub.sol#574) is a local variable never initialized |
| Low | Medium | `timestamp` | SeedstakeHub.settle(uint256) (src/SeedstakeHub.sol#547-637) uses timestamp for comparisons |
| Low | Medium | `timestamp` | SeedstakeHub.commit(uint256,uint256,bytes32) (src/SeedstakeHub.sol#340-350) uses timestamp for comparisons |
| Low | Medium | `timestamp` | SeedstakeHub._join(uint256,uint8,string,bytes32,bytes32,string) (src/SeedstakeHub.sol#404-445) uses timestamp for comparisons |
| Low | Medium | `timestamp` | SeedstakeHub.reveal(uint256,uint256,uint256,bytes32,bytes32) (src/SeedstakeHub.sol#360-375) uses timestamp for comparisons |
| Low | Medium | `timestamp` | SeedstakeHub.currentEpoch(uint256) (src/SeedstakeHub.sol#782-786) uses timestamp for comparisons |
| Low | Medium | `timestamp` | SeedstakeHub.withdrawVerifierStake() (src/SeedstakeHub.sol#330-338) uses timestamp for comparisons |
| Informational | Medium | `costly-loop` | SeedstakeHub.settle(uint256) (src/SeedstakeHub.sol#547-637) has costly operations inside a loop: |
| Informational | Medium | `costly-loop` | SeedstakeHub._vacate(uint256,SeedstakeHub.Bounty,uint8,bool) (src/SeedstakeHub.sol#639-653) has costly operations inside a loop: |
| Informational | Medium | `costly-loop` | SeedstakeHub.settle(uint256) (src/SeedstakeHub.sol#547-637) has costly operations inside a loop: |
| Informational | Medium | `costly-loop` | SeedstakeHub.settle(uint256) (src/SeedstakeHub.sol#547-637) has costly operations inside a loop: |
| Informational | Medium | `costly-loop` | SeedstakeHub.settle(uint256) (src/SeedstakeHub.sol#547-637) has costly operations inside a loop: |
| Informational | Medium | `costly-loop` | SeedstakeHub.settle(uint256) (src/SeedstakeHub.sol#547-637) has costly operations inside a loop: |
| Informational | Medium | `costly-loop` | SeedstakeHub._vacate(uint256,SeedstakeHub.Bounty,uint8,bool) (src/SeedstakeHub.sol#639-653) has costly operations inside a loop: |
| Informational | Medium | `costly-loop` | SeedstakeHub.settle(uint256) (src/SeedstakeHub.sol#547-637) has costly operations inside a loop: |
| Informational | Medium | `costly-loop` | SeedstakeHub._vacate(uint256,SeedstakeHub.Bounty,uint8,bool) (src/SeedstakeHub.sol#639-653) has costly operations inside a loop: |
| Informational | High | `cyclomatic-complexity` | SeedstakeHub._join(uint256,uint8,string,bytes32,bytes32,string) (src/SeedstakeHub.sol#404-445) has a high cyclomatic complexity (13). |
| Informational | High | `cyclomatic-complexity` | SeedstakeHub.settle(uint256) (src/SeedstakeHub.sol#547-637) has a high cyclomatic complexity (21). |
| Informational | Medium | `dead-code` | SeedstakeHub._msgData() (src/SeedstakeHub.sol#803-805) is never used and should be removed |
