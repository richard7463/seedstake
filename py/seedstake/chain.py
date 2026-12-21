"""Thin web3 wrapper around SeedstakeHub and its ERC-20."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from eth_account import Account
from web3 import Web3
from web3.middleware import ExtraDataToPOAMiddleware

from . import net, torrent

ABI_DIR = Path(__file__).parent / "abi"
STATUS = ["None", "Pending", "Active", "Rejected", "Ended"]


def load_artifact(name: str) -> dict:
    with open(ABI_DIR / f"{name}.json") as f:
        return json.load(f)


def load_key(path: str | None) -> str | None:
    """Read a private key from a file (never from the command line)."""
    if not path:
        return os.environ.get("SEEDSTAKE_KEY")
    with open(path) as f:
        return f.read().strip()


@dataclass
class Bounty:
    id: int
    sponsor: str
    status: str
    replicas: int
    content_depth: int
    per_file: bool
    epochs: int
    settled_epochs: int
    fee_bps: int
    epoch_length: int
    start_time: int
    size_bytes: int
    total_blocks: int
    infohash: bytes
    content_root: bytes
    reward_per_slot: int
    stake_per_slot: int
    balance: int
    meta_uri: str

    @property
    def infohash20(self) -> bytes:
        return self.infohash[:20]

    @property
    def file_root(self) -> bytes | None:
        """Per-file bounties: the protected file's v2 pieces root."""
        return self.infohash if self.per_file else None

    @property
    def has_storage_proofs(self) -> bool:
        return self.total_blocks > 0

    @property
    def net_reward(self) -> int:
        return self.reward_per_slot - self.reward_per_slot * self.fee_bps // 10_000

    def epoch_end(self, epoch: int) -> int:
        return self.start_time + (epoch + 1) * self.epoch_length

    def epoch_at(self, ts: int) -> int:
        if self.start_time == 0 or ts < self.start_time:
            return 0
        return (ts - self.start_time) // self.epoch_length


@dataclass
class Slot:
    index: int
    miner: str
    active_from: int
    strikes: int
    soft_strikes: int
    leaving: bool
    torrent: bytes
    endpoint: str
    torrent_uri: str
    endpoint_commit: bytes = b"\x00" * 32

    @property
    def taken(self) -> bool:
        return int(self.miner, 16) != 0

    @property
    def sealed(self) -> bool:
        """The endpoint is not on chain; committees receive it encrypted each epoch."""
        return self.endpoint_commit != b"\x00" * 32

    @property
    def public_label(self) -> str:
        """What may appear in published reports and logs."""
        return f"sealed:{self.endpoint_commit.hex()[:12]}" if self.sealed else self.endpoint


