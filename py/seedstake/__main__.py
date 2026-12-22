"""Seedstake command line.

  python -m seedstake admin    deploy | grant | curate | params | fees
  python -m seedstake sponsor  create | topup | withdraw | list
  python -m seedstake miner    jobs | check | join | seal | seed | prove | status | claim | leave
  python -m seedstake verifier register | run | round | vote | settle | exit | withdraw
  python -m seedstake index    build
  python -m seedstake relay    (forward signed web transactions; reach it through Nym)

Keys are read from --key-file or the SEEDSTAKE_KEY environment variable, never from argv.

--nym socks5h://127.0.0.1:1080 (or SEEDSTAKE_SOCKS) sends every RPC call, .torrent download and tracker
announce through a Nym SOCKS5 client; --ledger FILE records where each connection went.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

from eth_account import Account
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware
from web3.logs import DISCARD

from . import index as index_mod
from . import net, pq, torrent
from .chain import Hub, fetch_torrent, fmt_usd, load_artifact, load_key
from .peerwire import parse_endpoint, probe, probe_v2
from .verifier import Verifier, VerifierConfig

DEFAULT_RPC = os.environ.get("SEEDSTAKE_RPC", "http://127.0.0.1:8545")
DEFAULT_HUB = os.environ.get("SEEDSTAKE_HUB")


def _hub(a, need_key: bool = False) -> Hub:
    if not a.hub:
        sys.exit("missing --hub (or SEEDSTAKE_HUB)")
    key = load_key(a.key_file)
    if need_key and not key:
        sys.exit("this command needs a key: --key-file or SEEDSTAKE_KEY")
    return Hub(a.rpc, a.hub, key)


def _usd(x: str) -> int:
    return int(round(float(x) * 10**18))


# ---------------------------------------------------------------------- admin

def deploy(rpc: str, key: str, token: str | None = None, treasury: str | None = None) -> dict:
    w3 = Web3(Web3.HTTPProvider(rpc, session=net.session()))  # through Nym when --nym is set
    w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
    acct = Account.from_key(key)

    def send_deploy(name: str, *args):
        art = load_artifact(name)
        c = w3.eth.contract(abi=art["abi"], bytecode=art["bytecode"])
        tx = c.constructor(*args).build_transaction({
            "from": acct.address, "nonce": w3.eth.get_transaction_count(acct.address, "pending"), "chainId": w3.eth.chain_id,
        })
        h = w3.eth.send_raw_transaction(acct.sign_transaction(tx).raw_transaction)
        r = w3.eth.wait_for_transaction_receipt(h)
        if r.status != 1:
            raise RuntimeError(f"deploy of {name} reverted")
        return r.contractAddress

    if not token:
        token = send_deploy("MockUSD")
    forwarder = send_deploy("SeedstakeForwarder")
    hub = send_deploy("SeedstakeHub", Web3.to_checksum_address(token), acct.address,
                      Web3.to_checksum_address(treasury or acct.address), forwarder)
    # private inference: anonymous credit vault (tokens bound to this chain and deployment) and node registry
    domain = Web3.keccak(text=f"seedstake.vault:{w3.eth.chain_id}:{acct.address}:{w3.eth.get_transaction_count(acct.address)}")
    vault = send_deploy("CreditVault", Web3.to_checksum_address(token), acct.address, forwarder, domain)
    registry = send_deploy("InferenceRegistry", Web3.to_checksum_address(token), 100 * 10**18, 24 * 3600)
    return {"token": token, "hub": hub, "forwarder": forwarder, "admin": acct.address, "vault": vault,
            "registry": registry, "vault_domain": "0x" + bytes(domain).hex(),
            "deployBlock": w3.eth.get_block("latest")["number"]}


def cmd_admin(a):
    if a.cmd == "deploy":
        key = load_key(a.key_file)
        if not key:
            sys.exit("deploy needs --key-file or SEEDSTAKE_KEY")
        print(json.dumps(deploy(a.rpc, key, a.token, a.treasury), indent=1))
        return
    hub = _hub(a, need_key=True)
    if a.cmd == "grant":
        role = hub.c.functions.CURATOR_ROLE().call()
        hub.send(hub.c.functions.grantRole(role, Web3.to_checksum_address(a.account)))
        print(f"granted curator to {a.account}")
    elif a.cmd == "curate":
        if not a.reject:
            b = hub.bounty(a.bounty)
            if not a.torrent:
                sys.exit("approving needs --torrent so the curator can check the on-chain commitment")
            meta = torrent.load(a.torrent)
            if b.per_file:
                if torrent.find_file(meta, b.file_root) is None:
                    sys.exit("the torrent does not contain the bounty's file")
            elif meta.infohash != b.infohash20:
                sys.exit(f"infohash mismatch: torrent {meta.infohash_hex} vs bounty {b.infohash20.hex()}")
            if b.has_storage_proofs and not b.per_file:  # per-file commitments are checked by the contract
                root, depth, total = torrent.content_commitment(meta)
                if (root, depth, total) != (b.content_root, b.content_depth, b.total_blocks):
                    sys.exit("content commitment on chain does not match the torrent's file roots")
            print(f"checked: {meta.name}, {len(meta.v2_files) or len(meta.files)} files, "
                  f"{'with' if b.has_storage_proofs else 'without'} storage proofs")
        hub.send(hub.c.functions.curate(a.bounty, not a.reject))
        print(f"bounty {a.bounty} {'rejected' if a.reject else 'approved'}")
    elif a.cmd == "params":
        fields = ["fee_bps", "verifier_share_bps", "quorum_bps", "stake_bps", "miss_penalty_bps", "committee_size",
                  "min_reveals", "max_strikes", "max_soft_strikes", "proof_blocks", "commit_window", "reveal_window",
                  "min_epoch", "max_epoch", "unbonding"]
        p_ = tuple(getattr(a, f) for f in fields) + (_usd(a.verifier_stake),)
        hub.send(hub.c.functions.setParams(p_))
        print("params updated")
    elif a.cmd == "fees":
        hub.send(hub.c.functions.withdrawFees())
        print("fees sent to treasury")


# ---------------------------------------------------------------------- sponsor

def cmd_sponsor(a):
    hub = _hub(a, need_key=a.cmd != "list")
    if a.cmd == "create":
        meta = torrent.load(a.torrent)
        budget = _usd(a.budget)
        hub.ensure_allowance(budget)
        meta_uri = a.meta_uri or f"file://{os.path.abspath(a.torrent)}"
        if a.file:  # per-file bounty: protect one file wherever it is seeded
            fi = next((i for i, f in enumerate(meta.v2_files) if f.path == a.file), None)
            if fi is None:
                sys.exit(f"{a.file!r} is not a file of this v2 torrent; files: {[f.path for f in meta.v2_files]}")
            f = meta.v2_files[fi]
            root, depth, total = torrent.file_commitment(f.root, f.length)
            args = (f.root, meta_uri, f.length, a.replicas, a.epochs, a.epoch_length, budget, root, depth, total, True)
        else:
            root, depth, total = (torrent.content_commitment(meta) if meta.is_v2 else (b"\x00" * 32, 0, 0))
            args = (meta.infohash_bytes32, meta_uri, meta.total_length, a.replicas, a.epochs, a.epoch_length, budget,
                    root, depth, total, False)
        rcpt = hub.send(hub.c.functions.createBounty(args))
        ev = hub.c.events.BountyCreated().process_receipt(rcpt, errors=DISCARD)[0]
        bid = ev["args"]["id"]
        b = hub.bounty(bid)
        what = f"file {a.file} (root {b.infohash.hex()[:16]}...)" if a.file else f"{meta.name} ({meta.infohash_hex})"
        print(f"bounty {bid} created for {what}")
        print(f"  per slot per epoch: {fmt_usd(b.reward_per_slot)} gross, {fmt_usd(b.net_reward)} net; stake {fmt_usd(b.stake_per_slot)}")
        print(f"  storage proofs: {'yes (v2 torrent, ' + str(total) + ' blocks)' if total else 'no (v1 torrent)'}")
        print("  status Pending: waiting for curator approval")
    elif a.cmd == "topup":
        amt = _usd(a.amount)
        hub.ensure_allowance(amt)
        hub.send(hub.c.functions.topUp(a.bounty, amt))
        print(f"topped up bounty {a.bounty}; reward per slot now {fmt_usd(hub.bounty(a.bounty).reward_per_slot)}")
    elif a.cmd == "withdraw":
        hub.send(hub.c.functions.withdrawRemainder(a.bounty))
        print(f"remainder of bounty {a.bounty} withdrawn")
    elif a.cmd == "list":
        for b in hub.bounties():
            print(f"#{b.id} {b.status:8} {b.infohash20.hex()} replicas={b.replicas} epochs={b.settled_epochs}/{b.epochs} "
                  f"balance={fmt_usd(b.balance)}")


# ---------------------------------------------------------------------- miner

def _slot_torrent(b, torrent_uri: str | None, cache: str | None):
    """The torrent a miner will seed: the bounty's own, or for per-file bounties one they name."""
    if not b.per_file:
        return fetch_torrent(b.meta_uri, b.infohash20, cache)
    if not torrent_uri:
        sys.exit("per-file bounty: pass --torrent-uri, the .torrent you seed (any torrent containing the file)")
    meta = fetch_torrent(torrent_uri, None, cache)
    if torrent.find_file(meta, b.file_root) is None:
        sys.exit("that torrent does not contain the bounty's file")
    return meta


