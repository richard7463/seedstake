"""Private inference on open models: nobody can tie a prompt to the person who asked it.

Four layers, all in this module:

1. Network: every client request (buying tokens, asking a node) goes through the Nym SOCKS5 client (net.py).
2. Payment: the user deposits stablecoin into the CreditVault, then buys blind-signed bearer tokens from the
   issuer (blind.py). The issuer learns who deposited and how many tokens they bought, never which token is
   whose. A node is paid by redeeming tokens on chain.
3. Profiling: no accounts. Each request carries a fresh token and a fresh reply key and may go to a different
   node, so a node sees unlinkable one-off requests.
4. Transport: the request (prompt, token, one-time reply key) is sealed with ML-KEM-768 + HKDF + AES-256-GCM to
   the chosen node's registered key; the answer comes back under the one-time key. Gateways, relays and the
   Nym exit see ciphertext only, and recorded ciphertext stays safe against a future quantum computer.

What this does not hide: the node that answers sees that one prompt in the clear. Hiding it from the node too
needs confidential-computing hardware (TEE) with remote attestation; registry entries carry an attestation hash
and clients can insist on one (--require-tee), which is the planned path.
"""

from __future__ import annotations

import http.server
import json
import os
import random
import secrets
import threading
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from eth_account import Account
from eth_account.messages import encode_defunct
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

from . import blind, net, pq
from .chain import load_artifact

INFO = b"seedstake.infer.v1"


def w3_for(rpc: str) -> Web3:
    w3 = Web3(Web3.HTTPProvider(rpc, session=net.session(), request_kwargs={"timeout": 120}))
    w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
    return w3


def contracts(w3: Web3, vault: str | None, registry: str | None):
    v = w3.eth.contract(address=Web3.to_checksum_address(vault), abi=load_artifact("CreditVault")["abi"]) if vault else None
    r = w3.eth.contract(address=Web3.to_checksum_address(registry), abi=load_artifact("InferenceRegistry")["abi"]) if registry else None
    return v, r


def send(w3: Web3, acct, fn, gas: int | None = None):
    tx = fn.build_transaction({"from": acct.address, "nonce": w3.eth.get_transaction_count(acct.address, "pending"),
                               "chainId": w3.eth.chain_id, **({"gas": gas} if gas else {})})
    h = w3.eth.send_raw_transaction(acct.sign_transaction(tx).raw_transaction)
    rc = w3.eth.wait_for_transaction_receipt(h)
    if rc.status != 1:
        raise RuntimeError(f"transaction {h.hex()} reverted")
    return rc


def model_id(name: str) -> bytes:
    return Web3.keccak(text=name)


def _issue_message(vault: str, key_id: int, nonce: str, blinded: list[str]) -> str:
    digest = Web3.keccak(text="|".join(blinded)).hex()
    return f"seedstake credit request\nvault {Web3.to_checksum_address(vault)}\nkey {key_id}\nnonce {nonce}\nblinded {digest}"


def _json_server(routes: dict, host: str, port: int):
    """A tiny JSON HTTP server: routes maps (method, path) -> fn(body) -> (status, dict). CORS open."""

    class H(http.server.BaseHTTPRequestHandler):
        def _reply(self, status, obj):
            b = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("access-control-allow-origin", "*")
            self.send_header("access-control-allow-headers", "content-type")
            self.send_header("content-length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_OPTIONS(self):
            self._reply(204, {})

        def _go(self, method):
            fn = routes.get((method, self.path.split("?")[0]))
            if not fn:
                return self._reply(404, {"error": "not found"})
            body = {}
            if method == "POST":
                n = int(self.headers.get("content-length", 0))
                if n > 2_000_000:
                    return self._reply(413, {"error": "too large"})
                try:
                    body = json.loads(self.rfile.read(n) or b"{}")
                except json.JSONDecodeError:
                    return self._reply(400, {"error": "bad json"})
            try:
                status, obj = fn(body)
            except ApiError as e:
                status, obj = e.status, {"error": str(e)}
            except Exception as e:  # pragma: no cover
                status, obj = 500, {"error": type(e).__name__}
            self._reply(status, obj)

        def do_GET(self):
            self._go("GET")

        def do_POST(self):
            self._go("POST")

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer((host, port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class ApiError(Exception):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


# ====================================================================== issuer

class Issuer:
    """Signs blinded token serials for depositors, up to what they deposited. Learns nothing about serials."""

    def __init__(self, w3: Web3, vault, keys: list[blind.IssuerKey], ledger_path: str):
        self.w3, self.vault = w3, vault
        self.keys = {k.key_id: k for k in keys}
        self.ledger_path = ledger_path
        self.lock = threading.Lock()
        self.ledger = json.load(open(ledger_path)) if os.path.exists(ledger_path) else {"issued": {}, "nonces": []}

    def _save(self):
        tmp = self.ledger_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.ledger, f)
        os.replace(tmp, self.ledger_path)

    def key_info(self, _body=None):
        out = []
        for kid in self.keys:
            k = self.vault.functions.keyOf(kid).call()
            out.append({"key_id": kid, "n": "0x" + bytes(k[0]).hex(), "value": str(k[1]), "issue_until": k[2]})
        return 200, {"vault": self.vault.address, "keys": out}

    def issue(self, body):
        try:
            account = Web3.to_checksum_address(body["account"])
            key_id, nonce, blinded = int(body["key_id"]), str(body["nonce"]), list(body["blinded"])
            sig = body["signature"]
        except (KeyError, ValueError, TypeError) as e:
            raise ApiError(f"malformed request: {e}")
        if key_id not in self.keys:
            raise ApiError("unknown key")
        if not 1 <= len(blinded) <= 1000:
            raise ApiError("ask for 1 to 1000 tokens at a time")
        msg = encode_defunct(text=_issue_message(self.vault.address, key_id, nonce, blinded))
        if Account.recover_message(msg, signature=sig) != account:
            raise ApiError("signature does not match the account", 401)
        k = self.vault.functions.keyOf(key_id).call()
        value, issue_until = int(k[1]), int(k[2])
        if self.w3.eth.get_block("latest")["timestamp"] > issue_until:
            raise ApiError("this key no longer issues tokens; ask for the current one")
        with self.lock:
            if f"{account}:{nonce}" in self.ledger["nonces"]:
                raise ApiError("nonce already used")
            deposited = int(self.vault.functions.deposited(account).call())
            issued = int(self.ledger["issued"].get(account, "0"))
            if issued + value * len(blinded) > deposited:
                raise ApiError(f"not enough credit: deposited {deposited}, already issued {issued}", 402)
            key = self.keys[key_id]
            signed = [hex(key.sign_blinded(int(b, 16))) for b in blinded]
            # only totals are kept: never the blinded values, which are useless anyway once unblinded
            self.ledger["issued"][account] = str(issued + value * len(blinded))
            self.ledger["nonces"].append(f"{account}:{nonce}")
            self._save()
        return 200, {"signed": signed}

    def serve(self, host: str, port: int):
        return _json_server({("GET", "/keys"): self.key_info, ("POST", "/issue"): self.issue}, host, port)


# ====================================================================== node

class Node:
    """Answers sealed requests paid with tokens; redeems the tokens on chain."""

    def __init__(self, w3: Web3, vault, kem: pq.KemKeys, address: str, backend: str, spent_path: str, model: str):
        self.w3, self.vault, self.kem = w3, vault, kem
        self.address = Web3.to_checksum_address(address)
        self.backend, self.model = backend, model
        self.spent_path = spent_path
        self.lock = threading.Lock()
        self.spent = json.load(open(spent_path)) if os.path.exists(spent_path) else {"tokens": []}
        self.seen = {t["serial"] for t in self.spent["tokens"]}
        self.chain_id = w3.eth.chain_id
        self.domain = bytes(vault.functions.domain().call())
        self._keys: dict[int, int] = {}

    def _n(self, key_id: int) -> int:
        if key_id not in self._keys:
            k = self.vault.functions.keyOf(key_id).call()
            if not k[0]:
                raise ApiError("unknown token key", 402)
            self._keys[key_id] = int.from_bytes(bytes(k[0]), "big")
        return self._keys[key_id]

    def _infer(self, req: dict) -> dict:
        if self.backend == "echo":  # for tests and demos without a model
            last = (req.get("messages") or [{}])[-1].get("content", "")
            return {"object": "chat.completion", "model": self.model,
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": f"echo: {last}"}, "finish_reason": "stop"}]}
        import requests
        s = requests.Session()
        s.trust_env = False
        with net.allow_direct("local model backend"):  # a local process (e.g. llama.cpp), not a network flow
            r = s.post(self.backend, json={**req, "stream": False}, timeout=600)
        r.raise_for_status()
        return r.json()

    def handle(self, body):
        try:
            blob = bytes.fromhex(body["ct"])
        except (KeyError, ValueError, TypeError):
            raise ApiError("expected {ct: hex}")
        try:
            j = json.loads(pq.open_sealed(self.kem.dk, blob, INFO + bytes.fromhex(self.address[2:])))
            token = blind.Token.from_json(j["token"])
            reply_key = bytes.fromhex(j["reply_key"])
            req = j["request"]
        except Exception:
            raise ApiError("cannot open request: wrong node key or corrupted")
        n = self._n(token.key_id)
        if not blind.verify(token, n, self.domain, self.chain_id):
            raise ApiError("invalid token", 402)
        serial = "0x" + token.serial.hex()
        with self.lock:
            if serial in self.seen or self.vault.functions.isSpent(token.key_id, token.serial).call():
                raise ApiError("token already spent", 402)
            self.seen.add(serial)
            self.spent["tokens"].append({**token.to_json(), "redeemed": False})
            self._save()
        out = self._infer(req)
        nonce = secrets.token_bytes(12)
        ct = AESGCM(reply_key).encrypt(nonce, json.dumps(out).encode(), INFO)
        return 200, {"nonce": nonce.hex(), "ct": ct.hex()}

    def _save(self):
        tmp = self.spent_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.spent, f)
        os.replace(tmp, self.spent_path)

    def redeem(self, acct) -> list[str]:
        """Redeem every collected token on chain, one transaction per key."""
        hashes = []
        with self.lock:
            todo: dict[int, list] = {}
            for t in self.spent["tokens"]:
                if not t["redeemed"]:
                    todo.setdefault(t["key_id"], []).append(t)
            for kid, ts in todo.items():
                L = (self._n(kid).bit_length() + 7) // 8
                spends = [(bytes.fromhex(t["serial"][2:]), int(t["sig"], 16).to_bytes(L, "big")) for t in ts]
                rc = send(self.w3, acct, self.vault.functions.redeem(kid, spends, acct.address))
                for t in ts:
                    t["redeemed"] = True
                hashes.append(rc.transactionHash.hex())
            self._save()
        return hashes

    def serve(self, host: str, port: int):
        return _json_server({("POST", "/v1/private"): self.handle,
                             ("GET", "/health"): lambda b: (200, {"model": self.model, "node": self.address})}, host, port)


# ====================================================================== client

class Client:
    def __init__(self, w3: Web3, vault, registry, wallet_path: str, from_block: int | None = None):
        self.w3, self.vault, self.registry = w3, vault, registry
        self.from_block = int(os.environ.get("SEEDSTAKE_FROM_BLOCK", "0")) if from_block is None else from_block
        self.wallet_path = wallet_path
        self.wallet = json.load(open(wallet_path)) if os.path.exists(wallet_path) else {"tokens": []}

    def _save(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.wallet_path)), exist_ok=True)
        tmp = self.wallet_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.wallet, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.wallet_path)

    @property
    def balance(self) -> int:
        return len(self.wallet["tokens"])

    def deposit(self, acct, amount: int):
        token = self.w3.eth.contract(address=self.vault.functions.token().call(), abi=load_artifact("MockUSD")["abi"])
        send(self.w3, acct, token.functions.approve(self.vault.address, amount))
        return send(self.w3, acct, self.vault.functions.deposit(amount))

    def buy(self, acct, issuer_url: str, count: int, key_id: int | None = None) -> int:
        s = net.session()
        info = s.get(issuer_url.rstrip("/") + "/keys", timeout=120).json()
        k = info["keys"][0] if key_id is None else next(x for x in info["keys"] if x["key_id"] == key_id)
        n, kid = int(k["n"], 16), int(k["key_id"])
        chain_id, domain = self.w3.eth.chain_id, bytes(self.vault.functions.domain().call())
        pend = [blind.blind(kid, n, domain, chain_id) for _ in range(count)]
        blinded = [hex(p.blinded) for p in pend]
        nonce = secrets.token_hex(16)
        sig = acct.sign_message(encode_defunct(text=_issue_message(self.vault.address, kid, nonce, blinded))).signature.hex()
        r = s.post(issuer_url.rstrip("/") + "/issue", json={"account": acct.address, "key_id": kid, "nonce": nonce,
                                                            "blinded": blinded, "signature": "0x" + sig.removeprefix("0x")}, timeout=180)
        if r.status_code != 200:
            raise ApiError(r.json().get("error", r.text), r.status_code)
        toks = [blind.unblind(p, int(x, 16), kid, n, domain, chain_id) for p, x in zip(pend, r.json()["signed"])]
        self.wallet["tokens"] += [t.to_json() for t in toks]
        self._save()
        return len(toks)

    def nodes(self, model: str, require_tee: bool = False) -> list[dict]:
        mid = model_id(model)
        out = []
        addrs = self.registry.functions.nodesFor(mid).call()
        if not addrs:
            return out
        override = os.environ.get("SEEDSTAKE_NODE_KEMS")
        if override:
            # Explicit KEMs for a known deployment, when public RPCs cannot serve old logs.
            keys = {Web3.to_checksum_address(k): (bytes.fromhex(v), "") for k, v in json.loads(override).items()}
        else:
            # Public RPCs cap the block range; walk it in small windows from the deployment block.
            latest = self.w3.eth.get_block("latest")["number"]
            logs = []
            start = min(self.from_block, latest)
            while start <= latest:
                end = min(start + 4999, latest)
                logs += self.registry.events.NodeRegistered().get_logs(
                    from_block=start, to_block=end, argument_filters={"model": mid})
                start = end + 1
            keys = {Web3.to_checksum_address(l.args.node): (bytes(l.args.kemKey), l.args.endpoint) for l in logs}
        for a in addrs:
            n = self.registry.functions.nodes(a).call()
            kem, endpoint = keys.get(Web3.to_checksum_address(a), (b"", ""))
            if Web3.keccak(kem) != bytes(n[2]):
                continue  # key in the event does not match the registered hash
            if require_tee and bytes(n[3]) == b"\x00" * 32:
                continue
            out.append({"address": Web3.to_checksum_address(a), "endpoint": n[1] or endpoint, "kem": kem})
        return out

    def ask(self, model: str, request: dict, require_tee: bool = False) -> dict:
        nodes = self.nodes(model, require_tee)
        if not nodes:
            raise ApiError(f"no node serves {model}" + (" with attestation" if require_tee else ""), 503)
        if not self.wallet["tokens"]:
            raise ApiError("no tokens left: buy some with `seedstake api buy`", 402)
        node = random.choice(nodes)  # a fresh pick each time: no node sees all of a user's requests
        tok = self.wallet["tokens"].pop(0)
        self._save()  # spend before sending, so a token is never offered twice
        reply_key = secrets.token_bytes(32)
        payload = json.dumps({"token": tok, "reply_key": reply_key.hex(), "request": request}).encode()
        blob = pq.seal(node["kem"], payload, INFO + bytes.fromhex(node["address"][2:]))
        t0 = time.monotonic()
        r = net.session().post(node["endpoint"].rstrip("/") + "/v1/private", json={"ct": blob.hex()}, timeout=600)
        if r.status_code != 200:
            raise ApiError(r.json().get("error", r.text), r.status_code)
        j = r.json()
        out = json.loads(AESGCM(reply_key).decrypt(bytes.fromhex(j["nonce"]), bytes.fromhex(j["ct"]), INFO))
        out.setdefault("seedstake", {})["ms"] = round((time.monotonic() - t0) * 1000)
        return out

    def proxy(self, model: str, host: str, port: int, require_tee: bool = False):
        """An OpenAI-compatible endpoint on localhost: point any app at http://host:port/v1 and every request
        goes out privately."""
        def chat(body):
            return 200, self.ask(model, body, require_tee)

        def models(_):
            return 200, {"object": "list", "data": [{"id": model, "object": "model", "owned_by": "seedstake"}]}

        return _json_server({("POST", "/v1/chat/completions"): chat, ("GET", "/v1/models"): models}, host, port)
