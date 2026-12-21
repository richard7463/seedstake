# 矿工指南

你保持模型文件在线做种，副本每通过一期就拿一期的 USDT。

## 需要什么

- 放得下模型的硬盘，和一台常开的机器。
- 一个外网能连上的 TCP 端口（或能做端口转发）。
- 上传至少 2 MB/s；存储要够快，随机读多出的延迟不超过 150 毫秒。
- 押金用的 USDT：押金是一期奖励的 2 倍，退出时全额退回。

## 一步步来

```bash
# 1. 找单
python -m seedstake miner jobs

# 2. 下好文件并做种（加密模式：不进 DHT、不报 tracker、不做端口映射）
python -m seedstake miner seed model.torrent --dir /data/models --sealed

# 3. 接单：先从外部自测，再交押金；默认加密地址
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file miner.key \
  miner join 3 --endpoint 203.0.113.7:6881

# 4. 常驻运行这两条
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file miner.key miner seal --watch 300
python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file miner.key miner prove 3 --dir /data/models

# 5. 提取收入，想退出时退出
python -m seedstake --key-file miner.key miner claim
python -m seedstake --key-file miner.key miner leave 3
```

- **`join`** 交押金前，先按验证节点的方式检查你一遍，`--skip-check` 可以跳过。按文件悬赏要加 `--torrent-uri`，填你实际做种的那个种子。
- **状态文件。** 加密接单会在发交易之前，把你的地址和随机盐写进 `~/.seedstake/miner-state.json`。一定要备份：丢了它，就没法证明你的席位承诺的是哪个地址。
- **`seal --watch 300`** 每抽出一届新委员会，就把你的地址加密发给他们。收不到地址的委员会成员只能判你失败。
- **`prove`** 提交本期存储证明（v2 悬赏）。不是必须的，但能保护你的押金不被不诚实的委员会罚掉。

也可以在网页里接单：浏览器生成承诺，并给你同样的状态文件下载。

## 哪些情况会判失败

- 连不上、拒绝传输、缺数据。
- 某块的证明和种子对不上。
- 随机读比网络本身能解释的慢 150 毫秒以上，看起来像在转发。
- 同一个悬赏里有两个席位在同一个 /24 网段：后来的那个判失败。
- 加密席位没给本期委员会发地址，或者发的地址和承诺对不上。

没有存储证明的失败满 2 次，押金被罚；有有效证明的失败满 3 次，你被清退，押金退回。

## 收入

每期收入 = `金额 ÷ (副本数 × 周期数) × 0.9`。例：10,000 USDT 的悬赏，5 份 × 12 期，每期付 150 USDT，押金约 333 USDT。详见 [经济参数](#/economics)。
