# Seedstake

[English](README.md) · 中文

**开源 AI 的隐私访问层：用开源 AI，不留下"是你"的痕迹。**

调用、下载、托管开源模型都会留下痕迹：API 服务商知道谁问了什么，种子群看得到谁在下哪个模型，RPC 服务商光凭查询规律就能认出谁在提供什么。Seedstake 切断"你做的事"和"你是谁"之间的联系：

- **私密调用**（[现在就试](web/try/index.html)）：兼容 OpenAI 的接口，经 Nym 混淆网络访问，用盲签名匿名券付费（试用券只要工作量证明），问题用 ML-KEM-768 加密给一个随机节点。
- **给智能体用**（[文档](web/docs/zh/agents.md)）：`seedstake api mcp` 是 MCP 服务，Claude 等智能体可以调用 `private_ask`；`api proxy` 是兼容 OpenAI 的本地接口，LangChain、n8n 直接可用。
- **私密下载**：`seedstake get`，tracker 和每个节点连接都走 Nym。
- **让模型一直有人保**：给验证通过的副本付稳定币悬赏，矿工地址只加密给当期验证节点（下面详述）。

对照 BNB Chain 隐私白皮书的五类暴露面：身份、数据和凭证、意图和执行在网络层覆盖；交易关系部分覆盖；资产和余额交给隐私池。表格见 [docs/privacy](web/docs/zh/privacy.md)。每一条路由说法都有公开的[路由报告](ROUTING_REPORT.md)。

**本次黑客松新做的部分**（2026-12-15 开始）：v0.4–v0.9 的所有隐私和 Nym 相关功能。v0.1–v0.3 的保种悬赏 MVP 是之前已有的工作。详见英文 README 的 "What existed before, and what is new in this hackathon"。

## 供给侧：付费保种

给开源大模型的种子付工资，并证明它们脱离 Hugging Face 也下得到。

- **赞助方**用稳定币挂悬赏："这个模型保 N 份副本 × M 个周期"。
- **矿工**押金占位，用任何 BT 客户端做种，合格就按周期领钱。
- **验证节点**开放注册（押金），每期随机抽 5 人委员会，先承诺后揭示结果；不揭示扣押金，揭示者分协议费。抽查只走 BitTorrent 连接，不碰任何 HTTP 源：v2 种子每次随机抽 64 个 16 KiB 小块并核对默克尔证明（BEP 52），再逐个计时 8 块检测"临时转发"；v1 种子退回整片 SHA-1。
- **存储证明**：v2 悬赏在链上记录内容承诺，矿工每期提交链上挑中的 2 个块和默克尔路径；有证明的矿工不会被罚押金，验证节点能扣工资、拿不走押金。
- **按文件悬赏**：悬赏可以只保一个文件（比如一个权重分片）。矿工可以做任何包含它的种子，原仓库、镜像、重新打包的版本共用一份保护；这种悬赏的内容承诺由合约自己核对。
- **可用性指数**公开每个模型不靠 HF 的独立副本数。
- **隐私层（BNB Chain 隐私黑客松 · Nym 赛道）**：矿工地址不上链，链上只留承诺，每期用抗量子的 ML-KEM-768 只加密给本期委员会；矿工、验证节点、网页的链上请求和下载都可以经 Nym 混淆网络，"失败即停"，并能导出路由证据。网页的交易也可以经 Nym：钱包离线签名，经 Nym 发给中继上链（ERC-2771 + permit），用户地址不发交易。见 `deploy/NYM.md`；给评委的英文说明见 `SUBMISSION.md`。
- **中英双语网页**：默认跟随浏览器语言，右上角切换。
- **网页 dApp**（`web/`）：挂悬赏（浏览器里算 infohash 和承诺）、接单、提款、验证节点注册、指数页。

设计与威胁模型见开发文档《Seedstake 开发文档》。

## 目录

