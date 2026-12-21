# 命令行

```bash
pip install -r py/requirements.txt
python -m seedstake [全局选项] <分组> <命令> [选项]
```

## 全局选项

| 选项 | |
|---|---|
| `--rpc`、`--hub` | 链的 RPC 和主合约地址（或环境变量 `SEEDSTAKE_RPC`、`SEEDSTAKE_HUB`） |
| `--key-file` | 私钥文件（或 `SEEDSTAKE_KEY`）；私钥从不从命令行参数读取 |
| `--nym socks5h://127.0.0.1:1080` | 所有 RPC、下载和 tracker 请求都经 Nym SOCKS5 客户端（或 `SEEDSTAKE_SOCKS`） |
| `--ledger file.json` | 记录每个对外连接和它的路线 |
| `--cache` | 下载的 `.torrent` 文件存放位置 |

## 命令

| 命令 | 作用 |
|---|---|
| `sponsor create <种子> --budget N [--replicas 5] [--epochs 12] [--epoch-length 2592000] [--meta-uri URL] [--file 路径]` | 挂悬赏 |
| `sponsor topup <编号> <金额>` · `sponsor withdraw <编号>` · `sponsor list` | 管理悬赏 |
| `miner jobs` | 有空席位的悬赏 |
| `miner check <编号> --endpoint host:port [--torrent-uri URL]` | 按验证节点的方式检查自己 |
| `miner join <编号> --endpoint host:port [--slot N] [--public-endpoint] [--state 文件] [--torrent-uri URL]` | 交押金接单（默认加密地址） |
| `miner seal [--state 文件] [--watch 秒]` | 给每届新委员会加密地址 |
| `miner seed <种子> --dir 目录 [--sealed] [--listen 0.0.0.0:6881]` | 用内置客户端做种 |
| `miner prove <编号> --dir 目录` | 提交本期存储证明 |
| `miner status` · `miner claim` · `miner leave <编号>` | 我的席位、提取、退出 |
| `verifier register` · `verifier run` | 加入，然后常驻运行（[选项](#/verifiers)） |
| `verifier round` · `verifier vote` · `verifier settle` | 常驻程序的单个步骤，调试用 |
| `verifier exit` · `verifier withdraw` | 退出并取回押金 |
| `index build <目录文件> [--out 文件]` | 生成可用性指数 |
| `relay [--host 0.0.0.0] [--port 8790]` | 运行网页交易的中继 |
| `admin deploy` · `admin grant` · `admin curate <编号> [--torrent 文件] [--reject]` · `admin params` · `admin fees` | 运营者命令 |

## 其他工具

| | |
|---|---|
| `deploy/deploy.py` | 一条命令部署，带测试网和主网配置 |
| `tools/demo_chain.py` | 往本地链灌演示数据 |
| `tools/nym_evidence.py` | 生成 Nym 路由证据 |
