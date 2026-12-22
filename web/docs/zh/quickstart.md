# 快速开始

选一条适合你的路。

## 一分钟私密地问一次模型

打开[试用页](../try/)，输入问题，按 **加密并发送**。第一次会由浏览器做一个几秒钟的工作量证明，换几张免费匿名券。不用钱包，不用账户。

命令行（先开着 [Nym SOCKS5 客户端](#/nym)）：

```bash
python -m seedstake --nym socks5h://127.0.0.1:1080 --rpc $RPC api trial --issuer $ISSUER --vault $VAULT --registry $REGISTRY
python -m seedstake --nym socks5h://127.0.0.1:1080 --rpc $RPC api ask "混淆网络能藏住什么？" \
  --model Qwen2.5-0.5B-Instruct --vault $VAULT --registry $REGISTRY
```

智能体接入见[给 AI 智能体用（MCP）](#/agents)。

## 5 分钟在本地跑保种演示

需要 Python 3.11+、[Foundry](https://book.getfoundry.sh/)（用其中的 `anvil`）和一个浏览器。

```bash
pip install -r py/requirements.txt
anvil --port 8545 &
python tools/demo_chain.py --rpc http://127.0.0.1:8545 --site /tmp/seedstake-demo
cd /tmp/seedstake-demo && python3 -m http.server 8080
```

打开 `http://127.0.0.1:8080/app.html`。演示链上有 6 个模型悬赏、加密和公开的席位、5 个验证节点，以及 4 期结算记录。可以把钱包连到 `http://127.0.0.1:8545`（链 ID 31337），也可以直接浏览。

## 在测试网上用

1. 在钱包里添加 BNB Smart Chain 测试网（链 ID 97）。
2. 去 [BNB Chain 水龙头](https://testnet.bnbchain.org/faucet-smart) 领测试 BNB。
3. 打开应用，点 **领测试币** 拿测试 USDT。
4. 浏览悬赏，挂一个悬赏，或者接一个席位。

测试网部署还没完成，部署后地址会列在 [合约](#/contracts) 里。

## 当矿工或验证节点

- 矿工：看 [矿工指南](#/miners)，从选单到提取收入。
- 验证节点：看 [验证节点指南](#/verifiers)，从押金注册到常驻运行。

想隐藏自己的网络地址，先启动 Nym SOCKS5 客户端，然后每条命令加上 `--nym socks5h://127.0.0.1:1080`。详见 [隐私](#/privacy)。

## 自己部署一套

```bash
python deploy/deploy.py --rpc <RPC> --key-file admin.key --profile testnet --relayer <中继地址>
```

这条命令会部署稳定币（仅测试网）、转发合约和主合约，设置测试网参数，授予审核员角色，并写出 `web/config.json`。之后用 `deploy/docker-compose.yml` 启动 3 个验证节点、中继、可用性指数和网站。完整步骤见 `deploy/README.md`。