| 路径 | 内容 |
| --- | --- |
| `contracts/src/SeedstakeHub.sol` | 悬赏、席位、押金、抽查结果、结算与罚没 |
| `contracts/src/MockUSD.sol` | 测试网稳定币 |
| `contracts/test/` | 单元测试、模糊测试、偿付不变量测试（Foundry）；`Base.t.sol` 在 Solidity 里构造默克尔树测存储证明 |
| `py/seedstake/peerwire.py` | BT 抽查客户端：v1 整片 + v2 块级默克尔证明 + 随机读计时 |
| `py/seedstake/torrent.py` | 种子解析（v1/v2）、内容承诺、存储证明的默克尔路径 |
| `py/seedstake/verifier.py` | 验证节点：注册、委员会内抽查、承诺揭示、结算、公开报告 |
| `py/seedstake/index.py` | 可用性指数：tracker 发现 peer、轻量抽查、生成网页 |
| `py/seedstake/__main__.py` | 命令行：admin / sponsor / miner / verifier / index |
| `py/tests/` | 抽查、v2 作恶节点、计时、tracker、端到端（含按文件悬赏）、浏览器交叉核对与界面测试、部署脚本 |
| `py/seedstake/pq.py`、`net.py` | 抗量子地址加密（ML-KEM-768 + AES-GCM）；经 Nym SOCKS5 的统一出网与连接记录 |
| `py/seedstake/relay.py`、`contracts/src/SeedstakeForwarder.sol` | 中继：转发离线签名的网页交易（ERC-2771） |
| `tools/nym_evidence.py` | 生成 Nym 路由证据（出口 IP 对照、经 Nym 的 RPC、失败即停） |
| `web/` | 整个网站（纯静态，直接托管）：落地页、`app.html` 应用、`docs/` 文档站、白皮书、网络概况、路线图、安全、品牌、`llms.txt` 等 |
| `site/` | 生成页面的源文件（落地页、网络概况、品牌页模板，白皮书等中英 Markdown），用 `make site` 生成到 `web/` |
| `docs/` | 架构说明、Slither 静态分析报告 |
| `deploy/` | `deploy.py` 一键部署、`docker-compose.yml`（3 个验证节点 + 指数 + 网页）、部署说明 |

## 环境

- Foundry（`forge`、`anvil`）与 solc 0.8.24
- Python 3.11+：`pip install -r py/requirements.txt`
- 可选：Node 22+ 和 Chrome，跑浏览器测试前在 `web/tests` 里 `npm install`

## 测试

```bash
make test          # 合约 + Python 全部测试
make coverage      # 合约覆盖率
```

端到端测试在本地 anvil 链上完成全流程：部署、4 个验证节点押金注册、创建并审核悬赏、两个诚实矿工用 libtorrent 真实做种、一个矿工不做种、3 个验证节点承诺揭示（第 4 个始终沉默）、v2 下矿工从本地文件生成并提交链上存储证明、三个周期结算。诚实矿工每期拿钱并取回押金，不做种的矿工两期后被罚没，沉默的验证节点每期扣 10% 押金，揭示者分到协议费，链上报告哈希与公开报告一致，最后所有人提款后合约余额为零。v1、v2 两种种子各跑一遍。

## 网页

网站是纯静态文件，放到任何静态托管（Cloudflare Pages、Vercel、Nginx、IPFS 网关）都能用：

