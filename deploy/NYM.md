# 隐私层：Nym 混淆网络 + 抗量子加密地址

Seedstake 要保护的，是"保住模型的人"。模型被平台下架那天，链上一张"谁在给哪个模型做种"的名单就是追查清单。隐私层做两件事：

1. **地址不上链（抗量子加密）**：矿工接单时链上只留 `keccak256(abi.encode(地址, 盐))`。每期把地址用 ML-KEM-768（NIST FIPS 203）单独加密给这一期随机抽中的委员会，只有他们能解开；解开后核对承诺，矿工没法给不同验证节点看不同地址。
2. **流量不露 IP（Nym）**：矿工、验证节点、网页的所有链上读写、种子下载、tracker 请求都可以走 Nym 混淆网络，RPC 服务商、种子托管方、tracker 看到的是 Nym 出口网关。

## 一、启动 Nym SOCKS5 客户端

从 <https://github.com/nymtech/nym/releases> 下载 `nym-socks5-client`（macOS / Debian 系有现成二进制），然后：

```bash
# --provider 填一个 Exit Gateway 的地址：在 Nym 浏览器（mixnet explorer）或 Harbourmaster 里复制它的 Client ID
./nym-socks5-client init --id seedstake --use-reply-surbs true --provider <exit-gateway-address>
./nym-socks5-client run --id seedstake       # 监听 localhost:1080
```

## 二、矿工和验证节点

所有命令加 `--nym socks5h://127.0.0.1:1080`（或设环境变量 `SEEDSTAKE_SOCKS`）。加 `--ledger 文件` 会记录这次运行的每一个对外连接和它走的路线。

```bash
# 验证节点：第一次运行自动生成 ML-KEM 密钥并把公钥发到链上
python -m seedstake --nym socks5h://127.0.0.1:1080 --ledger verifier-ledger.json \
  --key-file verifier.key verifier run

# 矿工：默认加密地址接单；做种不向 DHT / tracker 公布自己
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file miner.key miner join 3 --endpoint 203.0.113.7:6881
python -m seedstake miner seed model.torrent --dir /data/models --sealed
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file miner.key miner seal --watch 300   # 每期给新委员会加密地址
```

`--nym` 打开后是"失败即停"：Nym 客户端没开或断了，请求直接报错，不会退回直连。UDP tracker 会跳过（混淆网络的 SOCKS5 通道只走 TCP）。

## 三、网页

右上角点 **Nym 关** 打开面板，打开开关。之后本页所有链上读取都走 Nym（用 Nym 官方的 mixFetch，随页面附带，只在打开开关时加载）。面板里有：

- **本页连接记录**：经 Nym 的读取次数、直连次数、经钱包发出的交易数。打开 Nym 后刷新页面，直连次数应为 0。
- **出口 IP 对照**：同一个查 IP 的服务，直连和经 Nym 各问一次，两个 IP 不同就说明对方看到的是 Nym 出口网关。

连不上 Nym 时页面停止读取并提示，不会改用直连。

**交易也走 Nym**：部署时加 `--relayer https://你的中继地址`，并运行中继：

```bash
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file relayer.key relay --port 8790
```

打开 Nym 后，网页里的每个写操作（挂悬赏、接单、追加、提取、注册验证节点……）都变成：钱包离线签名 → 经 Nym 发给中继 → 中继上链。中继只转发本合约的用户操作（不转发管理员操作），改不了签名内容，只能拒绝或延迟。

## 四、生成提交用的路由证据

```bash
python tools/nym_evidence.py --socks socks5h://127.0.0.1:1080 \
  --rpc https://bsc-testnet-dataseed.bnbchain.org --hub <合约地址> --out evidence
```

输出 `evidence/nym-evidence.md`（出口 IP 对照、经 Nym 的 RPC 调用和耗时、"失败即停"测试）和 `nym-ledger.json`。把它和矿工、验证节点真实运行时 `--ledger` 生成的记录一起提交。

## 五、什么走 Nym，什么不走

| 流量 | 是否经 Nym | 说明 |
|---|---|---|
| 矿工 / 验证节点的链上读写（RPC） | 是 | 签名在本地，发送也经 Nym |
| 下载 .torrent 文件 | 是 | |
| HTTP tracker 请求 | 是 | UDP tracker 跳过，不会直连 |
| 网页的链上读取 | 是（打开开关后） | mixFetch |
| 网页发出的交易 | 是（打开开关且配置了中继） | 钱包只离线签名（EIP-712），签好的请求经 mixFetch 发给中继，中继经 ERC-2771 转发合约上链并付 gas；授权用 EIP-2612 permit 离线签名。用户地址不发任何交易，也不需要 gas |
| 验证节点抽查矿工数据 | 默认否 | 防外包的计时检测要量真实网络延迟，而混淆网络会故意加随机延迟。加 `--probe-via-nym` 可以让抽查也走 Nym：数据和证明照样核对，只是不做计时检测。矿工地址只有本期委员会能解开，所以直连抽查暴露的范围也只是这几个验证节点 |

## 已知限制

- ML-KEM 用的是 `kyber-py`（纯 Python，过了 NIST 测试向量，但没做抗侧信道加固），测试网够用，主网前换成常数时间实现。
- 委员会成员解开地址后就知道了这一期的矿工地址；这是"谁都查不到"和"有人能抽查"之间的取舍，范围被限制在每期随机抽出的 5 个节点。
- 加密做种的矿工不向公共网络公布自己，平时只给委员会抽查；需要对外分发时再公开做种。
- 交易本身在链上是公开的：钱包地址、金额、时间都看得到，隐私层隐藏的是"地址背后的 IP"。
