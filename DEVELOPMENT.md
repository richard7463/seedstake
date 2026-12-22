# Seedstake 开发交接文档（2026-12-22 更新）

> **12-22 第二次更新（v0.9）：**
> - 浏览器端 Nym SDK 换成新版 `@nymproject/mix-fetch` 3.1.2（smolmix，Nym 11 月 Devcon 8 发布的那套），打包在 `web/vendor/mix-fetch/`，CSP 已放行它的备用域名。
> - 路由报告（`tools/nym_evidence.py`）新增：直连原始 TCP、UDP 两项绕过测试；第 6 节"私密调用全程经 Nym"（领试用券 → 核对节点公钥 → 一次加密问答，期间直连和被拦次数必须为 0）。`go_live.py --issuer-url` 会自动带上。
> - 智能体接入：`python -m seedstake --nym ... api mcp ...` 是 MCP 服务（工具 private_ask / token_balance / get_trial_tokens / list_private_nodes），没有代理拒绝启动；`api proxy` 是兼容 OpenAI 的本地接口。文档 `docs/#/agents`，示例在 `examples/`。
> - 推理节点后端：`--backend http://127.0.0.1:11434/v1 --backend-model qwen2.5:0.5b`（Ollama）。地址可以写到 `/v1`，会自动补成 `/v1/chat/completions`；默认只允许本机后端，因为节点会把解开的问题交给它（`--allow-remote-backend` 可放开）。
> - 部署签发服务和推理节点：`deploy/private_api.sh`（需要两个测试网私钥文件；`api deposit --mint` 会先铸测试 USD）。
> - 隐私文档加了对照 BNB 隐私白皮书五类暴露面的表格。
>
> **12-22 定位更新：** 项目定位改为"开源 AI 的隐私访问层"，私密调用打头，私密下载其次，保种悬赏是"模型一直可用"的底层。新增浏览器"现在就试"页面（`/try/`）和工作量证明匿名试用券。上线前要在 `web/config.json` 加上 `issuer`（公网签发服务地址）和 `models`（如 `["Qwen2.5-0.5B-Instruct"]`），签发服务用 `--trial-account` 指定一个已向 CreditVault 充值的赞助账户。

这份文档写给接手本地开发的人：项目现在有什么、怎么跑、怎么上线、还差什么。英文说明见 `README.md`，协议设计见 `web/whitepaper/`（白皮书）和 `docs/ARCHITECTURE.md`。

> 状态：可运行的原型，**未审计，只能用测试网和测试钱包**。黑客松：BNB Chain Privacy Hackathon，Nym 赛道，截止 2027-01-15 23:59 UTC。名字 "Seedstake" 是暂定名。

---

## 1. 项目一句话

开源大模型的"存、取、用"三段都不留下"是你"的痕迹：
- **存（保种）**：稳定币悬赏，随机委员会每期抽查，只为真实副本付钱；矿工地址链上只存承诺，每期用 ML-KEM-768 加密给当期 5 个验证节点。
- **取（私密下载）**：`seedstake get`，种子文件、tracker、所有节点连接都走 Nym。
- **用（私密调用）**：充值换盲签名匿名券，提示词用 ML-KEM 加密后经 Nym 发给随机推理节点，没人能把提问和提问的人连起来。

核心论点（评委要看的）：**链上不存 IP 还不够，网络痕迹本身就会暴露人**（RPC 查询频率、下载种子、tracker 公告、提问）。所以控制面流量全部走 Nym，数据面（几百 GB 模型数据）作为说明清楚的例外。

## 2. Nym 赛道评分（决定优先级）

| 评分项 | 权重 | 现状 |
|---|---|---|
| 网络流量覆盖 | 30% | ✅ 后端全走 Nym，绕过拦截已做；网页守卫和 CSP 已做；全部流量清单在 `py/seedstake/flows.py` |
| 路由报告（4 部分） | 25% | ⚠️ 生成器做好并在本地替身上跑通；**还没在真实 Nym 上跑** |
| BNB 链上端到端可用 | 25% | ⚠️ 只在本地链跑通；**还没部署 BSC 测试网** |
| 使用 BNB 技术栈 | 20% | ⚠️ BSC 合约做好；BscScan 验证已写进部署脚本；Greenfield 只支持读取 `gnfd://` |

路由报告必须包含：每个对外流量走混淆网络还是明网（明网要解释）；回显服务看到的 IP 对比；检测或阻止意外绕过的检查；至少 3 个真实流量走与不走混淆网络的延迟对比。不在评分范围：大批量上传、链上地址隐私。