| 路径 | 是什么 |
|---|---|
| `/` | 落地页：讲清楚产品是什么，首屏的保种格读的是链上实时数据（读不到时显示示意图） |
| `/app.html` | dApp：挂悬赏、接单、验证节点、指数 |
| `/docs/` | 文档站：中英双语 13 页（入门、三种角色的指南、Nym 设置、原理、隐私、经济参数、合约、命令行、常见问题、术语表），带搜索 |
| `/whitepaper/` | 白皮书（中英，网页 + PDF），含量化安全分析 |
| `/network/` | 网络概况：浏览器直接读链上的悬赏、副本、结算和合约地址 |
| `/roadmap/`、`/security/`、`/changelog/`、`/brand/` | 路线图、安全状态与漏洞报告、更新日志、品牌资源 |
| `/terms/`、`/privacy-policy/` | 使用条款、隐私政策（草案） |
| `/llms.txt`、`/llms-full.txt` | 给 AI 读的站点说明和全文（[llmstxt.org](https://llmstxt.org) 格式） |
| `/robots.txt`、`/og.png`、`/favicon.svg`、`/404.html` | 爬虫、分享卡片、图标、404 页 |

文档原文在 `web/docs/en/*.md` 和 `web/docs/zh/*.md`，目录在 `web/docs/nav.json`；落地页等页面的源文件在 `site/`。改完后重新生成：

```bash
make site                                   # 生成页面、llms.txt、llms-full.txt、robots.txt
make site BASE_URL=https://seedstake.example  # 另外生成 sitemap.xml，分享链接用绝对地址
make pdf                                    # 另外重新生成白皮书 PDF（需要 Chrome）
```

部署合约并写好配置：

```bash
python deploy/deploy.py --rpc <RPC> --key-file admin.key --profile testnet   # 会写好 web/config.json
cd web && python3 -m http.server 8080
```

部署到测试网的完整步骤见 `deploy/README.md`。

想先看看有数据时的样子：起一个本地链，灌入演示数据（6 个模型悬赏、矿工、5 个验证节点、4 期结算记录），再打开页面。

```bash
anvil --port 8545 &
python tools/demo_chain.py --rpc http://127.0.0.1:8545 --site /tmp/seedstake-demo
cd /tmp/seedstake-demo && python3 -m http.server 8080
# 落地页 http://127.0.0.1:8080/   应用 http://127.0.0.1:8080/app.html   文档 http://127.0.0.1:8080/docs/
```

## 用法（命令行）

所有私钥只从 `--key-file` 或 `SEEDSTAKE_KEY` 读取，不在命令行明文出现。

```bash
cd py
export SEEDSTAKE_RPC=https://data-seed-prebsc-1-s1.bnbchain.org:8545   # BSC 测试网，按需替换

# 管理员：部署（不给 --token 会顺带部署 MockUSD）、授予审核员
python -m seedstake --key-file admin.key admin deploy
export SEEDSTAKE_HUB=0x...
python -m seedstake --key-file admin.key admin grant 0xCurator

# 赞助方：为一个种子挂悬赏（v2/混合种子会自动带上内容承诺），等审核员核对放行
python -m seedstake --key-file sponsor.key sponsor create model.torrent \
  --meta-uri https://example.org/model.torrent --replicas 5 --epochs 12 --budget 10000
python -m seedstake --key-file curator.key admin curate 1 --torrent model.torrent

# 按文件悬赏：只保种子里的一个文件；矿工接单时登记自己做种的种子
python -m seedstake --key-file sponsor.key sponsor create model.torrent --file model-00001-of-00004.safetensors \
  --meta-uri https://example.org/model.torrent --replicas 5 --epochs 12 --budget 3000
python -m seedstake --key-file miner.key miner join 2 --endpoint 203.0.113.7:6881 \
  --torrent-uri https://mirror.example.org/mirror.torrent

# 默认加密地址接单（链上只有承诺），之后常驻给每期委员会加密地址；全部经 Nym
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file miner.key miner seal --watch 300

# 矿工：看单、自测、占位、领钱
python -m seedstake miner jobs
python -m seedstake miner check 1 --endpoint 203.0.113.7:6881
python -m seedstake --key-file miner.key miner join 1 --endpoint 203.0.113.7:6881
python -m seedstake miner seed model.torrent --dir /data/models   # 可选：内置做种
python -m seedstake --key-file miner.key miner prove 1 --dir /data/models   # 每期一次，保护押金
python -m seedstake --key-file miner.key miner status
python -m seedstake --key-file miner.key miner claim

# 验证节点：押金注册，然后常驻运行（报告在 :8787/reports/<bounty>/<epoch>）
python -m seedstake --key-file verifier.key verifier register
python -m seedstake --key-file verifier.key verifier run

# 可用性指数
python -m seedstake index build catalog.json --out index-out/
```

## 当前状态与已知限制

- 这是原型，**未经审计，不要部署到主网或放入真实资金**。
- "别人能不能从你这下到"无法在链上证明，委员会诚实多数仍是信任假设；押金、随机抽取、承诺揭示只是让串通变贵。
- 委员会随机数来自区块哈希和 prevrandao，出块者可以影响；主网应换 VRF。
- 随机读计时抓不住部署在离 HF CDN 很近的机房里的转发者；存储证明只证明"此刻拿得出"，不证明长期存储。
- v2 块级抽查大幅提高"临时去 HF 现拉"的成本，但不能在数学上完全排除；v1 旧种子防作弊能力更弱。
- 同一悬赏的席位要求不同的 /24 网段，用多个机房的代理仍可能绕过。
- 部署脚本只在本地链上测过；开发环境连不上测试网 RPC，第一次在测试网运行时请留意输出。
- 是否构成 TRACE 法案意义上的"分发方"需要法律意见；悬赏需经审核员放行，只接受许可证允许再分发的模型。
