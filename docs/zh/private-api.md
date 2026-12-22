# 私密调用

通过 API 使用开源模型，没人能把一次提问和你连起来。你问 AI 的东西（病情、法律问题、公司代码、交易思路）通常比你下载了哪个模型更敏感，而普通 API 服务商既知道你是谁，也知道你问了什么。

## 四层隐私

| 层 | 藏住什么 | 怎么做 |
|---|---|---|
| 网络 | 谁在问（你的 IP） | 每个请求都经 Nym，失败即关闭 |
| 付费 | 哪个钱包付了哪次调用 | 充值一次，之后花匿名券（盲签名） |
| 画像 | 哪些请求来自同一个人 | 没有账号；每次请求用新券和新回复密钥，随机发给一个节点 |
| 传输 | 途中的提示词和回答 | ML-KEM-768 + HKDF-SHA256 + AES-256-GCM 加密给选中的节点；不怕"先存下、将来解密" |

**藏不住的：** 回答的那个节点能看到那一次提问的明文。要连节点也看不到，需要带远程证明的机密计算硬件。节点可以登记证明哈希，`--require-tee` 只用这类节点；这是计划路线，不在当前版本里。

## 匿名券为什么匿名

1. 你往 `CreditVault` 存稳定币（网页通过中继完成，你的钱包不发交易）。
2. 客户端生成随机券号，**盲化**后请签发方签名。签发方核对你的充值后签名，看不到券号。
3. 客户端去盲。每张券都是对一个签发方从没见过的券号的有效签名。
4. 每次请求附一张券。节点验签、拒绝见过的券号，之后到链上兑现。合约用 modexp 预编译验证 RSA 签名，并把每个券号标记为已花。

签发方知道谁充了值、买了多少张券，但即使算力无限也分不清哪张券花在了哪里，因为盲化在信息论意义上是完美隐藏的。将来的量子计算机可以伪造旧密钥的券（所以密钥有效期很短），但没法把花掉的券和买券的人对上。

## 在浏览器里试

[现在就试](../try/)页面全部在浏览器里完成：做一个几秒钟的工作量证明，换 3 张匿名试用券（不用钱包、不用身份）；问题用 ML-KEM-768 加密给随机节点，经 Nym 的 mixFetch 发出，回答在本地解密。页面会显示每次请求各方看到了什么。在 `config.json` 里配置 `issuer`、`registry`、`vault` 和 `models` 即可。

节点在 `GET /v1/key` 公布自己的 ML-KEM 公钥，客户端对照链上登记的哈希核对，不需要扫描事件日志。

## 用法

```bash
export SEEDSTAKE_VAULT=0x… SEEDSTAKE_REGISTRY=0x…
N="--nym socks5h://127.0.0.1:1080"

python -m seedstake $N --key-file me.key api deposit 1                      # 充值 1 美元额度
python -m seedstake $N --key-file me.key api buy --issuer https://issuer.example --count 100
python -m seedstake $N api trial --issuer https://issuer.example                  # 或者：免费试用券，不用钱包
python -m seedstake $N api ask --model Qwen2.5-0.5B-Instruct "用一段话介绍 BNB Greenfield"

# 本机的 OpenAI 兼容接口：任何应用把地址指向 http://127.0.0.1:8000/v1 即可
python -m seedstake $N api proxy --model Qwen2.5-0.5B-Instruct
```

## 运行节点

```bash
# 接一个本地模型服务（例如 llama.cpp 的 OpenAI 兼容服务），并在链上登记
python -m seedstake $N --key-file node.key api register --model Qwen2.5-0.5B-Instruct --endpoint https://node.example
python -m seedstake $N --key-file node.key api node --model Qwen2.5-0.5B-Instruct \
  --backend http://127.0.0.1:8081/v1/chat/completions --host 0.0.0.0
```

节点在 `InferenceRegistry` 押 100 USDT，并公布 ML-KEM 公钥。默认每小时兑现一次券（`--redeem-every`）。因为混淆网络每次调用会多几秒，回答不做流式输出。

## 谁能看到什么

| 观察者 | 能看到 | 看不到 |
|---|---|---|
| 链上 | 各钱包的充值；各节点兑现的总额 | 哪笔充值付了哪次调用 |
| 签发方 | 谁充了值、买了多少张券 | 券花在哪里；提问内容 |
| Nym 出口、网关 | 密文 | 你的 IP 和内容 |
| 回答的节点 | 那一次的提问 | 是谁发的；你的其他提问 |

## 运行签发方

```bash
python -m seedstake --key-file admin.key api issuer-init --value 0.01 --days 30   # 在合约上登记一把密钥
python -m seedstake $N api issuer --host 0.0.0.0 --port 8791 \
  --trial-account 0x赞助账户 --trial-count 3 --trial-bits 22     # 可选：匿名试用，从赞助账户的充值里出
```

签发方只按账户记总数，从不保存盲化值或券号。
