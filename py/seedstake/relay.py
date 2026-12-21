"""Relayer for signed calls (ERC-2771).

A web user signs a call to the hub offline in their wallet (EIP-712; signing makes no network request)
and sends the signature to this relayer through the Nym mixnet with mixFetch. The relayer submits it
through the forwarder and pays the gas. Nothing ties the transaction to the user's network address: the
chain sees the relayer's address, the relayer sees a Nym exit gateway.

The relayer cannot change what was signed: the forwarder checks the signature, nonce and deadline, and
the hub treats the signer as the sender. It can only refuse or delay. It forwards only user-facing hub
functions (never admin ones), never with value, and only to this hub.

An approval can come along as an EIP-2612 permit, signed offline too, so a first-time user needs no
direct transaction at all. (MockUSD supports permit; a token without it would need Permit2.)

    python -m seedstake --nym socks5h://127.0.0.1:1080 --key-file relayer.key relay --port 8790
"""

from __future__ import annotations

import json
import threading
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from web3 import Web3

from .chain import Hub, load_artifact

RELAYABLE = (
    "createBounty", "topUp", "cancel", "withdrawRemainder", "join", "joinSealed", "sealEndpoint", "requestLeave",
    "proveStorage", "claim", "registerVerifier", "exitVerifier", "withdrawVerifierStake", "setKemKey", "commit",
    "reveal", "settle",
)
MAX_GAS = 3_000_000
PER_MINUTE = 12


class RelayError(Exception):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


class Relayer:
    def __init__(self, hub: Hub, forwarder: str | None = None, log=print, vault: str | None = None):
        self.hub = hub
        self.w3 = hub.w3
        fwd = forwarder or hub.c.functions.trustedForwarder().call()
        self.forwarder = self.w3.eth.contract(address=Web3.to_checksum_address(fwd),
                                              abi=load_artifact("SeedstakeForwarder")["abi"])
        self.selectors = {}
        for item in hub.c.abi:
            if item.get("type") == "function" and item["name"] in RELAYABLE:
                sig = f"{item['name']}({','.join(_abi_type(i) for i in item['inputs'])})"
                self.selectors[Web3.keccak(text=sig)[:4]] = item["name"]
        # target contract -> its relayable selectors (the credit vault: deposits only)
        self.targets = {hub.address: self.selectors}
        if vault:
            sel = {Web3.keccak(text="deposit(uint256)")[:4]: "deposit"}
            self.targets[Web3.to_checksum_address(vault)] = sel
        self.recent: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()
        self.log = log

    def info(self) -> dict:
        return {"relayer": self.hub.me, "hub": self.hub.address, "forwarder": self.forwarder.address,
                "chainId": self.w3.eth.chain_id, "functions": sorted(self.selectors.values())}

    def _limit(self, who: str) -> None:
        now = time.time()
        with self.lock:
            q = self.recent[who.lower()]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= PER_MINUTE:
                raise RelayError("too many requests from this account; wait a minute", 429)
            q.append(now)

    def relay(self, body: dict) -> dict:
        r = body.get("request") or {}
        try:
            req = (
                Web3.to_checksum_address(r["from"]), Web3.to_checksum_address(r["to"]), int(r.get("value", 0)),
                int(r["gas"]), int(r["deadline"]), bytes.fromhex(r["data"].removeprefix("0x")),
                bytes.fromhex(r["signature"].removeprefix("0x")),
            )
        except (KeyError, ValueError, TypeError, AttributeError) as e:
            raise RelayError(f"malformed request: {e}")
        frm, to, value, gas, deadline, data, _ = req
        if to not in self.targets:
            raise RelayError("this relayer only forwards calls to its own hub and credit vault")
        if value != 0:
            raise RelayError("value must be 0")
        if not 21_000 <= gas <= MAX_GAS:
            raise RelayError(f"gas must be at most {MAX_GAS}")
        if deadline <= self.hub.now():
            raise RelayError("request expired")
        fn = self.targets[to].get(data[:4])
        if fn is None:
            raise RelayError("this function cannot be relayed")
        if not self.forwarder.functions.verify(req).call():
            raise RelayError("signature, nonce or deadline does not check out")
        self._limit(frm)

        sent = []
        p = body.get("permit")
        if p:
            if Web3.to_checksum_address(p["owner"]) != frm or Web3.to_checksum_address(p["spender"]) != to:
                raise RelayError("permit must be from the signer to the contract being called")
            value_p, dl = int(p["value"]), int(p["deadline"])
            if self.hub.token.functions.allowance(frm, to).call() < value_p:
                try:
                    rc = self.hub.send(self.hub.token.functions.permit(
                        frm, to, value_p, dl, int(p["v"]), _b32(p["r"]), _b32(p["s"])))
                except Exception as e:
                    raise RelayError(f"permit rejected: {e}")
                sent.append(rc.transactionHash.hex())
        try:
            self.forwarder.functions.execute(req).call({"from": self.hub.me})
        except Exception as e:
            raise RelayError(f"the call would revert: {e}")
        rc = self.hub.send(self.forwarder.functions.execute(req), gas=gas + 120_000)
        sent.append(rc.transactionHash.hex())
        self.log(f"relayed {fn} for {frm} in {sent[-1]}")
        return {"ok": True, "function": fn, "tx": "0x" + sent[-1].removeprefix("0x"),
                "txs": ["0x" + h.removeprefix("0x") for h in sent], "block": rc.blockNumber}

    def serve(self, host: str = "0.0.0.0", port: int = 8790) -> ThreadingHTTPServer:
        relayer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code: int, obj: dict):
                body = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("content-type", "application/json")
                self.send_header("access-control-allow-origin", "*")
                self.send_header("access-control-allow-headers", "content-type")
                self.send_header("access-control-allow-methods", "GET, POST, OPTIONS")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_OPTIONS(self):
                self._send(204, {})

            def do_GET(self):
                if self.path.rstrip("/") in ("", "/health"):
                    self._send(200, relayer.info())
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self):
                if self.path.rstrip("/") != "/relay":
                    return self._send(404, {"error": "not found"})
                try:
                    n = int(self.headers.get("content-length", 0))
                    if n > 256 * 1024:
                        raise RelayError("request too large", 413)
                    self._send(200, relayer.relay(json.loads(self.rfile.read(n))))
                except RelayError as e:
                    self._send(e.status, {"ok": False, "error": str(e)})
                except Exception as e:  # pragma: no cover
                    self._send(500, {"ok": False, "error": str(e)})

        srv = ThreadingHTTPServer((host, port), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv


def _b32(x) -> bytes:
    return (int(x, 16) if isinstance(x, str) else int(x)).to_bytes(32, "big")


def _abi_type(i: dict) -> str:
    t = i["type"]
    if t.startswith("tuple"):
        return "(" + ",".join(_abi_type(c) for c in i["components"]) + ")" + t[5:]
    return t
