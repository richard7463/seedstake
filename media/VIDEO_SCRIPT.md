# 新版演示视频：脚本和分镜（约 90 秒，英文旁白）

目标：评委 90 秒内看懂三件事。① 这是真产品，浏览器和智能体都能用；② 全程走 Nym，有证据；③ 在 BNB Chain 上跑通。

## 录制前准备

- 节点后端用真实小模型（Ollama + Qwen2.5-0.5B），不要用 echo。
- 浏览器开 1920×1080，缩放 100%，用无痕窗口（没有插件、没有书签栏）。
- 终端字号调大（18pt 以上），提示符改短，清空历史。**画面里不能出现私钥文件内容、助记词和你自己的 IP。**
- 先跑一遍 `tools/go_live.py --issuer-url ...`，让路由页有第 6 节 PASS。
- 物料里不出现任何 Telegram bot 或外部频道链接（群规）。
- 录屏 30fps；每个镜头单独录，最后剪辑。旁白可以用 TTS，语速要慢。

## 分镜

| 时间 | 画面 | 英文旁白 | 字幕或标注 |
|---|---|---|---|
| 0:00–0:07 | 深色底，两行大字依次出现 | Every question you ask an AI says something about you. Encryption hides the words. It doesn't hide who asked. | — |
| 0:07–0:15 | 首页的访问日志：先是直连，红色的 IP、券号、付款地址一共 7 条；点 “Through Nym”，黑条一条条盖上去，计数从 7 变成 0 | Seedstake is the private access layer for open AI, on BNB Chain and the Nym mixnet. Send the same question through it, and nothing on the path points back to you. | 计数 7 → 0 |
| 0:13–0:38 | **真实演示**：打开 /try/。状态先是 “Connecting to Nym…”，变成 “Nym connected”。输入一个敏感但无害的问题，点 Seal and send。状态依次显示：领免费匿名券（工作量证明）→ 经 Nym 发送 → 收到回答。 | No wallet, no account. My browser joins the Nym mixnet, solves a small proof of work for anonymous tokens, and seals the question with post-quantum ML-KEM to one random node registered on BNB Chain. | 角标“Live, BSC testnet + Nym mainnet” |
| 0:38–0:46 | 往下滚到 “Who saw what, for this request” 表和技术细节（节点地址、密文大小、路线 Nym） | The issuer signed a blinded serial it can never recognise. The RPC and the node saw a Nym exit. The node read the question, not who asked. | 高亮 “Did not see” 一列 |
| 0:46–0:58 | 智能体：Claude Desktop（或 Claude Code）里调用 seedstake MCP 的 private_ask 工具，拿到回答。切到终端，显示 ledger 汇总：via Nym N / direct 0 / blocked 0 | Agents get the same through an MCP server. It refuses to start without Nym, and a tripwire blocks any connection that tries to go around it. | “MCP · private_ask”；“direct 0” |
| 0:58–1:12 | 路由页 /routing/：出口 IP 两列不同 → 绕过检测全是 CAUGHT/PASS → 延迟对比表 → 第 6 节 “Private inference, end to end through Nym: PASS” | Every claim is in a public routing report: different exit IPs, five bypass attempts stopped, latency with and without the mixnet, and a private question answered with zero direct connections. | 依次高亮 |
| 1:12–1:20 | BscScan 上已验证的合约（CreditVault、InferenceRegistry 等），快速切换 | Five verified contracts on BSC testnet: anonymous credit, node registry, bounties that keep open models available. | 合约名 |
| 1:20–1:30 | 首页主标题，下方显示网址和 GitHub | Use open AI. Leave no trace of you. | 网站、仓库地址 |

## 不要说的话（会被合作方评委抓住）

- 不说“节点也看不到问题”。要说 the node reads the question, not who asked。
- 不说“完全匿名”或“无法追踪”。要说 nobody on the path can tie it to you。
- 不说已上主网，不说有真实用户。

## 剪辑

- 总长控制在 90 秒左右，不超过 2 分钟（一个视频就够）。
- 每个镜头导出成同样的分辨率和帧率再拼接，旁白最后统一配。
- 封面帧用首页首屏截图。
