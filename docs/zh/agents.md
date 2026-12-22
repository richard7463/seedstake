# 给 AI 智能体用（MCP）

智能体发出的问题，几乎比它做的任何事都更能说明背后的人：在研究什么、准备交易什么、担心什么。就算内容加密了，
调用的时间、顺序和网络地址也能认出是谁在问。Seedstake 让智能体私密地使用开源模型：每个请求都经 Nym 混淆网络
发出，用匿名券付费，并加密给 BNB Chain 上登记的一个随机节点。

有两种接入方式。两种都要求先开着 Nym SOCKS5 客户端，否则拒绝运行（除非加 `--allow-clearnet`）。

## 1. MCP 服务（Claude、Cursor 等 MCP 客户端）

`seedstake api mcp` 通过标准输入输出说 Model Context Protocol，提供四个工具：

| 工具 | 作用 |
|---|---|
| `private_ask` | 私密地问开源模型；参数 `prompt`，可选 `system`、`model`、`max_tokens`。钱包没券且设置了 `--issuer` 时会自己领试用券。 |
| `token_balance` | 本地钱包还剩几张券。 |
| `get_trial_tokens` | 做一个小的工作量证明领几张免费券：不用钱包，不用身份。 |
| `list_private_nodes` | 某个模型下、公钥与链上哈希一致的节点。 |

Claude Desktop（`claude_desktop_config.json`），或其他同格式的客户端：

```json
{
  "mcpServers": {
    "seedstake": {
      "command": "python",
      "args": ["-m", "seedstake", "--nym", "socks5h://127.0.0.1:1080",
               "--rpc", "https://data-seed-prebsc-1-s1.bnbchain.org:8545",
               "api", "mcp", "--model", "Qwen2.5-0.5B-Instruct",
               "--vault", "0xfa13202a0e5912ed2E97aA808795509426c8cb9f",
               "--registry", "0x3A7E48175AAB78e1Bc003c51b96461328aB46C75",
               "--issuer", "https://你的签发服务"],
      "env": {"PYTHONPATH": "/path/to/seedstake/py"}
    }
  }
}
```

Claude Code：

```bash
claude mcp add seedstake -- python -m seedstake --nym socks5h://127.0.0.1:1080 --rpc $RPC \
  api mcp --model Qwen2.5-0.5B-Instruct --vault $VAULT --registry $REGISTRY --issuer $ISSUER
```

标准输出只写协议消息，日志写到标准错误。在 `api` 前面加 `--ledger agent-ledger.json` 可以记录每一条出站连接和它走的路线。

## 2. 兼容 OpenAI 的本地接口（LangChain、OpenAI SDK、n8n）

```bash
python -m seedstake --nym socks5h://127.0.0.1:1080 --rpc $RPC api proxy \
  --model Qwen2.5-0.5B-Instruct --vault $VAULT --registry $REGISTRY --port 8000
```

然后把任何 OpenAI 客户端指向 `http://127.0.0.1:8000/v1`：

```python
from langchain_openai import ChatOpenAI
llm = ChatOpenAI(base_url="http://127.0.0.1:8000/v1", api_key="unused", model="Qwen2.5-0.5B-Instruct")
print(llm.invoke("混淆网络能藏住哪些 TLS 藏不住的东西？").content)
```

n8n 里用 OpenAI Chat Model 节点，填自定义 base URL 即可。先用 `api trial --issuer ...` 或 `api buy` 拿券。

## 保护什么，不保护什么

- **保护：** 是谁在问。签发方、RPC 服务商和节点看到的是 Nym 出口，不是你的地址；券和你的购买或工作量证明对不上；每次请求换一个随机节点。
- **网络层不保护：** 回答的节点要读问题才能回答。不要把名字写进问题里。带证明的机密计算节点在路线图上；`ask` 和 `proxy` 的 `--require-tee` 已经可以只发给登记了证明的节点。
- **同一个长期运行的智能体连续提问的时间规律**，混淆网络会打散，但不能完全消除。

示例：`examples/mcp_config.json`、`examples/langchain_private.py`。