class Hub:
    def __init__(self, rpc: str, address: str, key: str | None = None, from_block: int | None = None):
        # net.session() sends every RPC call through the Nym SOCKS5 proxy when one is configured
        self.w3 = Web3(Web3.HTTPProvider(rpc, request_kwargs={"timeout": 120 if net.enabled() else 60},
                                         session=net.session()))
        self.w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
        self.from_block = int(os.environ.get("SEEDSTAKE_FROM_BLOCK", "0")) if from_block is None else from_block
        self.address = Web3.to_checksum_address(address)
        self.c = self.w3.eth.contract(address=self.address, abi=load_artifact("SeedstakeHub")["abi"])
        self.account = Account.from_key(key) if key else None
        token_addr = self.c.functions.token().call()
        self.token = self.w3.eth.contract(address=token_addr, abi=load_artifact("MockUSD")["abi"])

    # ------------------------------------------------------------------ tx

    @property
    def me(self) -> str:
        if not self.account:
            raise SystemExit("this command needs a key: --key-file or SEEDSTAKE_KEY")
        return self.account.address

    def send(self, fn, gas: int | None = None):
        acct = self.account
        if acct is None:
            raise SystemExit("this command needs a key: --key-file or SEEDSTAKE_KEY")
        tx = fn.build_transaction({
            "from": acct.address,
            "nonce": self.w3.eth.get_transaction_count(acct.address, "pending"),
            "chainId": self.w3.eth.chain_id,
        })
        # Settlement draws a random committee, so its gas use differs between the estimate and
        # the block it lands in. Leave headroom.
        tx["gas"] = gas or int(tx.get("gas", self.w3.eth.estimate_gas(tx)) * 1.3) + 50_000
        signed = acct.sign_transaction(tx)
        h = self.w3.eth.send_raw_transaction(signed.raw_transaction)
        rcpt = self.w3.eth.wait_for_transaction_receipt(h, timeout=180)
        if rcpt.status != 1:
            raise RuntimeError(f"transaction reverted: {h.hex()}")
        return rcpt

    def ensure_allowance(self, amount: int) -> None:
        if self.token.functions.allowance(self.me, self.address).call() < amount:
            self.send(self.token.functions.approve(self.address, 2**256 - 1))

    # ------------------------------------------------------------------ reads

    def now(self) -> int:
        return self.w3.eth.get_block("latest")["timestamp"]

    def next_id(self) -> int:
        return self.c.functions.nextBountyId().call()

    def bounty(self, bid: int) -> Bounty:
        t = self.c.functions.getBounty(bid).call()
        return Bounty(
            id=bid, sponsor=t[0], status=STATUS[t[1]], replicas=t[2], content_depth=t[3], per_file=t[4],
            epochs=t[5], settled_epochs=t[6], fee_bps=t[7], epoch_length=t[8], start_time=t[9], size_bytes=t[10],
            total_blocks=t[11], infohash=bytes(t[12]), content_root=bytes(t[13]), reward_per_slot=t[14],
            stake_per_slot=t[15], balance=t[16], meta_uri=t[17],
        )

    def bounties(self, status: str | None = None) -> list[Bounty]:
        out = [self.bounty(i) for i in range(1, self.next_id())]
        return [b for b in out if status is None or b.status == status]

    def slots(self, bid: int) -> list[Slot]:
        return [Slot(i, s[0], s[1], s[2], s[3], s[4], bytes(s[5]), s[6], s[7], bytes(s[8]))
                for i, s in enumerate(self.c.functions.getSlots(bid).call())]

    # ------------------------------------------------------------------ sealed endpoints

    def _logs(self, event: str, **filters):
        ev = getattr(self.c.events, event)
        return ev().get_logs(from_block=self.from_block, argument_filters=filters or None)

    def kem_key(self, who: str) -> bytes | None:
        """The ML-KEM key a verifier published, checked against the hash the contract stores."""
        want = bytes(self.c.functions.kemKeyHash(Web3.to_checksum_address(who)).call())
        if want == b"\x00" * 32:
            return None
        for log in reversed(self._logs("KemKeySet", verifier=Web3.to_checksum_address(who))):
            key = bytes(log["args"]["key"])
            if Web3.keccak(key) == want:
                return key
        return None

    def sealed_blob(self, bid: int, slot: int, epoch: int, recipient: str) -> bytes | None:
        """The newest blob the slot's miner posted for `recipient` in `epoch`."""
        miner = self.c.functions.getSlot(bid, slot).call()[0]
        for log in reversed(self._logs("EndpointSealed", id=bid, slot=slot, epoch=epoch)):
            tx = self.w3.eth.get_transaction(log["transactionHash"])
            if tx["from"].lower() != miner.lower():
                continue  # posted by an earlier occupant of the slot
            for addr, blob in zip(log["args"]["to"], log["args"]["blobs"]):
                if addr.lower() == recipient.lower():
                    return bytes(blob)
        return None

    def sealed_recipients(self, bid: int, slot: int, epoch: int, miner: str) -> set[str]:
        out: set[str] = set()
        for log in self._logs("EndpointSealed", id=bid, slot=slot, epoch=epoch):
            if self.w3.eth.get_transaction(log["transactionHash"])["from"].lower() == miner.lower():
                out.update(a.lower() for a in log["args"]["to"])
        return out

    def committee(self, bid: int, epoch: int) -> list[str]:
        return self.c.functions.getCommittee(bid, epoch).call()

    def in_committee(self, bid: int, epoch: int, who: str) -> bool:
        return any(m.lower() == who.lower() for m in self.committee(bid, epoch))

    def committed(self, bid: int, epoch: int, who: str) -> bool:
        return self.c.functions.commitments(bid, epoch, who).call() != b"\x00" * 32

    def revealed(self, bid: int, epoch: int, who: str) -> bool:
        return self.c.functions.revealed(bid, epoch, who).call()

    def windows(self) -> tuple[int, int]:
        return self.c.functions.commitWindow().call(), self.c.functions.revealWindow().call()

    def storage_challenge(self, bid: int, epoch: int, slot: int) -> list[int]:
        return self.c.functions.storageChallenge(bid, epoch, slot).call()

    def claimable(self, who: str) -> int:
        return self.c.functions.claimable(who).call()

    def grace(self) -> int:
        cw, rw = self.windows()
        return cw + rw


GREENFIELD_SP = os.environ.get("SEEDSTAKE_GREENFIELD_SP", "https://gnfd-testnet-sp1.bnbchain.org")


def resolve_uri(uri: str) -> str:
    """gnfd://bucket/object (BNB Greenfield) -> an HTTPS URL on a storage provider; other URIs unchanged.

    Greenfield's download endpoint is the object URI with "gnfd://" replaced by the SP endpoint. Set
    SEEDSTAKE_GREENFIELD_SP to use another provider (mainnet SPs, or one you trust)."""
    if uri.startswith("gnfd://"):
        return GREENFIELD_SP.rstrip("/") + "/" + uri[len("gnfd://"):]
    return uri


def fetch_torrent(meta_uri: str, expect_infohash20: bytes | None, cache_dir: str | None = None) -> torrent.Metainfo:
    """Fetch the .torrent behind a bounty's metaURI and check its infohash against the chain."""
    if expect_infohash20 and cache_dir:
        cached = Path(cache_dir) / f"{expect_infohash20.hex()}.torrent"
        if cached.exists():
            return _checked(cached.read_bytes(), expect_infohash20)
    if meta_uri.startswith("file://"):
        data = Path(meta_uri[7:]).read_bytes()
    elif meta_uri.startswith(("http://", "https://", "gnfd://")):
        data = net.http_get(resolve_uri(meta_uri), timeout=120 if net.enabled() else 30)
    else:
        raise ValueError(f"unsupported metaURI scheme: {meta_uri}")
    meta = _checked(data, expect_infohash20)
    if cache_dir:
        Path(cache_dir).mkdir(parents=True, exist_ok=True)
        (Path(cache_dir) / f"{meta.infohash_hex}.torrent").write_bytes(data)
    return meta


def _checked(data: bytes, expect: bytes | None) -> torrent.Metainfo:
    meta = torrent.parse(data)
    if expect is not None and meta.infohash != expect:
        raise ValueError(f"torrent infohash {meta.infohash_hex} does not match on-chain {expect.hex()}")
    return meta


def fmt_usd(wei: int, decimals: int = 18) -> str:
    return f"{wei / 10**decimals:,.2f}"