def _check(hub: Hub, bid: int, endpoint: str, k: int, cache: str | None, torrent_uri: str | None = None) -> bool:
    b = hub.bounty(bid)
    meta = _slot_torrent(b, torrent_uri, cache)
    host, port = parse_endpoint(endpoint)
    if meta.is_v2:
        r = asyncio.run(probe_v2(host, port, meta, n_blocks=64, timing_rounds=8, max_excess_ms=150,
                                 only_root=b.file_root))
    else:
        r = asyncio.run(probe(host, port, meta, k=k))
    print(json.dumps(r.to_dict(), indent=1))
    if r.ok:
        unit = "random 16 KiB blocks with merkle proofs" if meta.is_v2 else "random pieces"
        print(f"PASS: {endpoint} served {len(r.pieces)} {unit} correctly in {r.transfer_ms} ms")
        if r.excess_ms is not None:
            print(f"      random reads: {r.excess_ms:.1f} ms beyond the round trip (limit 150 ms)")
    else:
        print(f"FAIL: {r.reason} {r.detail}")
        hints = {
            "connect": "Is the port open from the internet? Check firewall and router port forwarding.",
            "incomplete": "Your client does not have every piece yet. Wait until it shows 100% / seeding.",
            "infohash": "This endpoint is seeding a different torrent.",
            "choked": "Your client is not uploading to new peers. Raise upload slots or remove upload limits.",
            "timeout": "Upload is too slow. You need about 2 MB/s of upload for probes to pass.",
            "slow_random_access": "Random reads are too slow. Serve from a local disk, not a network mount or a remote proxy.",
            "no_v2": "Your client does not answer BitTorrent v2 hash requests. Use libtorrent 2.x based clients (qBittorrent 4.4+).",
        }
        if r.reason in hints:
            print("hint:", hints[r.reason])
    return r.ok


