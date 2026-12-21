# 赞助方指南

你希望某个模型一直下载得到。你锁定 USDT，矿工只有在副本通过每期检查时才拿钱。

## 要决定的事

| 设置 | 含义 | 建议 |
|---|---|---|
| 种子 | 模型的 `.torrent` 文件 | 尽量用 v2 或混合种子：支持按块抽查和存储证明 |
| 范围 | 整个种子，或其中一个文件 | 只保一个文件时，这个分片的所有镜像都算数 |
| 副本数 | 席位数，1–16 | 大模型先保 3–5 份 |
| 周期数和每期长度 | 保多久、分几期付钱 | 测试网一期 1 小时；主网默认 30 天 |
| 金额 | USDT 总额 | 平均分到每份副本的每一期 |
| 种子地址 | 验证节点从哪里下载 `.torrent` | 要长期可访问 |

## 钱怎么分

保种格里的每一格（一份副本保一期）值 `金额 ÷ (副本数 × 周期数)`。

- 通过的格子付给矿工，扣 10% 协议费；协议费的一半分给按时揭示的验证节点。
- 没通过或没人占的格子不付给任何人，这份钱留在悬赏里，最后退给你。
- 作弊矿工被罚的押金加进悬赏池。

## 挂悬赏

**在网页里：** 打开 **挂悬赏**，拖入 `.torrent`（只在你的浏览器里读取），选范围、副本数、周期数和金额，授权并挂出。打开 Nym 后你只需要签名，由中继代发交易。

**用命令行：**

```bash
python -m seedstake --key-file sponsor.key sponsor create model.torrent \
  --meta-uri https://example.org/model.torrent --replicas 5 --epochs 12 --budget 10000
# 只保一个文件
python -m seedstake --key-file sponsor.key sponsor create model.torrent \
  --file model-00001-of-00004.safetensors --meta-uri https://example.org/model.torrent --budget 3000
```

## 挂出之后

- **等审核：** 审核员确认许可证允许再分发。这之前可以全额撤回。
- **进行中：** 看保种格一格格填满。`sponsor topup <编号> <金额>` 给剩下的周期追加，给没人愿意保的模型加价。
- **已结束：** `sponsor withdraw <编号>` 取回没付出去的钱。