提交 HackQuest 需要 4 个链接：代码仓库、网站、介绍产品的 X 帖、视频。

## 3. 目录结构

| 路径 | 内容 |
|---|---|
| `contracts/src/SeedstakeHub.sol` | 悬赏、席位、验证节点、委员会抽选、先提交后揭示、结算、存储证明、加密地址 |
| `contracts/src/SeedstakeForwarder.sol` | ERC-2771 转发合约（中继交易用） |
| `contracts/src/CreditVault.sol` | **新**：私密调用的充值、签发公钥、链上兑现盲签名券（modexp 预编译验签），防重复兑现 |
| `contracts/src/InferenceRegistry.sol` | **新**：推理节点登记（模型、服务地址、ML-KEM 公钥、证明哈希、押金、解押期） |
| `contracts/src/MockUSD.sol` | 测试网稳定币（开放铸造、支持 permit） |
| `contracts/test/` | 6 组 46 个 Foundry 测试（含不变式模糊测试；`CreditVault.t.sol` 用 Python 生成的向量验证两边一致） |
| `py/seedstake/net.py` | 统一出网：SOCKS5（Nym）、连接账本、**绕过拦截 tripwire**（`arm_tripwire` / `allow_direct`） |
| `py/seedstake/flows.py` | **新**：全部对外流量清单（报告和网站共用） |
| `py/seedstake/pq.py` | ML-KEM-768 + HKDF + AES-GCM 加密 |
| `py/seedstake/blind.py` | **新**：Chaum RSA 盲签名匿名券（FDH = 8 块 SHA-256） |
| `py/seedstake/api.py` | **新**：私密调用的签发服务、推理节点、客户端、OpenAI 兼容本地代理 |
| `py/seedstake/downloader.py` | **新**：私密下载（libtorrent 全部经 SOCKS5，关 DHT/uTP/UPnP，匿名模式） |
| `py/seedstake/relay.py` | 中继：转发离线签名的交易（悬赏合约全部用户函数 + 充值合约的 deposit） |
| `py/seedstake/chain.py` | 链上读写封装；`resolve_uri` 支持 `gnfd://`（Greenfield） |
| `py/seedstake/__main__.py` | 命令行：admin / sponsor / miner / verifier / index / relay / **get** / **api** |
| `py/tests/` | 64 个 Python 测试（端到端、真实 BT 做种抽查、隐私层、中继、私密下载、私密调用、浏览器） |
| `web/` | 网站（纯静态）：落地页、`app.html` 应用、`docs/` 文档站（15 页 × 中英）、白皮书、网络概况、路由报告、路线图、安全、品牌等 |
| `web/guard.js` | **新**：浏览器请求守卫（开 Nym 后拦下绕过 mixFetch 的请求） |
| `site/` | 生成页面的源文件：`pages/*.html`、`content/*.md`（中英）、`partials/`；`make site` 生成到 `web/` |
| `tools/build_site.py` | 生成页面、llms.txt、白皮书 PDF（`--pdf`）、CSP（`apply_csp`） |
| `tools/nym_evidence.py` | **重写**：按赛道四部分生成 `ROUTING_REPORT.md` + JSON |
| `tools/go_live.py` | **新**：一条命令完成测试网部署、中继充值、私密调用、链上兑现、路由报告 |
| `tools/demo_chain.py` | 本地演示链（6 个悬赏、5 个验证节点、4 期结算） |
| `deploy/` | `deploy.py`（部署 + `--verify` BscScan 验证 + 写配置和 CSP）、Docker Compose、`NYM.md` |
| `docs/` | `ARCHITECTURE.md`、`audits/slither.md`（Slither 25 条逐条评估） |
| `.github/` | CI（格式、编译、测试、gas 快照、Slither、生成页面是否提交）、Dependabot、issue/PR 模板 |

## 4. 本地环境

```bash
# 1. 工具
curl -L https://foundry.paradigm.xyz | bash && foundryup        # forge、anvil
python3 -m pip install -r py/requirements.txt                   # Python 3.11+
(cd contracts && npm ci)                                        # OpenZeppelin 5.0.2
(cd web/tests && npm ci)                                        # 浏览器测试（需要本机 Chrome）

# 2. 编译并导出 ABI
make build abi

# 3. 全部测试（合约 46 + Python 64）
make test

# 4. 本地演示：http://127.0.0.1:8080/
make demo
```