# Sealed slots: the endpoint and its salt stay in a local state file; only the commitment is on chain.

def _state_load(path: str) -> dict:
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def _state_save(path: str, st: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(st, f, indent=1)


def seal_due(hub: Hub, state_path: str, log=print) -> int:
    """For every sealed slot of ours, post the endpoint to members of this epoch's committee who
    have not received it yet. Returns the number of transactions sent."""
    entries = _state_load(state_path).get(hub.address.lower(), {})
    chain_id = hub.w3.eth.chain_id
    sent = 0
    for key, e in entries.items():
        bid, slot = (int(x) for x in key.split(":"))
        b = hub.bounty(bid)
        if b.status != "Active":
            continue
        s = hub.slots(bid)[slot]
        if s.miner.lower() != hub.me.lower() or not s.sealed:
            continue
        epoch = b.epoch_at(hub.now())
        committee = hub.committee(bid, epoch)
        if not committee:
            continue
        done = hub.sealed_recipients(bid, slot, epoch, hub.me)
        recips, missing = [], []
        for c in committee:
            if c.lower() in done:
                continue
            k = hub.kem_key(c)
            (recips.append((c, k)) if k else missing.append(c))
        if missing:
            log(f"bounty {bid} epoch {epoch}: {len(missing)} committee member(s) have no ML-KEM key yet")
        if not recips:
            continue
        to, blobs = pq.seal_for(recips, e["endpoint"], bytes.fromhex(e["salt"]), chain_id, hub.address, bid, slot, epoch)
        hub.send(hub.c.functions.sealEndpoint(bid, slot, epoch, to, blobs))
        sent += 1
        log(f"bounty {bid} slot {slot} epoch {epoch}: endpoint sealed to {len(to)} committee member(s)")
    return sent


def cmd_get(a):
    """Private download of a bounty's model (or any .torrent): nothing reveals who is downloading what."""
    import tempfile
    from .chain import fetch_torrent, resolve_uri
    from .downloader import PrivateDownloader
    if not net.enabled() and not a.allow_clearnet:
        sys.exit("private download needs --nym socks5h://127.0.0.1:1080 (a Nym SOCKS5 client). "
                 "Use --allow-clearnet to download in the open instead.")
    peers: list[tuple[str, int]] = []
    for p_ in a.peer:
        h, _, port = p_.rpartition(":")
        peers.append((h, int(port)))
    if a.target.isdigit():
        hub = _hub(a)
        b = hub.bounty(int(a.target))
        meta = fetch_torrent(b.meta_uri, None if b.per_file else b.infohash20, a.cache)
        # public slots list their endpoint on chain: fetch from those miners too (sealed ones stay hidden)
        for s_ in hub.slots(b.id):
            if s_.taken and not s_.sealed and s_.endpoint and not b.per_file:
                h, _, port = s_.endpoint.rpartition(":")
                peers.append((h, int(port)))
        print(f"bounty #{b.id}: {meta.name} ({b.size_bytes / 1e9:.1f} GB); .torrent matches the chain", file=sys.stderr)
        raw = (Path(a.cache) / f"{meta.infohash_hex}.torrent").read_bytes()
    else:
        raw = None
    tdir = tempfile.mkdtemp(prefix="seedstake-get-")
    tpath = os.path.join(tdir, "model.torrent")
    if raw is None:
        src = a.target
        if src.startswith(("http://", "https://", "gnfd://")):
            data = net.http_get(resolve_uri(src), timeout=180)
        else:
            data = open(src, "rb").read()
        open(tpath, "wb").write(data)
    else:
        open(tpath, "wb").write(raw)
    os.makedirs(a.dir, exist_ok=True)
    d = PrivateDownloader(net.proxy(), a.dir)
    d.add(tpath, peers)
    mode = f"private, through {net.proxy()}" if net.proxy() else "IN THE OPEN (no proxy)"
    print(f"downloading {mode}; {len(peers)} known peers; DHT, uTP, UPnP and incoming connections off", file=sys.stderr)
    last = [0.0]

    def progress(st):
        if time.time() - last[0] > 5:
            last[0] = time.time()
            print(f"{st.progress * 100:5.1f}%  {st.download_rate / 1e6:6.2f} MB/s  peers {st.num_peers}", file=sys.stderr)

    ok = d.wait(a.timeout, progress)
    d.close()
    if not ok:
        sys.exit("download did not finish in time")
    print(f"done: {a.dir} (every piece checked against the torrent's hashes)")


def cmd_api(a):
    """Private inference: anonymous tokens, sealed requests, everything through Nym."""
    from . import api, blind
    w3 = api.w3_for(a.rpc)
    vault, registry = api.contracts(w3, a.vault, a.registry)
    key = load_key(a.key_file)
    acct = Account.from_key(key) if key else None
    need = lambda: acct or sys.exit("this command needs --key-file or SEEDSTAKE_KEY")  # noqa: E731
    if vault is None:
        sys.exit("missing --vault (or SEEDSTAKE_VAULT)")
    if a.cmd == "mcp":
        from . import mcp
        mcp.require_private_network(a.allow_clearnet)
        c = api.Client(w3, vault, registry, a.wallet)
        print(f"MCP server for {a.model} on stdio; {c.balance} tokens in {a.wallet}", file=sys.stderr)
        mcp.Server(c, a.model, a.issuer).serve()
        return
    if a.cmd == "issuer-init":
        need()
        kid = a.key_id if a.key_id is not None else int(time.time())
        k = blind.IssuerKey.generate(kid)
        now = w3.eth.get_block("latest")["timestamp"]
        api.send(w3, acct, vault.functions.addKey(kid, k.modulus, _usd(a.value), now + int(a.days * 86400),
                                                  now + int((a.days + a.redeem_days) * 86400)))
        keys = json.load(open(a.keys)) if os.path.exists(a.keys) else []
        keys.append(k.to_json())
        fd = os.open(a.keys, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(keys, f)
        print(f"key {kid}: tokens worth {a.value} USD, issued for {a.days} days; private key in {a.keys}")
    elif a.cmd == "issuer":
        keys = [blind.IssuerKey.from_json(j) for j in json.load(open(a.keys))]
        api.Issuer(w3, vault, keys, a.ledger, trial_account=a.trial_account, trial_count=a.trial_count,
                   trial_bits=a.trial_bits).serve(a.host, a.port)
        print(f"issuer on {a.host}:{a.port}; reach it through Nym")
        _forever()
    elif a.cmd == "register":
        need()
        kem = pq.KemKeys.load_or_create(a.kem_file)
        tok = w3.eth.contract(address=registry.functions.token().call(), abi=load_artifact("MockUSD")["abi"])
        api.send(w3, acct, tok.functions.approve(registry.address, registry.functions.stakeAmount().call()))
        att = bytes.fromhex(a.attestation[2:]) if a.attestation else b"\x00" * 32
        api.send(w3, acct, registry.functions.register(api.model_id(a.model), a.endpoint, kem.ek, att))
        print(f"registered {acct.address} for {a.model} at {a.endpoint}")
    elif a.cmd == "node":
        need()
        try:
            node = api.Node(w3, vault, pq.KemKeys.load(a.kem_file), acct.address, a.backend, a.spent, a.model,
                            backend_model=a.backend_model, allow_remote_backend=a.allow_remote_backend)
        except ValueError as e:
            sys.exit(str(e))
        node.serve(a.host, a.port)
        print(f"node for {a.model} on {a.host}:{a.port} (backend: {a.backend})")
        last = time.time()
        while True:
            time.sleep(5)
            if a.redeem_every and time.time() - last > a.redeem_every:
                last = time.time()
                for h in node.redeem(acct):
                    print("redeemed in", h)
    elif a.cmd == "redeem":
        need()
        node = api.Node(w3, vault, pq.KemKeys.load(a.kem_file), acct.address, "echo", a.spent, "")
        print("\n".join(node.redeem(acct)) or "nothing to redeem")
    else:
        c = api.Client(w3, vault, registry, a.wallet)
        if a.cmd == "deposit":
            need()
            if a.mint:  # testnet only: the test token lets anyone mint
                tok = w3.eth.contract(address=vault.functions.token().call(), abi=load_artifact("MockUSD")["abi"])
                api.send(w3, acct, tok.functions.mint(acct.address, _usd(a.amount)))
            rc = c.deposit(acct, _usd(a.amount))
            print(f"deposited {a.amount} USD in {rc.transactionHash.hex()}")
        elif a.cmd == "trial":
            print(f"got {c.trial(a.issuer)} free trial tokens; {c.balance} in {a.wallet}")
        elif a.cmd == "buy":
            need()
            print(f"bought {c.buy(acct, a.issuer, a.count)} tokens; {c.balance} in {a.wallet}")
        elif a.cmd == "ask":
            out = c.ask(a.model, {"model": a.model, "messages": [{"role": "user", "content": a.prompt}]}, a.require_tee)
            print(out["choices"][0]["message"]["content"])
            print(f"[{out['seedstake']['ms']} ms; {c.balance} tokens left]", file=sys.stderr)
        elif a.cmd == "proxy":
            c.proxy(a.model, a.host, a.port, a.require_tee)
            print(f"OpenAI-compatible endpoint at http://{a.host}:{a.port}/v1 for {a.model}; requests go out privately")
            _forever()


def _forever():
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


def cmd_miner(a):
    if a.cmd == "seed":
        from .seeder import Seeder
        s = Seeder(listen=a.listen, public=not (a.private or a.sealed), announce=not a.sealed)
        s.add(a.torrent, a.dir)
        mode = "sealed: no DHT, no trackers; only committees you sealed to can find you" if a.sealed else "public"
        print(f"seeding on port {s.port} ({mode}); Ctrl-C to stop")
        try:
            while True:
                for line in s.status_lines():
                    print(line)
                time.sleep(30)
        except KeyboardInterrupt:
            s.close()
        return
    hub = _hub(a, need_key=a.cmd in ("join", "status", "claim", "leave", "prove", "seal"))
    if a.cmd == "jobs":
        for b in hub.bounties("Active"):
            free = sum(1 for s in hub.slots(b.id) if not s.taken)
            name = b.meta_uri
            if b.per_file:
                name = f"[file {b.infohash.hex()[:12]}, seed any torrent containing it]"
            else:
                try:
                    name = fetch_torrent(b.meta_uri, b.infohash20, a.cache).name
                except Exception:
                    pass
            print(f"#{b.id} {name}  {b.size_bytes / 1e9:.1f} GB  free {free}/{b.replicas}  "
                  f"net {fmt_usd(b.net_reward)}/epoch ({b.epoch_length // 86400 or b.epoch_length}{'d' if b.epoch_length >= 86400 else 's'})  "
                  f"stake {fmt_usd(b.stake_per_slot)}  epochs left {b.epochs - b.settled_epochs}")
    elif a.cmd == "check":
        sys.exit(0 if _check(hub, a.bounty, a.endpoint, a.k, a.cache, a.torrent_uri) else 1)
    elif a.cmd == "join":
        b = hub.bounty(a.bounty)
        tmeta = _slot_torrent(b, a.torrent_uri, a.cache) if b.per_file else None
        if not a.skip_check and not _check(hub, a.bounty, a.endpoint, 2, a.cache, a.torrent_uri):
            sys.exit("self-check failed; fix it before staking (or --skip-check)")
        slots = hub.slots(a.bounty)
        slot = a.slot if a.slot is not None else next((s.index for s in slots if not s.taken), None)
        if slot is None:
            sys.exit("no free slot")
        hub.ensure_allowance(b.stake_per_slot)
        t_ih, t_uri = (tmeta.infohash_bytes32, a.torrent_uri) if tmeta else (b"\x00" * 32, "")
        if a.public_endpoint:
            hub.send(hub.c.functions.join(a.bounty, slot, a.endpoint, t_ih, t_uri))
        else:
            salt = os.urandom(32)
            st = _state_load(a.state)
            st.setdefault(hub.address.lower(), {})[f"{a.bounty}:{slot}"] = {"endpoint": a.endpoint, "salt": salt.hex()}
            _state_save(a.state, st)  # before the transaction: losing the salt would make the slot unprovable
            hub.send(hub.c.functions.joinSealed(a.bounty, slot, pq.endpoint_commit(a.endpoint, salt), t_ih, t_uri))
        s = hub.c.functions.getSlot(a.bounty, slot).call()
        how = "public endpoint" if a.public_endpoint else f"sealed endpoint (salt in {a.state})"
        print(f"joined bounty {a.bounty} slot {slot} with a {how}; earning from epoch {s[1]}; stake {fmt_usd(b.stake_per_slot)}")
        if not a.public_endpoint:
            seal_due(hub, a.state)
            print("keep `miner seal --watch 300` running: each epoch's new committee needs the endpoint")
    elif a.cmd == "seal":
        while True:
            seal_due(hub, a.state)
            if not a.watch:
                break
            time.sleep(a.watch)
    elif a.cmd == "prove":
        b = hub.bounty(a.bounty)
        if not b.has_storage_proofs:
            sys.exit("this bounty has no storage commitment (v1 torrent)")
        mine = next((s for s in hub.slots(a.bounty) if s.taken and s.miner.lower() == hub.me.lower()), None)
        if mine is None:
            sys.exit("you have no slot in this bounty")
        slot = mine.index
        meta = (fetch_torrent(mine.torrent_uri, mine.torrent[:20], a.cache) if b.per_file
                else fetch_torrent(b.meta_uri, b.infohash20, a.cache))
        single = len(meta.files) == 1 and meta.files[0][0] == meta.name

        def read(path, off, n):
            full = os.path.join(a.dir, meta.name) if single else os.path.join(a.dir, meta.name, *path.split("/"))
            with open(full, "rb") as fh:
                fh.seek(off)
                return fh.read(n)

        want = hub.storage_challenge(a.bounty, b.settled_epochs, slot)
        proofs = []
        for g in want:
            if b.per_file:  # the commitment covers one file: global block = block within it
                fi, bi = torrent.find_file(meta, b.file_root), g
                start, index, cpath = 0, 0, []
            else:
                fi, bi = torrent.locate_block(meta, g)
                start, index, cpath = torrent.content_entries(meta)[fi][2], fi, torrent.content_path(meta, fi)
            data, path = torrent.block_proof(meta, fi, bi, read)
            f = meta.v2_files[fi]
            proofs.append((f.root, f.length, start, index, cpath, path, data))
        hub.send(hub.c.functions.proveStorage(a.bounty, slot, proofs))
        print(f"storage proven for bounty {a.bounty} slot {slot} epoch {b.settled_epochs} ({len(proofs)} blocks)")
    elif a.cmd == "status":
        me = hub.me
        print(f"miner {me}  claimable {fmt_usd(hub.claimable(me))}")
        for b in hub.bounties():
            for s in hub.slots(b.id):
                if s.taken and s.miner.lower() == me.lower():
                    print(f"  bounty #{b.id} slot {s.index} {s.public_label} strikes={s.strikes} soft={s.soft_strikes} leaving={s.leaving} "
                          f"epoch {b.settled_epochs}/{b.epochs} status={b.status}")
    elif a.cmd == "claim":
        amt = hub.claimable(hub.me)
        hub.send(hub.c.functions.claim())
        print(f"claimed {fmt_usd(amt)}")
    elif a.cmd == "leave":
        slot = next((s.index for s in hub.slots(a.bounty) if s.taken and s.miner.lower() == hub.me.lower()), None)
        if slot is None:
            sys.exit("you have no slot in this bounty")
        hub.send(hub.c.functions.requestLeave(a.bounty, slot))
        print(f"leaving bounty {a.bounty} after the current epoch settles")


# ---------------------------------------------------------------------- verifier

def _verifier(a) -> Verifier:
    hub = _hub(a, need_key=True)
    cfg = VerifierConfig(k=a.k, pass_ratio=a.pass_ratio, min_rounds=a.min_rounds, subnet_rule=not a.no_subnet_rule,
                         interval=a.interval, jitter=a.jitter, min_rate=a.min_rate, mode=a.mode, v2_blocks=a.v2_blocks,
                         timing_rounds=a.timing_rounds, max_excess_ms=None if a.max_excess_ms <= 0 else a.max_excess_ms,
                         kem_path=a.kem_file, probe_via_nym=a.probe_via_nym)
    return Verifier(hub, a.db, a.cache, a.reports, cfg)


def cmd_verifier(a):
    v = _verifier(a)
    if a.cmd == "register":
        v.register()
    elif a.cmd == "exit":
        v.hub.send(v.hub.c.functions.exitVerifier())
        print("left the verifier set; stake unlocks after the unbonding period")
    elif a.cmd == "withdraw":
        v.hub.send(v.hub.c.functions.withdrawVerifierStake())
        print("verifier stake withdrawn")
    elif a.cmd == "round":
        asyncio.run(v.run_round())
    elif a.cmd == "vote":
        v.vote_due()
    elif a.cmd == "settle":
        v.settle_due()
    elif a.cmd == "run":
        v.serve_reports(port=a.port)
        print(f"verifier {v.hub.me} running; reports on :{a.port}/reports/<bounty>/<epoch>")
        asyncio.run(v.run_forever())


# ---------------------------------------------------------------------- relay

def cmd_relay(a):
    from .relay import Relayer
    hub = _hub(a, need_key=True)
    r = Relayer(hub)
    r.serve(a.host, a.port)
    print(f"relayer {hub.me} for hub {hub.address} on {a.host}:{a.port}; POST /relay, GET /health")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


# ---------------------------------------------------------------------- index

def cmd_index(a):
    hub = Hub(a.rpc, a.hub) if a.hub else None
    idx = asyncio.run(index_mod.build(a.catalog, hub=hub, use_trackers=not a.no_trackers))
    j, h = index_mod.write(idx, a.out)
    for m in idx["models"]:
        print(f"{m['verified_full_copies']:>3} copies  {m['name']}")
    print(f"wrote {j} and {h}")


# ---------------------------------------------------------------------- parser

def main(argv=None):
    p = argparse.ArgumentParser(prog="seedstake", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rpc", default=DEFAULT_RPC)
    p.add_argument("--hub", default=DEFAULT_HUB)
    p.add_argument("--key-file")
    p.add_argument("--cache", default=os.path.expanduser("~/.seedstake/torrents"))
    p.add_argument("--nym", default=os.environ.get("SEEDSTAKE_SOCKS"), metavar="SOCKS_URL",
                   help="route all RPC, downloads and tracker traffic through this Nym SOCKS5 client")
    p.add_argument("--ledger", help="write every outbound connection and its route to this JSON file")
    g = p.add_subparsers(dest="group", required=True)

    ad = g.add_parser("admin").add_subparsers(dest="cmd", required=True)
    d = ad.add_parser("deploy")
    d.add_argument("--token", help="existing stablecoin address; omit to deploy MockUSD")
    d.add_argument("--treasury")
    gr = ad.add_parser("grant", help="grant the curator role")
    gr.add_argument("account")
    cu = ad.add_parser("curate")
    cu.add_argument("bounty", type=int)
    cu.add_argument("--torrent", help="the bounty's .torrent, checked against the chain before approving")
    cu.add_argument("--reject", action="store_true")
    pa = ad.add_parser("params")
    for name, typ, default in [("--fee-bps", int, 1000), ("--verifier-share-bps", int, 5000), ("--quorum-bps", int, 6667),
                               ("--stake-bps", int, 20000), ("--miss-penalty-bps", int, 1000), ("--committee-size", int, 5),
                               ("--min-reveals", int, 3), ("--max-strikes", int, 2), ("--max-soft-strikes", int, 3),
                               ("--proof-blocks", int, 2), ("--commit-window", int, 12 * 3600),
                               ("--reveal-window", int, 12 * 3600), ("--min-epoch", int, 3600),
                               ("--max-epoch", int, 31 * 86400), ("--unbonding", int, 35 * 86400)]:
        pa.add_argument(name, type=typ, default=default)
    pa.add_argument("--verifier-stake", default="1000")
    ad.add_parser("fees")

    sp = g.add_parser("sponsor").add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("create")
    c.add_argument("torrent")
    c.add_argument("--meta-uri", help="where verifiers fetch the .torrent (https://...); default file:// path")
    c.add_argument("--replicas", type=int, default=5)
    c.add_argument("--epochs", type=int, default=12)
    c.add_argument("--epoch-length", type=int, default=30 * 86400)
    c.add_argument("--budget", required=True, help="in USD, e.g. 10000")
    c.add_argument("--file", help="per-file bounty: path of one file inside this v2 torrent (e.g. a weight shard)")
    t = sp.add_parser("topup")
    t.add_argument("bounty", type=int)
    t.add_argument("amount")
    w = sp.add_parser("withdraw")
    w.add_argument("bounty", type=int)
    sp.add_parser("list")

    mi = g.add_parser("miner").add_subparsers(dest="cmd", required=True)
    mi.add_parser("jobs")
    ch = mi.add_parser("check")
    ch.add_argument("bounty", type=int)
    ch.add_argument("--endpoint", required=True)
    ch.add_argument("--k", type=int, default=2)
    ch.add_argument("--torrent-uri", help="per-file bounties: the .torrent you seed")
    j = mi.add_parser("join")
    j.add_argument("bounty", type=int)
    j.add_argument("--endpoint", required=True, help="public host:port of your BT client")
    j.add_argument("--slot", type=int)
    j.add_argument("--skip-check", action="store_true")
    j.add_argument("--torrent-uri", help="per-file bounties: the .torrent you seed (file://, http://, https://)")
    j.add_argument("--public-endpoint", action="store_true",
                   help="write the endpoint on chain in the clear (default: sealed with ML-KEM to each committee)")
    j.add_argument("--state", default=os.path.expanduser("~/.seedstake/miner-state.json"))
    se = mi.add_parser("seal", help="post your sealed endpoint to this epoch's committee")
    se.add_argument("--state", default=os.path.expanduser("~/.seedstake/miner-state.json"))
    se.add_argument("--watch", type=float, default=0, help="repeat every N seconds")
    s = mi.add_parser("seed")
    s.add_argument("torrent")
    s.add_argument("--dir", required=True, help="folder that holds (or will hold) the files")
    s.add_argument("--listen", default="0.0.0.0:6881")
    s.add_argument("--private", action="store_true", help="no DHT/UPnP (for local tests)")
    s.add_argument("--sealed", action="store_true", help="never announce: no DHT, no trackers, no port mapping")
    pr = mi.add_parser("prove", help="submit this epoch's on-chain storage proof (v2 bounties)")
    pr.add_argument("bounty", type=int)
    pr.add_argument("--dir", required=True, help="folder that holds the torrent's files")
    mi.add_parser("status")
    mi.add_parser("claim")
    lv = mi.add_parser("leave")
    lv.add_argument("bounty", type=int)

    ve = g.add_parser("verifier").add_subparsers(dest="cmd", required=True)
    for name in ("register", "exit", "withdraw", "run", "round", "vote", "settle"):
        x = ve.add_parser(name)
        x.add_argument("--db", default=os.path.expanduser("~/.seedstake/verifier.db"))
        x.add_argument("--reports", default=os.path.expanduser("~/.seedstake/reports"))
        x.add_argument("--k", type=int, default=2)
        x.add_argument("--pass-ratio", type=float, default=0.9)
        x.add_argument("--min-rounds", type=int, default=4)
        x.add_argument("--min-rate", type=float, default=2_000_000.0)
        x.add_argument("--interval", type=float, default=6 * 3600)
        x.add_argument("--jitter", type=float, default=2 * 3600)
        x.add_argument("--no-subnet-rule", action="store_true", help="allow slots on one /24 (local tests only)")
        x.add_argument("--port", type=int, default=8787)
        x.add_argument("--mode", choices=["auto", "v1", "v2"], default="auto")
        x.add_argument("--v2-blocks", type=int, default=64)
        x.add_argument("--timing-rounds", type=int, default=8)
        x.add_argument("--max-excess-ms", type=float, default=150.0, help="0 to only record timing")
        x.add_argument("--kem-file", default=os.path.expanduser("~/.seedstake/verifier-kem.json"),
                       help="ML-KEM-768 key pair (created if missing) for opening sealed endpoints")
        x.add_argument("--probe-via-nym", action="store_true",
                       help="send peer probes through the mixnet too (data still verified; timing test skipped)")

    gt = g.add_parser("get", help="download a bounty's model privately (everything through Nym)")
    gt.add_argument("target", help="bounty id, .torrent file, or URL (https:// or gnfd://)")
    gt.add_argument("--dir", required=True, help="where to save the model")
    gt.add_argument("--peer", action="append", default=[], help="extra peer host:port (repeatable)")
    gt.add_argument("--timeout", type=float, default=7 * 86400)
    gt.add_argument("--cache", default=os.path.expanduser("~/.seedstake/torrents"))
    gt.add_argument("--allow-clearnet", action="store_true", help="download without a proxy (not private)")

    ap = g.add_parser("api", help="private inference on open models").add_subparsers(dest="cmd", required=True)
    home = os.path.expanduser("~/.seedstake")
    for name in ("issuer-init", "issuer", "register", "node", "redeem", "deposit", "buy", "trial", "ask", "proxy", "mcp"):
        x = ap.add_parser(name)
        x.add_argument("--vault", default=os.environ.get("SEEDSTAKE_VAULT"))
        x.add_argument("--registry", default=os.environ.get("SEEDSTAKE_REGISTRY"))
        if name in ("issuer-init", "issuer"):
            x.add_argument("--keys", default=f"{home}/issuer-keys.json")
        if name == "issuer-init":
            x.add_argument("--value", default="0.01", help="USD per token")
            x.add_argument("--days", type=float, default=30, help="how long the key issues tokens")
            x.add_argument("--redeem-days", type=float, default=30, help="extra time to redeem after that")
            x.add_argument("--key-id", type=int)
        if name == "issuer":
            x.add_argument("--ledger", default=f"{home}/issuer-ledger.json")
            x.add_argument("--trial-account", help="sponsor account whose vault deposit pays for anonymous trial tokens")
            x.add_argument("--trial-count", type=int, default=3)
            x.add_argument("--trial-bits", type=int, default=22, help="proof-of-work difficulty for a trial (22 = a few seconds in a browser)")
        if name in ("issuer", "node", "proxy"):
            x.add_argument("--host", default="127.0.0.1")
        if name in ("register", "node", "redeem"):
            x.add_argument("--kem-file", default=f"{home}/node-kem.json")
        if name in ("register", "node", "ask", "proxy", "mcp"):
            x.add_argument("--model", required=True, help="model name, e.g. Qwen2.5-0.5B-Instruct")
        if name == "register":
            x.add_argument("--endpoint", required=True, help="URL clients reach this node at")
            x.add_argument("--attestation", help="0x hash of a TEE remote-attestation report")
        if name in ("node", "redeem"):
            x.add_argument("--spent", default=f"{home}/node-spent.json")
        if name == "node":
            x.add_argument("--backend", default="echo", help="OpenAI-compatible URL of a local model server "
                           "(e.g. http://127.0.0.1:11434/v1 for Ollama), or 'echo'")
            x.add_argument("--backend-model", help="the backend's own name for the model (Ollama: qwen2.5:0.5b)")
            x.add_argument("--allow-remote-backend", action="store_true",
                           help="allow a backend on another host (decrypted prompts then cross the network)")
            x.add_argument("--redeem-every", type=float, default=3600)
        if name == "mcp":
            x.add_argument("--issuer", help="issuer URL, for free trial tokens when the wallet runs out")
            x.add_argument("--allow-clearnet", action="store_true", help="run without a Nym proxy (not private)")
        if name in ("deposit", "buy", "trial", "ask", "proxy", "mcp"):
            x.add_argument("--wallet", default=f"{home}/credits.json")
        if name == "deposit":
            x.add_argument("amount")
            x.add_argument("--mint", action="store_true", help="testnet: mint the test USD first")
        if name in ("buy", "trial"):
            x.add_argument("--issuer", required=True)
        if name == "buy":
            x.add_argument("--count", type=int, default=100)
        if name == "ask":
            x.add_argument("prompt")
        if name in ("ask", "proxy"):
            x.add_argument("--require-tee", action="store_true", help="only nodes with an attestation")
        x.add_argument("--port", type=int, default={"issuer": 8791, "node": 8792, "proxy": 8000}.get(name, 0))

    rl = g.add_parser("relay", help="forward signed web transactions (ERC-2771)")
    rl.add_argument("--host", default="0.0.0.0")
    rl.add_argument("--port", type=int, default=8790)

    ix = g.add_parser("index").add_subparsers(dest="cmd", required=True)
    b = ix.add_parser("build")
    b.add_argument("catalog")
    b.add_argument("--out", default="index-out")
    b.add_argument("--no-trackers", action="store_true")

    a = p.parse_args(argv)
    if getattr(a, "db", None):
        os.makedirs(os.path.dirname(os.path.abspath(a.db)), exist_ok=True)
    if a.nym:
        net.configure(a.nym)
        net.arm_tripwire()  # anything that tries to go around the proxy is refused and logged
        print(f"routing RPC, downloads and tracker traffic through {net.proxy()} (bypass tripwire armed)", file=sys.stderr)
    try:
        {"admin": cmd_admin, "sponsor": cmd_sponsor, "miner": cmd_miner, "verifier": cmd_verifier, "index": cmd_index,
         "relay": cmd_relay, "get": cmd_get, "api": cmd_api}[a.group](a)
    finally:
        net.disarm_tripwire()
        if a.ledger:
            s = net.write_ledger(a.ledger)
            print(f"connection ledger: {s['via_nym']} via Nym, {s['direct']} direct, {s['exception']} declared exceptions, "
                  f"{s['blocked']} blocked -> {a.ledger}", file=sys.stderr)


if __name__ == "__main__":
    main()
