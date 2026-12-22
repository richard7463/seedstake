# For AI agents (MCP)

An agent's questions say more about the person behind it than almost anything else it does: what they are
researching, what they are about to trade, what they are worried about. Even when the content is encrypted, the
timing, the sequence of calls and the network address identify who is asking. Seedstake gives an agent private
access to open models: every request goes through the Nym mixnet, is paid with an anonymous token and is
encrypted to a randomly chosen node registered on BNB Chain.

There are two ways in. Both refuse to run without a Nym SOCKS5 client unless you pass `--allow-clearnet`.

## 1. MCP server (Claude, Cursor and other MCP clients)

`seedstake api mcp` speaks the Model Context Protocol over stdio and exposes four tools:

| Tool | What it does |
|---|---|
| `private_ask` | Ask an open model a question privately; takes `prompt`, optional `system`, `model`, `max_tokens`. Fetches free trial tokens by itself when the wallet is empty and `--issuer` is set. |
| `token_balance` | Tokens left in the local wallet. |
| `get_trial_tokens` | A few free tokens for a small proof of work: no wallet, no identity. |
| `list_private_nodes` | Nodes for a model whose encryption key matches the on-chain hash. |

Claude Desktop (`claude_desktop_config.json`) or any client that takes the same format:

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
               "--issuer", "https://YOUR-ISSUER"],
      "env": {"PYTHONPATH": "/path/to/seedstake/py"}
    }
  }
}
```

Claude Code:

```bash
claude mcp add seedstake -- python -m seedstake --nym socks5h://127.0.0.1:1080 --rpc $RPC \
  api mcp --model Qwen2.5-0.5B-Instruct --vault $VAULT --registry $REGISTRY --issuer $ISSUER
```

The server writes protocol messages only to stdout; logs go to stderr. Pass `--ledger agent-ledger.json` before
`api` to record every outbound connection and its route.

## 2. OpenAI-compatible local endpoint (LangChain, the OpenAI SDK, n8n)

```bash
python -m seedstake --nym socks5h://127.0.0.1:1080 --rpc $RPC api proxy \
  --model Qwen2.5-0.5B-Instruct --vault $VAULT --registry $REGISTRY --port 8000
```

Then point any OpenAI client at `http://127.0.0.1:8000/v1`:

```python
from langchain_openai import ChatOpenAI
llm = ChatOpenAI(base_url="http://127.0.0.1:8000/v1", api_key="unused", model="Qwen2.5-0.5B-Instruct")
print(llm.invoke("What does a mixnet hide that TLS does not?").content)
```

In n8n, use the OpenAI Chat Model node with a custom base URL. Get tokens first with `api trial --issuer ...` or
`api buy`.

## What this protects, and what it does not

- **Protected:** who is asking. The issuer, the RPC provider and the node see a Nym exit, not your address; the
  token cannot be linked to your purchase or proof of work; each request goes to a freshly chosen node.
- **Not protected by the network:** the answering node reads the question in order to answer it. Do not put your
  name in the prompt. Attested (confidential-computing) nodes are on the roadmap; `--require-tee` on `ask` and
  `proxy` already restricts requests to nodes that registered an attestation.
- **Timing across many questions** from one long-running agent is blurred by the mixnet, not removed.

Examples: `examples/mcp_config.json`, `examples/langchain_private.py`.