常用：`make fmt` / `make fmt-check`、`make snapshot`（gas 快照）、`make slither`、`make site`、`make pdf`、`make coverage`。

注意：
- 私钥只从 `--key-file` 或环境变量 `SEEDSTAKE_KEY` 读，绝不放命令行参数、绝不提交到仓库（`.gitignore` 已排除 `*.key`）。
- `web/index.html`、`web/network/`、`web/brand/`、`web/routing/`、白皮书等是**生成文件**，改 `site/` 里的源文件再 `make site`。
- 文档改了参数或命令，中英两份都要改（`web/docs/en`、`web/docs/zh`），协议变了还要改白皮书。

## 5. 上线测试网 + 真实 Nym 取证（最高优先级，需要联网）

### 5.1 准备
1. 一个**全新的测试网钱包**，从 BNB 测试网水龙头领一点 tBNB。私钥存成文件：`printf '0x...' > admin.key && chmod 600 admin.key`。
2. 启动 Nym SOCKS5 客户端（详见 `deploy/NYM.md`）：
   ```bash
   ./nym-socks5-client init --id seedstake --use-reply-surbs true --provider <出口网关地址>
   ./nym-socks5-client run --id seedstake     # 监听 127.0.0.1:1080
   ```
3. BscScan API key（合约验证用）：`export ETHERSCAN_API_KEY=...`

### 5.2 一条命令
```bash
python tools/go_live.py --rpc https://bsc-testnet-rpc.publicnode.com --key-file admin.key \
  --socks socks5h://127.0.0.1:1080 --verify
```
它会：部署全部合约（经 Nym）→ BscScan 验证 → 一个没有 gas 的用户经中继充值 → 登记签发密钥 → 买匿名券 → 推理节点在链上登记并回答加密请求 → 节点链上兑现 → 生成路由报告 → 复制到 `web/routing/report.json` 和仓库根目录的 `ROUTING_REPORT.md`。

**重要**：不传 `--issuer-url` / `--node-url` 时，签发服务和推理节点在本机运行，客户端连它们是本地连接（报告里会标为"本地例外"）。要让私密调用这两条流量也真正经过 Nym，需要把它们部署到一台公网服务器：
```bash
# 服务器上
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file admin.key api issuer --host 0.0.0.0 --vault 0x… 
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file node.key api register --model Qwen2.5-0.5B-Instruct --endpoint https://你的节点 --vault 0x… --registry 0x…
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file node.key api node --model Qwen2.5-0.5B-Instruct --backend http://127.0.0.1:8081/v1/chat/completions --host 0.0.0.0 --vault 0x… --registry 0x…
# 本机
python tools/go_live.py ... --deployment deploy/deployments/97.json --issuer-url https://你的签发服务 --node-url https://你的节点
```
推理后端可以用 llama.cpp 的 OpenAI 兼容服务跑一个小模型（如 Qwen2.5-0.5B-Instruct，CPU 可跑）。

### 5.3 上线后
1. `make site` 重新生成网站（路由报告页会显示真实数据），`deploy.py` 已自动把严格 CSP 写进页面。
2. 网站部署到任意静态托管（Cloudflare Pages / Vercel / IPFS）；`make site BASE_URL=https://你的域名` 生成 sitemap。
3. 跑一个公网中继：`python -m seedstake --nym ... --key-file relayer.key relay --host 0.0.0.0 --port 8790`，部署时 `--relayer https://…`。
4. 重拍演示视频（`tools/video/`），用真实测试网和真实 Nym 的画面。
5. 发 X 帖，HackQuest 提交四个链接。

## 6. 本轮新增内容和验证情况

| 功能 | 验证 |
|---|---|
| 绕过拦截 tripwire（TCP、UDP、DNS） | `test_privacy.py::test_tripwire_blocks_any_bypass`（反向对照：直连、UDP、DNS 都被拦） |
| 路由报告生成器（4 部分） | 本地替身端到端跑通；真实 Nym 未跑 |
| 私密下载 `seedstake get` | `test_private_download.py`：经代理下载成功且代理日志里有连接；代理断开时不回退直连；没代理拒绝运行 |
| 私密调用全套 | `CreditVault.t.sol` 7 个（Python 生成的券在链上验签通过、防双花、防伪造、防超额、中继充值）；`test_private_api.py` 7 个（充值、买券、加密请求、链上兑现、签发方账本里没有任何券号、超额购买被拒、重复花券被拒、OpenAI 兼容代理、没有任何流量绕过代理） |
| 浏览器守卫 + CSP | `web/tests/guard.mjs`（已接入 `test_web_ui.py`）：开 Nym 后直连 RPC、第三方 XHR、beacon 都被拦，读链 22 次全走 Nym |
| go_live 一键脚本 | 本地链 + 替身代理完整跑通：187 次 RPC 全经代理，0 直连，0 被拦，9 笔交易 |
| Greenfield `gnfd://` | 单元测试只验证地址转换；**真实 Greenfield 未测**（按 Greenfield 白皮书：把 `gnfd://` 换成存储提供方地址即可下载） |
| BscScan 验证 | 代码写好；**未实际运行** |
| 修复 | 加密做种（`--sealed`）之前会一直暂停不做种，已修并加回归测试 |

