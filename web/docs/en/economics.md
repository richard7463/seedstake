# Economics and parameters

## Defaults

| Parameter | Mainnet default | Testnet profile |
|---|---|---|
| Protocol fee | 10% of every payout | same |
| Verifier share of the fee | 50% | same |
| Miner stake | 2× one epoch's reward | same |
| Committee size | 5 | same |
| Minimum reveals for a valid epoch | 3 | same |
| Pass threshold | 2/3 of reveals | same |
| Missed-reveal penalty | 10% of verifier stake | same |
| Hard strikes before slashing | 2 | same |
| Soft strikes before eviction (stake returned) | 3 | same |
| Storage-proof blocks per slot per epoch | 2 | same |
| Commit window, reveal window | 12 h each | 10 min each |
| Epoch length | 1 h – 31 days (30 days in the CLI) | 1 h – 1 day |
| Verifier stake | 1,000 USDT | 100 USDT |
| Verifier unbonding | 35 days | 1 day + 20 min |
| Copies per bounty | 1–16 | same |

## Worked example

A DAO wants 5 independent copies of a model for 12 monthly epochs and posts 10,000 USDT.

| | |
|---|---|
| One cell (one copy, one epoch) | 10,000 ÷ 60 = 166.67 USDT |
| Miner receives per passing epoch | 166.67 × 0.9 = 150.00 USDT |
| Protocol fee per passing cell | 16.67 USDT, of which 8.33 goes to the verifiers who revealed |
| Miner stake | 2 × 166.67 = 333.33 USDT |
| If every cell passes | miners get 9,000, verifiers 500, treasury 500 |
| If a slot sits empty for 2 epochs | 333.33 USDT returns to the DAO at the end |

## Incentives in one line each

- **Miners** earn only for verified copies, and lose their stake for repeated failures they can't explain with a storage proof.
- **Verifiers** earn only by revealing, can't copy each other because votes are committed first, and can't take an honest miner's stake.
- **Sponsors** pay only for copies that exist, and get the rest back.
- **Scarcity raises the price.** Anyone can top up a neglected model, so empty slots get more attractive.
