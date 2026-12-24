# HackQuest 提交清单（BNB Chain Privacy Hackathon · Nym 赛道）

截止：2027-01-15 23:59 UTC

## 四个链接

| 项目 | 链接 | 状态 |
|---|---|---|
| 代码仓库 | https://github.com/richard7463/seedstake | 已公开推送（`main` 分支；`gh-pages` 分支发布静态站） |
| 网站 | https://richard7463.github.io/seedstake/ | GitHub Pages 已上线；备用 http://43.133.140.70:8080 |
| 介绍产品的 X 帖 | https://x.com/Richard_buildai/status/2135971032888676830 | 已发布 |
| 视频 | https://raw.githubusercontent.com/richard7463/seedstake/main/media/demo.mp4 | 72.7 秒（真实 Nym + Ollama + 路由报告第 6 节），已随仓库公开 |

## X 帖文案（可直接用）

**英文：**
> Use open AI. Leave no trace of you.
>
> Seedstake is the private access layer for open AI on BNB Chain. Ask an open model from the browser, the CLI or your agent (MCP server included): requests go through @nymproject's mixnet via the new smolmix SDK, are paid with blind-signed anonymous tokens and sealed with post-quantum ML-KEM to a random node. Your agent's cognitive fingerprint stays yours. Routing report and try-it page below, no wallet needed. #BNBChainPrivacyHackathon #Nym

**中文：**
> 用开源 AI，不留下"是你"的痕迹。
>
> Seedstake 是 BNB Chain 上开源 AI 的隐私访问层。在浏览器、命令行或你的智能体里（自带 MCP 服务）问开源模型：请求经 @nymproject 混淆网络（新版 smolmix SDK）发出，用盲签名匿名券付费，问题用抗量子 ML-KEM 加密后发给随机节点。智能体的"认知指纹"只属于你。路由报告和试用页见链接，不用钱包。#BNBChainPrivacyHackathon #Nym

## 之前已有 vs 本次黑客松新做（群里管理员要求写清楚）

黑客松 2026-12-15 开始。为保守起见，v0.3 及以前全部算作已有工作，即使其中一部分可能落在比赛期间。

- **之前（v0.1–v0.3）：没有任何隐私功能的保种悬赏 MVP。** 悬赏合约、验证委员会、BT v2 抽查、矿工和验证节点命令行、发悬赏的网页。
- **本次新做（v0.4–v0.9）：所有隐私相关和所有 Nym 相关的东西。** 私密调用（两个新合约、匿名券签发、试用券、节点、客户端、兼容 OpenAI 的接口、MCP 服务、浏览器试用页）、私密下载、全链路 Nym（命令行拦截直连，浏览器用 mix-fetch 3 + CSP）、矿工地址加密、中继代发交易、路由报告和真实 Nym 运行、5 个合约部署验证、网站文档白皮书视频。

英文版放在 README 的 "What existed before, and what is new in this hackathon" 一节，HackQuest 描述里可以直接引用。

## HackQuest 项目描述（英文，可直接贴）

Seedstake is the private access layer for open AI on BNB Chain. Using open models leaves three trails: who asked what, who downloads which model, and who keeps which model from which IP. Seedstake cuts the link between each of them and the person behind it.

- **Private inference:** an OpenAI-compatible API, a browser try page and an MCP server for agents. Every request goes through the Nym mixnet (mix-fetch 3 / smolmix in the browser, the Nym SOCKS5 client elsewhere, with a tripwire that refuses any direct connection), is paid with blind-signed anonymous tokens (free trial tokens by proof of work) and is sealed with ML-KEM-768 to a random node registered on BSC.
- **Private download** of model torrents, and **paid seeding** that keeps models available, with miners' addresses sealed to each epoch's verifiers.
- **Evidence:** a routing report with every flow and its route, exit IPs with and without Nym, five bypass attempts (direct HTTP, local DNS, raw TCP, UDP, proxy down), latency with and without the mixnet, transactions relayed through Nym, and a private question answered end to end with zero direct connections.
- **New in this hackathon:** all privacy and Nym work (v0.4–v0.9); the seeding-bounty MVP (v0.1–v0.3) existed before. Details in the README.
- **On BNB Chain:** five verified contracts on BSC testnet (bounties, credit vault, inference registry, forwarder, token). Mapped against the five exposure areas of BNB Chain's privacy whitepaper in the docs.

## 群里管理员的规则（12-22 抓取）

- 一人一个项目，但一次提交可以勾选多个赛道。我们只勾 **Nym**：别的赛道要求集成对方的技术（Zama、AnomaPay、Privacy Pools、Hinkal 等），我们没有集成，硬勾会被合作方评委直接否掉。
- 一个视频、一篇 X 帖就够；截止 2027-01-15 23:59 UTC；部署在测试网更好。
- 每个提交至少 2 名 BNB 团队成员加赛道合作方审核，交互式 demo 会在沙箱里测：沙箱可能连不上 Nym 的 WebSocket，所以"现在就试"保留了带醒目警告的直连模式，视频和路由报告里要有真实 Nym 运行的画面。
- 提交物料和群里都不要贴 bot 或外部频道邀请链接（已有人因此被封）。

## 提交前仍需确认

- [x] 代码仓库公开可访问（README / MIT / 测试用例齐全）
- [x] 视频已公开并作为 Release 附件 / raw 链接
- [x] BscScan 5 个合约源码验证完成（Etherscan V2，全部 Verified）
- [x] 路由报告 `ROUTING_REPORT.md` 已用第三方 Nym 出口重跑：两行出口 IP 均为 `yes`，第 6 节私密调用全程经 Nym PASS
- [x] CI workflow 已停用并清除失败记录（GitHub 账号计费锁定，非代码问题）
- [x] 已在服务器跑 `deploy/private_api.sh`，Ollama Qwen2.5-0.5B 真实模型 + HTTPS 反代，issuer/models/inferenceOrigins 已写入 config.json
- [x] 已重跑 `go_live.py`，路由报告第 6 节 PASS（30 次全经 Nym / 0 直连）
- [ ] Greenfield 测试网上传种子（需要 GNFD 测试币和 bucket 凭据）

## 提交状态（2026-12-24）

- [x] X 帖已发布：https://x.com/Richard_buildai/status/2135971032888676830
- [x] HackQuest 已注册并提交（Seedstake，Nym 赛道，四个链接齐全）
- [ ] 可选后续：Greenfield 测试网上传种子
