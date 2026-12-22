"""Go live on a testnet in one command, with every request through Nym, and produce the routing report.

Prerequisites: a Nym SOCKS5 client running (deploy/NYM.md), and a testnet key with a little tBNB.

    python tools/go_live.py --rpc https://bsc-testnet-rpc.publicnode.com --key-file admin.key \\
        --socks socks5h://127.0.0.1:1080 --verify

Steps (all chain traffic through the proxy, bypass tripwire armed):
  1. deploy the hub, forwarder, credit vault and inference registry (or reuse --deployment);
  2. a user with no gas deposits into the credit vault through the relayer (EIP-712 + permit);
  3. private inference: an issuer key is registered, the user buys anonymous tokens, a node registered on chain
     answers a sealed request, and redeems the token on chain;
  4. the routing report (tools/nym_evidence.py) with all of the above as real flows and transactions;
  5. the report is copied to web/routing/report.json for the website's /routing/ page.

The issuer and the node must be reachable through the mixnet to count as mixnet flows. Pass --issuer-url and
--node-url for services you run on a public host (`seedstake api issuer`, `seedstake api node`). Without them,
both run locally and the two client-to-service calls are marked as local in the ledger.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))
sys.path.insert(0, str(ROOT / "tools"))

from eth_account import Account  # noqa: E402
from web3 import Web3  # noqa: E402
from web3.middleware import ExtraDataToPOAMiddleware

from seedstake import api, blind, net, pq  # noqa: E402
from seedstake.__main__ import deploy, load_key  # noqa: E402
from seedstake.chain import Hub, load_artifact  # noqa: E402
from seedstake.relay import Relayer  # noqa: E402

E18 = 10**18


def typed(domain_name: str, chain_id: int, contract: str, primary: str, fields: list, message: dict) -> dict:
    return {"types": {"EIP712Domain": [{"name": "name", "type": "string"}, {"name": "version", "type": "string"},
                                       {"name": "chainId", "type": "uint256"}, {"name": "verifyingContract", "type": "address"}],
                      primary: fields},
            "primaryType": primary,
            "domain": {"name": domain_name, "version": "1", "chainId": chain_id, "verifyingContract": contract},
            "message": message}


def relayed_deposit(w3, d: dict, relayer: Relayer, user, amount: int) -> list[str]:
    """The user signs offline (a permit and a forward request); the relayer submits and pays the gas."""
    cid = w3.eth.chain_id
    now = w3.eth.get_block("latest")["timestamp"]
    usd = w3.eth.contract(address=d["token"], abi=load_artifact("MockUSD")["abi"])
    pm = typed("Mock USD", cid, d["token"], "Permit",
               [{"name": "owner", "type": "address"}, {"name": "spender", "type": "address"},
                {"name": "value", "type": "uint256"}, {"name": "nonce", "type": "uint256"}, {"name": "deadline", "type": "uint256"}],
               {"owner": user.address, "spender": d["vault"], "value": amount,
                "nonce": usd.functions.nonces(user.address).call(), "deadline": now + 3600})
    ps = Account.sign_typed_data(user.key, full_message=pm)
    vault = w3.eth.contract(address=d["vault"], abi=load_artifact("CreditVault")["abi"])
    data = vault.functions.deposit(amount)._encode_transaction_data()
    fwd = relayer.forwarder
    rq = typed("SeedstakeForwarder", cid, d["forwarder"], "ForwardRequest",
               [{"name": "from", "type": "address"}, {"name": "to", "type": "address"}, {"name": "value", "type": "uint256"},
                {"name": "gas", "type": "uint256"}, {"name": "nonce", "type": "uint256"}, {"name": "deadline", "type": "uint48"},
                {"name": "data", "type": "bytes"}],
               {"from": user.address, "to": d["vault"], "value": 0, "gas": 300_000,
                "nonce": fwd.functions.nonces(user.address).call(), "deadline": now + 3600, "data": bytes.fromhex(data[2:])})
    sig = Account.sign_typed_data(user.key, full_message=rq).signature
    body = {"request": {"from": user.address, "to": d["vault"], "value": 0, "gas": 300_000, "deadline": now + 3600,
                        "data": data, "signature": "0x" + bytes(sig).hex()},
            "permit": {"owner": user.address, "spender": d["vault"], "value": amount, "deadline": now + 3600,
                       "v": ps.v, "r": hex(ps.r), "s": hex(ps.s)}}
    r = relayer.relay(body)
    return r.get("txs") or [r["tx"]]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rpc", required=True)
    p.add_argument("--key-file", help="funded testnet key (or SEEDSTAKE_KEY)")
    p.add_argument("--socks", default=os.environ.get("SEEDSTAKE_SOCKS", "socks5h://127.0.0.1:1080"))
    p.add_argument("--deployment", help="reuse a deployment record (deploy/deployments/<chainId>.json)")
    p.add_argument("--verify", action="store_true", help="verify contracts on BscScan (needs ETHERSCAN_API_KEY)")
    p.add_argument("--issuer-url")
    p.add_argument("--node-url")
    p.add_argument("--model", default="Qwen2.5-0.5B-Instruct")
    p.add_argument("--backend", default="echo", help="local model server URL for the local node, or 'echo'")
    p.add_argument("--echo", action="append", default=[], help="IP echo URL override for the report")
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--out", default=str(ROOT / "live-run"))
    a = p.parse_args(argv)
    key = load_key(a.key_file)
    if not key:
        sys.exit("needs --key-file or SEEDSTAKE_KEY (a funded testnet key)")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    admin = Account.from_key(key)

    net.configure(a.socks)
    net.reset_ledger()
    net.arm_tripwire()
    txs: list[str] = []
    try:
        # 1. deploy
        if a.deployment:
            d = json.loads(Path(a.deployment).read_text())
        else:
            print("deploying through", a.socks)
            d = deploy(a.rpc, key)
            if a.verify:
                import importlib.util
                spec = importlib.util.spec_from_file_location("deploy_script", ROOT / "deploy" / "deploy.py")
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                with net.allow_direct("forge verify-contract (BscScan API, run as a subprocess)"):
                    mod.verify_all(d, api.w3_for(a.rpc).eth.chain_id, admin.address, None, None)
        os.environ.setdefault("SEEDSTAKE_FROM_BLOCK", str(d.get("deployBlock", 0)))
        w3 = api.w3_for(a.rpc)
        hub = Hub(a.rpc, d["hub"], key)
        usd = w3.eth.contract(address=d["token"], abi=load_artifact("MockUSD")["abi"])
        vault, registry = api.contracts(w3, d["vault"], d["registry"])
        cid = w3.eth.chain_id
        print(f"chain {cid}: hub {d['hub']} vault {d['vault']} registry {d['registry']}")

        # 2. a user with no gas at all deposits through the relayer
        user, node_acct = Account.create(), Account.create()
        txs.append(api.send(w3, admin, usd.functions.mint(user.address, 10 * E18)).transactionHash.hex())
        relayer = Relayer(hub, vault=d["vault"], log=print)
        txs += relayed_deposit(w3, d, relayer, user, E18 // 10)
        assert w3.eth.get_balance(user.address) == 0 and w3.eth.get_transaction_count(user.address) == 0
        print("user deposited 0.1 USD without gas or a transaction of its own")

        # 3. private inference
        k = blind.IssuerKey.generate(int(time.time()))
        now = w3.eth.get_block("latest")["timestamp"]
        txs.append(api.send(w3, admin, vault.functions.addKey(k.key_id, k.modulus, E18 // 100, now + 30 * 86400,
                                                              now + 60 * 86400)).transactionHash.hex())
        (out / "issuer-keys.json").write_text(json.dumps([k.to_json()]))
        os.chmod(out / "issuer-keys.json", 0o600)
        local = []
        issuer_url = a.issuer_url
        if not issuer_url:
            srv = api.Issuer(w3, vault, [k], str(out / "issuer-ledger.json")).serve("127.0.0.1", 0)
            issuer_url = f"http://127.0.0.1:{srv.server_port}"
            local.append(srv)
        node = None
        node_url = a.node_url
        if not node_url:
            gas = Web3.to_wei(0.003, "ether")
            fund = admin.sign_transaction({"to": node_acct.address, "value": gas, "gas": 21000, "gasPrice": w3.eth.gas_price,
                                           "nonce": w3.eth.get_transaction_count(admin.address, "pending"), "chainId": cid})
            txs.append(w3.eth.wait_for_transaction_receipt(w3.eth.send_raw_transaction(fund.raw_transaction)).transactionHash.hex())
            txs.append(api.send(w3, admin, usd.functions.mint(node_acct.address, 100 * E18)).transactionHash.hex())
            kem = pq.KemKeys.load_or_create(str(out / "node-kem.json"))
            node = api.Node(w3, vault, kem, node_acct.address, a.backend, str(out / "node-spent.json"), a.model)
            nsrv = node.serve("127.0.0.1", 0)
            local.append(nsrv)
            node_url = f"http://127.0.0.1:{nsrv.server_port}"
            txs.append(api.send(w3, node_acct, usd.functions.approve(d["registry"], 100 * E18)).transactionHash.hex())
            txs.append(api.send(w3, node_acct, registry.functions.register(api.model_id(a.model), node_url, kem.ek,
                                                                           b"\x00" * 32)).transactionHash.hex())
        client = api.Client(w3, vault, registry, str(out / "credits.json"))

        def via(fn):
            if local:  # local services cannot be reached through a mixnet exit: a declared exception, logged
                net.record("local-service", "127.0.0.1", "direct-exception")
                with net.allow_direct("local issuer/node in a dry run"):
                    return fn()
            return fn()

        n = via(lambda: client.buy(user, issuer_url, 3))
        ans = via(lambda: client.ask(a.model, {"model": a.model, "messages": [{"role": "user", "content": "What is BNB Chain?"}]}))
        print(f"bought {n} anonymous tokens; answer in {ans['seedstake']['ms']} ms: {ans['choices'][0]['message']['content'][:80]!r}")
        if node:
            txs += node.redeem(node_acct)
            print("node redeemed its token on chain")
        for s in local:
            s.shutdown()
        led = out / "run-ledger.json"
        summ = net.write_ledger(str(led))
        print(f"ledger: {summ['via_nym']} via Nym, {summ['direct']} direct, {summ['exception']} declared, {summ['blocked']} blocked")
    finally:
        net.disarm_tripwire()

    # 4. the routing report
    import nym_evidence
    args = ["--socks", a.socks, "--rpc", a.rpc, "--hub", d["hub"], "--ledger", str(out / "run-ledger.json"),
            "--runs", str(a.runs), "--out", str(out / "report")]
    for t in txs:
        args += ["--tx", t if t.startswith("0x") else "0x" + t]
    for e in a.echo:
        args += ["--echo", e]
    if a.issuer_url and d.get("vault") and d.get("registry"):  # a public issuer with trial tokens: evidence section 6
        args += ["--issuer", a.issuer_url, "--vault", d["vault"], "--registry", d["registry"], "--model", a.model]
    nym_evidence.main(args)
    rep = json.loads((out / "report" / "routing-report.json").read_text())
    rep["deployment"] = {k: d[k] for k in ("hub", "forwarder", "vault", "registry", "token") if k in d}
    rep["local_services"] = bool(not a.issuer_url or not a.node_url)
    (ROOT / "web" / "routing").mkdir(exist_ok=True)
    (ROOT / "web" / "routing" / "report.json").write_text(json.dumps(rep, indent=1))
    shutil.copy(out / "report" / "ROUTING_REPORT.md", ROOT / "ROUTING_REPORT.md")
    print(f"\nreport: {ROOT / 'ROUTING_REPORT.md'} (also shown on the website at /routing/)")


if __name__ == "__main__":
    main()
