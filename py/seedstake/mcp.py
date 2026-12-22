"""Private inference as tools for AI agents: a Model Context Protocol server over stdio.

An agent (Claude Desktop, Claude Code, Cursor, an n8n or LangChain MCP client, ...) starts this process and calls
its tools. Every request the tools make goes out through the Nym SOCKS5 client with the tripwire armed, is paid
with a blind-signed anonymous token and is sealed with ML-KEM-768 to a random node, so neither the issuer, the RPC
provider nor the node can tie the agent's questions to the machine or the person running it.

    python -m seedstake --nym socks5h://127.0.0.1:1080 --rpc https://... api mcp \\
        --vault 0x... --registry 0x... --model Qwen2.5-0.5B-Instruct --issuer https://issuer.example

stdout carries only protocol messages (newline-delimited JSON-RPC 2.0); everything else goes to stderr.
"""

from __future__ import annotations

import json
import sys
import traceback

from . import net

PROTOCOL = "2025-06-18"
VERSION = "0.9.0"

TOOLS = [
    {"name": "private_ask",
     "description": "Ask an open-weight model a question privately. The request goes through the Nym mixnet, is paid "
                    "with one anonymous token and is end-to-end encrypted to a randomly chosen inference node; nobody "
                    "on the way can link it to you. Use it for anything you would not want logged against your identity.",
     "inputSchema": {"type": "object", "required": ["prompt"], "properties": {
         "prompt": {"type": "string", "description": "the question or task"},
         "system": {"type": "string", "description": "optional system instruction"},
         "model": {"type": "string", "description": "model name; defaults to the server's --model"},
         "max_tokens": {"type": "integer", "minimum": 1, "maximum": 8192}}}},
    {"name": "token_balance",
     "description": "How many anonymous inference tokens are left in the local wallet.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "get_trial_tokens",
     "description": "Get a few free anonymous tokens from the issuer by solving a small proof of work (no wallet, no "
                    "identity). Takes a few seconds.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "list_private_nodes",
     "description": "Inference nodes registered on BNB Chain for a model whose encryption key matches the on-chain hash.",
     "inputSchema": {"type": "object", "properties": {"model": {"type": "string"}}}},
]


class Server:
    def __init__(self, client, model: str, issuer: str | None = None, out=None):
        self.client, self.model, self.issuer = client, model, issuer
        self.out = out or sys.stdout

    # ------------------------------------------------------------------ tools
    def _ask(self, args: dict) -> str:
        model = args.get("model") or self.model
        if not self.client.balance and self.issuer:
            self.client.trial(self.issuer)
        msgs = ([{"role": "system", "content": args["system"]}] if args.get("system") else []) + \
               [{"role": "user", "content": str(args["prompt"])}]
        req = {"model": model, "messages": msgs}
        if args.get("max_tokens"):
            req["max_tokens"] = int(args["max_tokens"])
        out = self.client.ask(model, req)
        return out["choices"][0]["message"]["content"]

    def call(self, name: str, args: dict) -> tuple[str, bool]:
        if name == "private_ask":
            return self._ask(args), False
        if name == "token_balance":
            return f"{self.client.balance} anonymous tokens left", False
        if name == "get_trial_tokens":
            if not self.issuer:
                return "no issuer configured (start the server with --issuer)", True
            n = self.client.trial(self.issuer)
            return f"got {n} trial tokens; {self.client.balance} in total", False
        if name == "list_private_nodes":
            nodes = self.client.nodes(args.get("model") or self.model)
            return json.dumps([{"address": n["address"], "endpoint": n["endpoint"]} for n in nodes]), False
        return f"unknown tool {name}", True

    # --------------------------------------------------------------- protocol
    def handle(self, msg: dict) -> dict | None:
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if mid is None:  # a notification (e.g. notifications/initialized): no reply
            return None
        try:
            if method == "initialize":
                result = {"protocolVersion": params.get("protocolVersion") or PROTOCOL,
                          "capabilities": {"tools": {"listChanged": False}},
                          "serverInfo": {"name": "seedstake-private-inference", "version": VERSION},
                          "instructions": "Private access to open AI models: requests go through the Nym mixnet, are "
                                          "paid with anonymous tokens and are encrypted to the answering node."}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                try:
                    text, err = self.call(params.get("name"), params.get("arguments") or {})
                except Exception as e:  # tool errors are reported to the model, not as protocol errors
                    text, err = f"{type(e).__name__}: {e}", True
                result = {"content": [{"type": "text", "text": text}], "isError": err}
            else:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"method not found: {method}"}}
            return {"jsonrpc": "2.0", "id": mid, "result": result}
        except Exception as e:
            traceback.print_exc(file=sys.stderr)
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)}}

    def serve(self, stream=None):
        for line in stream or sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                self._send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
                continue
            for m in msg if isinstance(msg, list) else [msg]:
                reply = self.handle(m)
                if reply is not None:
                    self._send(reply)

    def _send(self, obj: dict):
        self.out.write(json.dumps(obj) + "\n")
        self.out.flush()


def require_private_network(allow_clearnet: bool):
    """The MCP server refuses to start without a proxy: an agent's questions must never go out in the open by
    accident."""
    if not net.enabled() and not allow_clearnet:
        sys.exit("the MCP server needs --nym socks5h://127.0.0.1:1080 (a Nym SOCKS5 client); "
                 "--allow-clearnet runs it without one (not private)")
