# 合约

Solidity 0.8.24，OpenZeppelin 5。源码在 `contracts/src/`。

## SeedstakeHub

**赞助方**

| 函数 | |
|---|---|
| `createBounty(NewBounty)` | 为一个种子或单个文件锁定 USDT |
| `topUp(id, amount)` | 给剩下的周期追加资金 |
| `cancel(id)` | 撤回还在等审核的悬赏 |
| `withdrawRemainder(id)` | 悬赏结束后取回没花完的钱 |

**矿工**

| 函数 | |
|---|---|
| `join(id, slot, endpoint, torrent, torrentURI)` | 用公开地址接单 |
| `joinSealed(id, slot, endpointCommit, torrent, torrentURI)` | 链上只留承诺接单 |
| `sealEndpoint(id, slot, epoch, to[], blobs[])` | 把地址加密发给本期委员会 |
| `storageChallenge(id, slot)` / `proveStorage(...)` | 读取本期挑战并提交存储证明 |
| `requestLeave(id, slot)` | 当期结束后退出，押金退回 |
| `claim()` | 取出记在你名下的全部金额 |

**验证节点**

| 函数 | |
|---|---|
| `registerVerifier()` | 交押金，进入委员会候选 |
| `setKemKey(bytes)` | 发布 ML-KEM-768 公钥（1,184 字节） |
| `commit(id, epoch, hash)` / `reveal(id, epoch, passMask, reportHash, salt)` | 投票 |
| `settle(id)` | 结算到期的一期（任何人都能调用） |
| `exitVerifier()` / `withdrawVerifierStake()` | 退出，解锁期后取回押金 |

**查询：** `getBounty`、`getSlots`、`getSlot`、`getCommittee`、`epochInfo`、`currentEpoch`、`claimable`、`verifiers`、`verifierCount`、`kemKeyHash`、`commitmentOf`、`totalBountyBalance`。

**管理：** `curate`（审核员角色）、`setParams`、`setTreasury`、`withdrawFees`、`pause`、`unpause`。

**网页用到的事件：** `Settled(id, epoch, paidMask, failedMask, voided)`、`KemKeySet(verifier, key)`、`EndpointSealed(id, slot, epoch, to, blobs)`。

## SeedstakeForwarder

OpenZeppelin 的 `ERC2771Forwarder`：核对签名请求的 EIP-712 签名、nonce 和截止时间，然后附上签名人调用主合约。主合约把签名人当作发送方。

## MockUSD

测试网稳定币：18 位小数，开放的 `mint`（水龙头），支持 EIP-2612 `permit`。

## 地址

测试网部署还没完成。`deploy/deploy.py` 会把地址写进 `deploy/deployments/<链 ID>.json` 和 `web/config.json`，部署后会列在这里。

## 安全

合约未经审计。委员会随机数用的是区块数据，正式上线需要 VRF。请只在测试网使用。
