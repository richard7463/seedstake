# HackQuest 提交清单（BNB Chain Privacy Hackathon · Nym 赛道）

截止：2027-01-15 23:59 UTC

## 四个链接

| 项目 | 链接 | 状态 |
|---|---|---|
| 代码仓库 | https://github.com/richard7463/seedstake | 已公开推送（`main` 分支；`gh-pages` 分支发布静态站） |
| 网站 | https://richard7463.github.io/seedstake/ | GitHub Pages 已上线；备用 http://43.133.140.70:8080 |
| 介绍产品的 X 帖 | 待发布，文案见下 | 未发布 |
| 视频 | https://raw.githubusercontent.com/richard7463/seedstake/main/media/demo.mp4 | 28 秒演示，已随仓库公开 |

## X 帖文案（可直接用）

**英文：**
> Seedstake keeps open AI models alive — and keeps the people behind them off the record. Stablecoin bounties pay only for copies that pass BitTorrent v2 Merkle checks. Miner addresses are sealed with ML-KEM-768 to each epoch's committee, and every control-plane request goes through @nymproject. Now with private download and private inference: blind-signed anonymous tokens, prompts sealed to a random node. Live on BSC testnet. #BNBChainPrivacyHackathon #Nym

**中文：**
> Seedstake 让开源大模型活下去，也让保住它们的人不被盯上。稳定币悬赏只为通过 BitTorrent v2 默克尔抽查的真实副本付款；矿工地址用 ML-KEM-768 只加密给当期委员会，所有控制面请求经 @nymproject 混淆网络。新增私密下载与私密调用：盲签匿名券付费，提示词加密后发给随机推理节点。已在 BSC 测试网跑通。#BNBChainPrivacyHackathon #Nym

## 群里确认的规则（2026-12-22 抓取）

- 一个项目/一人，但**一次提交可勾选多个赛道/合作方**；一个视频、一篇 X 帖即可。
- 截止统一为 **2027-01-15 23:59 UTC**。
- 允许基于已有项目，但必须写清楚本次新增部分。
- 所有提交至少 2 名 BNB 团队成员 + 对应赛道合作方审核；交互 demo 会在沙箱测试。
- 不要在群里贴 bot/外部频道邀请链接（已有人被封）。
- 详见 `../BNB_Privacy_Hackathon_Telegram_2026-12-22.md`。

## 提交前仍需确认

- [ ] 代码仓库公开可访问（README / MIT / 测试用例齐全）
- [ ] 视频上传到公开平台并把链接贴进 X 帖或提交表单
- [x] BscScan 5 个合约源码验证完成（Etherscan V2，全部 Verified）
- [x] 路由报告 `ROUTING_REPORT.md` 已用第三方 Nym 出口重跑：两行出口 IP 均为 `yes`，4 条延迟流量全部成功
- [x] CI workflow 已停用并清除失败记录（GitHub 账号计费锁定，非代码问题）
- [ ] Greenfield 测试网上传种子（需要 GNFD 测试币和 bucket 凭据）