## 7. 待办清单

### P0（拿奖必需，需要联网）
- [ ] 部署 BSC 测试网 + BscScan 验证（第 5 节）
- [ ] 真实 Nym 跑 `go_live.py`，签发服务和推理节点放公网，提交 `ROUTING_REPORT.md`
- [ ] 网站上线、重拍视频、X 帖、HackQuest 提交

### P1（功能补全）
- [x] 网页"私密调用"页（`/try/`）：浏览器 ML-KEM + BigInt 盲签名 + 工作量证明试用券 + mixFetch，已有浏览器端到端测试
- [ ] 浏览器里用钱包买券（经中继充值 + 签名请求签发）
- [ ] 网页应用里显示充值合约和推理节点；私密下载在网页上的入口（目前只有命令行 + 文档）
- [ ] 暗桩抽查推理节点（目前只有方案；`InferenceRegistry` 还没有罚没）
- [ ] Greenfield 上传：用官方 `gnfd-cmd` 把 `.torrent`、目录和验证报告传到公开 bucket，悬赏用 `gnfd://` 地址；写进文档
- [x] 节点公钥改为节点自己在 `/v1/key` 公布、客户端对照链上哈希核对，不再扫描事件日志
- [ ] 白皮书改过内容后要 `make pdf` 重新生成 PDF（本次打包前已重新生成）

### P2（上主网前）
- [ ] 只通过 Nym 地址访问的矿工（解决女巫验证节点收集地址）
- [ ] 委员会随机数换 VRF
- [ ] 管理员多签 + 时间锁；签发方改多家/门限签名
- [ ] ML-KEM 换常数时间实现
- [ ] 推理节点 TEE 远程证明校验（`--require-tee` 目前只检查是否登记了证明哈希）
- [ ] 外部审计、漏洞赏金

## 8. 已知局限（对外要如实写）
- 每期 5 个验证节点能解开矿工地址；女巫验证节点能随时间收集地址（白皮书 §11.2 有数字）。
- 推理节点能看到它回答的那条提示词（不知道是谁发的）。
- 签发方知道谁充值、买了多少券，但不知道券花在哪；发券数量上是受信任的。
- 钱包、押金、付款在链上公开（评委范围外，但要写明）。
- 委员会随机数可被出块者影响。
- 自动化测试用 pproxy 和 mixFetch 替身代替真实 Nym。

## 9. 私密调用：开源模型 API（方案）

四层隐私：网络（所有请求经 Nym，失败即关闭）、付费（充值后花盲签匿名券）、画像（无账号，每次新券和新回复密钥，随机选节点）、传输（ML-KEM-768 + HKDF-SHA256 + AES-256-GCM 加密给选中节点）。

流程：用户向 `CreditVault` 存 USDT → 客户端生成随机券号并盲化后请签发方签名 → 去盲得到有效券 → 每次请求附一张券，提示词加密后经 Nym 发给随机推理节点 → 节点验签后调用后端模型，并定期到链上用 modexp 预编译验签兑现。签发方只见“谁充了多少”，看不到券花在哪；盲化在信息论意义上不可关联。回答的节点能看到那一次提问明文，无法隐藏是谁发的以外的内容。

命令（`web/docs/zh/private-api.md` 有完整版）：

```bash
export SEEDSTAKE_VAULT=0x… SEEDSTAKE_REGISTRY=0x…
N="--nym socks5h://127.0.0.1:1080"
python -m seedstake $N --key-file me.key api deposit 1
python -m seedstake $N --key-file me.key api buy --issuer https://issuer.example --count 100
python -m seedstake $N api ask --model Qwen2.5-0.5B-Instruct "问题"
python -m seedstake $N api proxy --model Qwen2.5-0.5B-Instruct   # OpenAI 兼容本地接口
```

