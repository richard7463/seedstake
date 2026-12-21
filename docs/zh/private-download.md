# 私密下载

谁在下载哪个模型，往往比谁在做种更敏感：它暴露了一家公司在微调什么、一个研究者在研究什么。普通 BitTorrent 客户端会把你的 IP 告诉每个 tracker、DHT 节点和种子群里的每个人；模型托管平台下载前还常常要你留姓名和邮箱。`seedstake get` 下载模型时，不让任何人知道你下的是哪个模型。

## 用法

```bash
# 某个悬赏的模型：自动取 .torrent 并对照链上核对，公开席位的矿工会加为下载来源
python -m seedstake --nym socks5h://127.0.0.1:1080 get 3 --dir ./models

# 任意 .torrent：本地文件或网址（https:// 或 BNB Greenfield 的 gnfd://）
python -m seedstake --nym socks5h://127.0.0.1:1080 get gnfd://seedstake/Qwen2.5-0.5B-Instruct.torrent --dir ./models
```

不加 `--nym` 时命令拒绝启动；加 `--allow-clearnet` 则改为公开下载。

## 隐私模式做了什么

| | |
|---|---|
| 查悬赏、取 `.torrent`、tracker 公告 | 经 Nym |
| 与每个节点的连接 | 经 Nym（`proxy_peer_connections`），做种方看到的是 Nym 出口 |
| DHT、本地发现、UPnP、NAT-PMP、uTP | 关闭：它们会绕过 SOCKS5 代理泄露 |
| UDP tracker | 丢弃：混淆网络的 SOCKS5 只走 TCP |
| 外部连入 | 不接受 |
| 客户端特征 | `anonymous_mode` 去掉可识别信息 |
| 数据完整性 | 每个分片都对照种子哈希校验；悬赏模型的种子本身还对照链上核对 |

Nym 客户端没开时什么都不会下载，不会改走直连。自动化测试检查了这一点。

## 速度

大文件走 5 跳混淆网络会很慢。在 NymVPN 快速模式里运行可以用一部分匿名性换速度。路由报告里列出了这条流量和它的延迟。

## 谁能看到什么

| 观察者 | 能看到 | 看不到 |
|---|---|---|
| tracker、节点、种子托管方 | 某个 Nym 出口在要这个模型 | 你的 IP |
| RPC 服务商 | 来自 Nym 出口的悬赏查询 | 你的 IP |
| 你的网络运营商 | 你在用 Nym | 你下了哪个模型 |
