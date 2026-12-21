"""Verifier node.

Anyone can run one: stake with `register`, then the daemon
  1. probes every occupied slot of every bounty whose current committee includes it,
  2. after the epoch ends, commits a hash of its pass/fail bitmap and report,
  3. reveals the bitmap in the reveal window (a missing reveal costs part of the stake),
  4. settles epochs whose windows have closed, and publishes full reports over HTTP.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import secrets
import socket
import sqlite3
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from web3 import Web3

from . import pq
from .chain import Bounty, Hub, Slot, fetch_torrent
from .peerwire import parse_endpoint, probe, probe_v2

SCHEMA = """
CREATE TABLE IF NOT EXISTS probes (
  id INTEGER PRIMARY KEY,
  bounty INTEGER NOT NULL,
  epoch INTEGER NOT NULL,
  slot INTEGER NOT NULL,
  miner TEXT NOT NULL,
  endpoint TEXT NOT NULL,
  chain_ts INTEGER NOT NULL,
  ok INTEGER NOT NULL,
  reason TEXT NOT NULL,
  record TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS probes_be ON probes(bounty, epoch);
CREATE TABLE IF NOT EXISTS votes (
  bounty INTEGER NOT NULL,
  epoch INTEGER NOT NULL,
  pass_mask INTEGER NOT NULL,
  report_hash TEXT NOT NULL,
  salt TEXT NOT NULL,
  commit_tx TEXT,
  reveal_tx TEXT,
  PRIMARY KEY (bounty, epoch)
);
"""


@dataclass
class VerifierConfig:
    k: int = 2
    pass_ratio: float = 0.9
    min_rounds: int = 4
    concurrency: int = 8
    subnet_rule: bool = True
    min_rate: float = 2_000_000.0
    interval: float = 6 * 3600
    jitter: float = 2 * 3600
    auto_settle: bool = True
    mode: str = "auto"  # auto: v2 block proofs when the torrent has them, else v1 pieces
    v2_blocks: int = 64
    timing_rounds: int = 8
    max_excess_ms: float | None = 150.0  # random reads slower than this look like a relay
    kem_path: str | None = None  # ML-KEM-768 key file; created on first use, needed for sealed slots
    probe_via_nym: bool = False  # also send peer probes through the mixnet (skips the timing test)


def subnet_key(host: str) -> str:
    """/24 for IPv4, /48 for IPv6, after resolving names."""
    try:
        infos = socket.getaddrinfo(host, None)
        ip = ipaddress.ip_address(infos[0][4][0])
    except (OSError, ValueError, IndexError):
        return f"unresolved:{host}"
    if ip.version == 4:
        return str(ipaddress.ip_network(f"{ip}/24", strict=False))
    return str(ipaddress.ip_network(f"{ip}/48", strict=False))


def report_hash(records: list[dict]) -> bytes:
    canon = json.dumps(records, sort_keys=True, separators=(",", ":")).encode()
    return Web3.keccak(canon)


class Verifier:
    def __init__(self, hub: Hub, db_path: str, torrent_dir: str, report_dir: str, cfg: VerifierConfig | None = None):
        self.hub = hub
        self.cfg = cfg or VerifierConfig()
        self.torrent_dir = torrent_dir
        self.report_dir = Path(report_dir)
        self.report_dir.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.executescript(SCHEMA)
        self._meta_cache: dict[bytes, object] = {}
        self.kem = pq.KemKeys.load_or_create(self.cfg.kem_path) if self.cfg.kem_path else None
        self.log = print

    # ------------------------------------------------------------------ registry

    def register(self) -> None:
        stake = self.hub.c.functions.verifierStake().call()
        self.hub.ensure_allowance(stake)
        self.hub.send(self.hub.c.functions.registerVerifier())
        self.log(f"registered {self.hub.me} with stake {stake / 1e18:,.2f}")
        self.ensure_kem()

    def ensure_kem(self) -> None:
        """Publish our ML-KEM key so miners can seal their endpoints to us."""
        if self.kem is None:
            return
        on_chain = bytes(self.hub.c.functions.kemKeyHash(self.hub.me).call())
        if on_chain != Web3.keccak(self.kem.ek):
            self.hub.send(self.hub.c.functions.setKemKey(self.kem.ek))
            self.log("published ML-KEM-768 key for sealed endpoints")

    def resolve_endpoint(self, b: Bounty, s: Slot, epoch: int) -> str:
        """The slot's endpoint: public, or decrypted from what its miner sealed to us this epoch.
        Raises ValueError with a probe failure reason."""
        if not s.sealed:
            return s.endpoint
        if self.kem is None:
            raise ValueError("no_kem_key")
        blob = self.hub.sealed_blob(b.id, s.index, epoch, self.hub.me)
        if blob is None:
            raise ValueError("endpoint_not_sealed")
        try:
            return pq.open_endpoint(self.kem, blob, s.endpoint_commit, self.hub.w3.eth.chain_id, self.hub.address,
                                    b.id, s.index, epoch, self.hub.me)
        except ValueError:
            raise ValueError("endpoint_mismatch")

    # ------------------------------------------------------------------ probing

    def _meta(self, b: Bounty, s: Slot | None = None):
        """The torrent to probe: the bounty's own, or for per-file bounties the slot's torrent."""
        if b.per_file:
            uri, ih = s.torrent_uri, s.torrent[:20]
        else:
            uri, ih = b.meta_uri, b.infohash20
        if ih not in self._meta_cache:
            self._meta_cache[ih] = fetch_torrent(uri, ih, self.torrent_dir)
        return self._meta_cache[ih]

    def _subnet_losers(self, slots: list[Slot], endpoints: dict[int, str]) -> set[int]:
        """Slots that share a subnet with an earlier-seated slot of the same bounty fail.
        Sealed endpoints are compared after decryption, so salting cannot hide a duplicate from us."""
        if not self.cfg.subnet_rule:
            return set()
        seen: dict[str, Slot] = {}
        losers: set[int] = set()
        for s in sorted(slots, key=lambda s: (s.active_from, s.index)):
            if s.index not in endpoints:
                continue
            try:
                host, _ = parse_endpoint(endpoints[s.index])
            except ValueError:
                continue
            key = subnet_key(host)
            if key in seen:
                losers.add(s.index)
            else:
                seen[key] = s
        return losers

    async def probe_one(self, host: str, port: int, meta, only_root: bytes | None = None):
        use_v2 = only_root is not None or self.cfg.mode == "v2" or (self.cfg.mode == "auto" and meta.is_v2)
        if use_v2:
            return await probe_v2(host, port, meta, n_blocks=self.cfg.v2_blocks, min_rate=self.cfg.min_rate,
                                  timing_rounds=self.cfg.timing_rounds, max_excess_ms=self.cfg.max_excess_ms,
                                  only_root=only_root, via_proxy=self.cfg.probe_via_nym)
        return await probe(host, port, meta, k=self.cfg.k, min_rate=self.cfg.min_rate, via_proxy=self.cfg.probe_via_nym)

    async def run_round(self) -> list[dict]:
        """One probe of every occupied slot in every bounty whose current committee includes us."""
        ts = self.hub.now()
        me = self.hub.me
        jobs = []
        for b in self.hub.bounties("Active"):
            epoch = b.epoch_at(ts)
            if not self.hub.in_committee(b.id, epoch, me):
                continue
            slots = [s for s in self.hub.slots(b.id) if s.taken]
            if not slots:
                continue
            endpoints: dict[int, str] = {}
            unsealed: dict[int, str] = {}
            for s in slots:
                try:
                    endpoints[s.index] = self.resolve_endpoint(b, s, epoch)
                except ValueError as e:
                    unsealed[s.index] = str(e)
            losers = self._subnet_losers(slots, endpoints)
            for s in slots:
                try:
                    meta = self._meta(b, s)
                except Exception as e:
                    meta = None
                    self.log(f"bounty {b.id} slot {s.index}: cannot load torrent: {e}")
                    if not b.per_file:
                        break  # the bounty's own torrent is missing: skip the bounty this round
                jobs.append((b, epoch, s, meta, s.index in losers, endpoints.get(s.index), unsealed.get(s.index)))
        sem = asyncio.Semaphore(self.cfg.concurrency)

        async def one(b, epoch, s, meta, loser, endpoint, unsealed_reason):
            label = s.public_label  # reports are published: never write a sealed endpoint into them
            if unsealed_reason:
                rec = {"ok": False, "reason": unsealed_reason, "pieces": []}
            elif loser:
                rec = {"ok": False, "reason": "same_subnet", "pieces": []}
            elif meta is None:  # per-file slot whose torrent cannot be fetched or does not match
                rec = {"ok": False, "reason": "torrent_unavailable", "pieces": []}
            else:
                try:
                    host, port = parse_endpoint(endpoint)
                except ValueError as e:
                    rec = {"ok": False, "reason": "bad_endpoint", "detail": str(e), "pieces": []}
                else:
                    async with sem:
                        r = await self.probe_one(host, port, meta, b.file_root)
                    rec = r.to_dict()
            rec.update({"bounty": b.id, "epoch": epoch, "slot": s.index, "miner": s.miner, "chain_ts": ts, "endpoint": label})
            if s.sealed and rec.get("detail"):
                rec["detail"] = rec["detail"].replace(endpoint or "\0", label)
            self.db.execute(
                "INSERT INTO probes(bounty, epoch, slot, miner, endpoint, chain_ts, ok, reason, record) VALUES (?,?,?,?,?,?,?,?,?)",
                (b.id, epoch, s.index, s.miner, label, ts, int(rec["ok"]), rec["reason"], json.dumps(rec, sort_keys=True)),
            )
            return rec

        out = await asyncio.gather(*(one(*j) for j in jobs))
        self.db.commit()
        for r in out:
            self.log(f"probe bounty={r['bounty']} epoch={r['epoch']} slot={r['slot']} {r['endpoint']} -> {r['reason']}")
        return list(out)

    # ------------------------------------------------------------------ voting

    def epoch_summary(self, b: Bounty, epoch: int) -> tuple[int, list[dict], dict[int, dict]]:
        slots = {s.index: s for s in self.hub.slots(b.id) if s.taken}
        rows = self.db.execute(
            "SELECT slot, miner, ok, record FROM probes WHERE bounty=? AND epoch=? ORDER BY id", (b.id, epoch)
        ).fetchall()
        records = [json.loads(r[3]) for r in rows]
        per_slot: dict[int, dict] = {}
        mask = 0
        for idx, s in slots.items():
            mine = [r for r in rows if r[0] == idx and r[1].lower() == s.miner.lower()]
            n = len(mine)
            ok = sum(r[2] for r in mine)
            ratio = ok / n if n else 0.0
            passed = n >= self.cfg.min_rounds and ratio >= self.cfg.pass_ratio
            per_slot[idx] = {"miner": s.miner, "rounds": n, "passed_rounds": ok, "ratio": round(ratio, 4), "pass": passed}
            if passed:
                mask |= 1 << idx
        return mask, records, per_slot

    def vote_due(self) -> list[tuple[str, int, int, int]]:
        """Commit or reveal for every bounty whose window is open. Returns (action, bounty, epoch, mask)."""
        done = []
        ts = self.hub.now()
        me = self.hub.me
        cw, rw = self.hub.windows()
        for b in self.hub.bounties("Active"):
            epoch = b.settled_epochs
            end = b.epoch_end(epoch)
            if ts < end or not self.hub.in_committee(b.id, epoch, me):
                continue
            row = self.db.execute(
                "SELECT pass_mask, report_hash, salt, commit_tx, reveal_tx FROM votes WHERE bounty=? AND epoch=?", (b.id, epoch)
            ).fetchone()
            if ts < end + cw and not self.hub.committed(b.id, epoch, me):
                mask, records, per_slot = self.epoch_summary(b, epoch)
                rh = report_hash(records)
                salt = secrets.token_bytes(32)
                report = {"bounty": b.id, "epoch": epoch, "verifier": me, "pass_mask": mask,
                          "report_hash": rh.hex(), "slots": per_slot, "probes": records}
                path = self.report_dir / str(b.id)
                path.mkdir(parents=True, exist_ok=True)
                (path / f"{epoch}.json").write_text(json.dumps(report, indent=1, sort_keys=True))
                # Save the salt before sending, so a crash between commit and reveal cannot cost the stake.
                self.db.execute("INSERT OR REPLACE INTO votes(bounty, epoch, pass_mask, report_hash, salt) VALUES (?,?,?,?,?)",
                                (b.id, epoch, mask, rh.hex(), salt.hex()))
                self.db.commit()
                c = self.hub.c.functions.commitmentOf(b.id, epoch, mask, rh, salt, me).call()
                rcpt = self.hub.send(self.hub.c.functions.commit(b.id, epoch, c))
                self.db.execute("UPDATE votes SET commit_tx=? WHERE bounty=? AND epoch=?", (rcpt.transactionHash.hex(), b.id, epoch))
                self.db.commit()
                self.log(f"committed bounty={b.id} epoch={epoch}")
                done.append(("commit", b.id, epoch, mask))
            elif end + cw <= ts < end + cw + rw and row and not self.hub.revealed(b.id, epoch, me):
                mask, rh_hex, salt_hex = row[0], row[1], row[2]
                rcpt = self.hub.send(self.hub.c.functions.reveal(b.id, epoch, mask, bytes.fromhex(rh_hex), bytes.fromhex(salt_hex)))
                self.db.execute("UPDATE votes SET reveal_tx=? WHERE bounty=? AND epoch=?", (rcpt.transactionHash.hex(), b.id, epoch))
                self.db.commit()
                self.log(f"revealed bounty={b.id} epoch={epoch} mask={mask:#b}")
                done.append(("reveal", b.id, epoch, mask))
        return done

    def settle_due(self) -> list[tuple[int, int]]:
        done = []
        ts = self.hub.now()
        grace = self.hub.grace()
        for b in self.hub.bounties("Active"):
            epoch = b.settled_epochs
            if ts >= b.epoch_end(epoch) + grace:
                try:
                    self.hub.send(self.hub.c.functions.settle(b.id))
                    self.log(f"settled bounty={b.id} epoch={epoch}")
                    done.append((b.id, epoch))
                except Exception as e:
                    self.log(f"settle bounty={b.id} failed: {e}")
        return done

    # ------------------------------------------------------------------ daemon

    async def run_forever(self) -> None:
        rng = secrets.SystemRandom()
        next_round = time.time()
        try:
            self.ensure_kem()
        except Exception as e:
            self.log(f"could not publish ML-KEM key: {e}")
        while True:
            now = time.time()
            if now >= next_round:
                await self.run_round()
                next_round = now + self.cfg.interval + rng.uniform(-self.cfg.jitter, self.cfg.jitter)
            try:
                self.vote_due()
                if self.cfg.auto_settle:
                    self.settle_due()
            except Exception as e:
                self.log(f"vote/settle error: {e}")
            await asyncio.sleep(60)

    def serve_reports(self, host: str = "0.0.0.0", port: int = 8787) -> ThreadingHTTPServer:
        root = self.report_dir

        class H(BaseHTTPRequestHandler):
            def do_GET(self):  # /reports/<bounty>/<epoch>
                parts = [p for p in self.path.split("/") if p]
                if len(parts) == 3 and parts[0] == "reports" and parts[1].isdigit() and parts[2].isdigit():
                    f = root / parts[1] / f"{parts[2]}.json"
                    if f.exists():
                        body = f.read_bytes()
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Access-Control-Allow-Origin", "*")
                        self.end_headers()
                        self.wfile.write(body)
                        return
                self.send_response(404)
                self.end_headers()

            def log_message(self, *a):
                pass

        srv = ThreadingHTTPServer((host, port), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv
