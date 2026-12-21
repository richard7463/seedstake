# 使用 Nym

Seedstake 的每个部分都可以让流量经过 [Nym 混淆网络](https://nym.com)，RPC 服务商、种子托管方和 tracker 看到的是 Nym 出口网关，而不是你。本页讲怎么设置、怎么核查。

## 1. 启动 Nym SOCKS5 客户端

从 [Nym 发布页](https://github.com/nymtech/nym/releases) 下载 `nym-socks5-client`，然后：

```bash
# --provider 填一个出口网关的客户端地址，从 Nym 浏览器里复制
./nym-socks5-client init --id seedstake --use-reply-surbs true --provider <exit-gateway-address>
./nym-socks5-client run --id seedstake        # 监听 localhost:1080
```

## 2. 矿工和验证节点

每条命令加 `--nym socks5h://127.0.0.1:1080`，或设置环境变量 `SEEDSTAKE_SOCKS`。加 `--ledger 文件.json` 会记录每个对外连接及其路线。

```bash
# 验证节点：第一次运行自动生成 ML-KEM 密钥并把公钥登记到链上
python -m seedstake --nym socks5h://127.0.0.1:1080 --ledger verifier-ledger.json \
  --key-file verifier.key verifier run

# 矿工：默认加密地址接单；做种不向 DHT 和 tracker 公布自己
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file miner.key miner join 3 --endpoint 203.0.113.7:6881
python -m seedstake miner seed model.torrent --dir /data/models --sealed
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file miner.key miner seal --watch 300
```

打开 `--nym` 后路由是**失败即关闭**的：Nym 客户端没开或断了，请求直接失败，不会改走直连。UDP tracker 会跳过，因为 SOCKS5 通道只承载 TCP。

## 3. 网页应用

点右上角的 **Nym 关**，打开开关。之后链上读取都走 Nym 的 `mixFetch`（随页面附带，只在打开时加载）。面板里有：

- **本页连接记录：** 经 Nym 的读取、直连读取，以及经中继或经钱包发出的交易数。打开 Nym 后刷新页面，直连读取应为 0。
- **出口 IP 对照：** 同一个查 IP 的服务，直连问一次、经 Nym 问一次。两个地址不同，说明对方看到的是 Nym 出口。

连不上 Nym 时，页面停止读取并提示，绝不改用直连。

## 4. 交易经中继

部署时加 `--relayer https://你的中继地址`，并运行中继：

```bash
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file relayer.key relay --port 8790
```

打开 Nym 后，应用里的每个写操作（挂悬赏、接单、追加、提取、注册）都变成离线的 EIP-712 签名，经 Nym 发给中继，由中继提交并付 gas。中继只转发悬赏合约的用户函数，改不了签名内容，只能拒绝或拖延。

## 5. 提交用的证据

```bash
python tools/nym_evidence.py --socks socks5h://127.0.0.1:1080 \
  --rpc https://bsc-testnet-dataseed.bnbchain.org --hub <合约地址> --out evidence
```

会生成 `evidence/nym-evidence.md`（直连与经 Nym 的出口 IP 对照、经 Nym 的 RPC 调用及耗时、失败即关闭测试）和 `nym-ledger.json`。和矿工、验证节点真实运行时用 `--ledger` 生成的记录一起提交。

## 什么走 Nym

| 流量 | 经 Nym | 说明 |
|---|---|---|
| 矿工和验证节点的 RPC 调用 | 是 | 本地签名，经 Nym 发送 |
| 下载 `.torrent` | 是 | |
| HTTP tracker 公告 | 是 | 跳过 UDP tracker |
| 网页读取 | 打开开关后是 | `mixFetch` |
| 网页交易 | 打开开关并配置了中继后是 | 你的地址不发交易、不需要 gas |
| 验证节点抽查 | 默认否 | 计时测试需要真实延迟；`--probe-via-nym` 让抽查也走 Nym，但不做计时 |

这能保护什么、不能保护什么，见[隐私](#/privacy)。
