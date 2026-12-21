# 部署到测试网

以 BNB Smart Chain 测试网（chain id 97）为例；任何 EVM 测试网都一样，换 RPC 即可。

## 1. 准备

- 一个**只用于测试网**的管理员钱包，私钥写进 `admin.key`（`chmod 600`），不要和主网钱包混用。
- 去 BNB Chain 官方测试网水龙头领测试 BNB：<https://www.bnbchain.org/en/testnet-faucet>。部署和设参数大约要 0.05 tBNB。
- 3 个验证节点钱包（`secrets/verifier1.key` … `verifier3.key`），每个也要一点 tBNB 付 gas。
- 本地装好 Foundry、Python 3.11+、`pip install -r py/requirements.txt`。

## 2. 部署合约

```bash
make abi
python deploy/deploy.py --rpc https://data-seed-prebsc-1-s1.bnbchain.org:8545 \
  --key-file admin.key --profile testnet --name "BSC testnet"
```

脚本会：部署 MockUSD（自带水龙头）和 SeedstakeHub，设置测试网参数（1 小时一期、承诺/揭示各 10 分钟、验证节点押金 100），把管理员设为审核员，写出 `deploy/deployments/97.json` 和 `web/config.json`。

测试网参数可以在 `deploy/deploy.py` 的 `PROFILES` 里改。`--profile mainnet` 会要求传入真实稳定币地址；**外部审计完成前不要上主网**。

## 3. 验证节点

每个验证节点先领测试币再押金注册（也可以在网页"验证节点"页点"押金注册"）：

```bash
export SEEDSTAKE_RPC=... SEEDSTAKE_HUB=0x...
python -m seedstake --key-file secrets/verifier1.key verifier register
```

然后常驻运行。演示可以用 compose 在一台机器上起 3 个：

```bash
cd deploy && cp .env.example .env   # 填 RPC 和 HUB
docker compose up -d --build
```

正式环境请让三个节点分属不同运营方、不同云、不同地区，这正是委员会随机抽取和延迟检测有效的前提。

## 4. 网页

`web/` 是纯静态页面，`deploy.py` 已经写好 `web/config.json`。任意静态托管都可以：

```bash
cd web && python3 -m http.server 8080
```

compose 里的 `web` 服务会把可用性指数挂在 `/data/index.json`，"可用性指数"页会自动读取。

## 5. 跑通一轮（测试网）

1. 网页"挂悬赏"：上传一个 v2/混合 .torrent，填种子的公开下载地址，挂出。
2. 审核员：`python -m seedstake --key-file admin.key admin curate 1 --torrent model.torrent`
3. 矿工：做种后 `miner check` 自测，再在网页"矿工"页接单（或 `miner join`）；每期 `miner prove`。
4. 验证节点自动抽查、承诺、揭示、结算；大约 1 小时 20 分钟后能在网页上看到第一期结算结果。

## 已知限制

- 委员会随机数来自区块哈希和 prevrandao，测试网够用，主网要换 VRF。
- BSC 测试网的公共 RPC 有频率限制，验证节点多时建议用自己的 RPC。
- 这台开发环境的网络连不上测试网 RPC，所以部署脚本只在本地链上验证过（见 `py/tests/test_deploy.py`），第一次在测试网运行时请留意输出。