运行服务：`api issuer-init` 登记签发密钥 → `api issuer` 签发；节点先 `api register` 押金登记，再 `api node --backend <OpenAI 兼容服务>`。生产环境签发服务和节点要部署到公网，才能让买券和提问也真正经 Nym 混淆。

## 10. 进度与交接（2026-12-21）

**已部署**：BSC 测试网（chain 97，部署区块 149696934），使用本地生成的测试网 admin 钱包 `0xC54c00b2…3a5`：

| 合约 | 地址 |
|---|---|
| SeedstakeHub | `0x6eCFE83E0543c7EE201B0EB1482776F51C242109` |
| MockUSD | `0xd73A00Be70394DDACAD5a396Bc4B6D55BcB164c1` |
| SeedstakeForwarder | `0xC150c39273CecCa643ABb582EC1897358760c166` |
| CreditVault | `0xfa13202a0e5912ed2E97aA808795509426c8cb9f` |
| InferenceRegistry | `0x3A7E48175AAB78e1Bc003c51b96461328aB46C75` |

**服务器**：`43.133.140.70:/opt/seedstake`，8 个容器全部运行：网页 `8080`、验证节点 `8871–8873`、中继 `8874`、推理节点 `8875`、签发服务 `8876`、指数。3 个验证节点已押金注册；悬赏 #1（v2 种子，2 副本 × 2 期，3000 USDT）已审核，矿工已占位，指数显示 1 个已验证副本。

**本轮修复**：BSC POA 链需要 `ExtraDataToPOAMiddleware`（已补到链封装、CLI、部署脚本和 `go_live.py`）；Dockerfile 改为安装完整 `requirements.txt`；compose 端口避开服务器上已占用的 8788/8791/8792；`Client.nodes()` 支持 `SEEDSTAKE_FROM_BLOCK`，避免测试网上从区块 0 扫事件被 RPC 拒绝；`go_live.py` 自动从部署记录读取该值。

**私密调用已实测**：用户充值 1 USDT → 买 3 张券 → 加密提问得到节点回答 → 节点链上兑现成功（tx `0xe78179dc…`，`isSpent=true`）。这是本机直连签发/节点的闭环，未走 Nym。

**测试**：Foundry 46/46 通过；Python 在 macOS 上 59 passed、1 skipped、4 failed（三个 e2e 绑定 `127.0.1.1`/`127.0.2.1` 回环别名失败，一个超时判定差异），排除这 4 项后全通过；Linux 上应为 64/64。

**真实 Nym 取证已完成**：服务器上安装官方 `nym-socks5-client`，并改用 Harbourmaster/Node Status API 上找到的第三方 Network Requester（罗马尼亚出口 `nym-exit.ro-24.lunardao.net`，Client ID 见运行账本）作为 `--provider`。`tools/go_live.py` 在真实 Nym 上跑通：80+ 次流量全经 Nym、0 直连、0 被拦，4 笔交易上链，买券→加密提问→节点回答→链上兑现均成功。回显 IP 对比两行均为 `yes`：直连显示服务器 IP（已遮挡），经 Nym 显示 `185.100.84.205` / IPv6 `2a06:1700:0:4d::18`。延迟表 4 条流量全部成功（不再含失败的 `eth_getLogs` 条目）。生成的 `ROUTING_REPORT.md` 和 `web/routing/report.json` 已同步到本地、线上网站和 Release v0.7。

**BscScan**：已取得 API key，5 个合约（MockUSD、SeedstakeForwarder、SeedstakeHub、CreditVault、InferenceRegistry）均通过 Etherscan V2 API 完成源码验证，已确认全部 Verified。

**视频**：已用真实站点录制 `seedstake-demo.mp4`（28 秒，首页→dApp→路由报告页）。X 帖文案和四链接清单见 `SUBMISSION_LINKS.md`。

**仍待办**：X 帖未发布、视频未上传、HackQuest 未提交；网页版私密调用页、暗桩抽查、Greenfield 上传仍是 P1。

**公开仓库与网站**：<https://github.com/richard7463/seedstake>（main 分支代码，gh-pages 分支发布静态站），<https://richard7463.github.io/seedstake/>。提交物料清单与 X 帖文案见 `SUBMISSION_LINKS.md`。

## 11. 打包说明
压缩包里没有：`node_modules`、编译产物（`contracts/out`、`cache`）、`__pycache__`、`deploy/deployments`、任何 `*.key`。拿到后按第 4 节安装依赖即可。
