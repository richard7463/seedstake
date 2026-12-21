"""One-command deployment: contracts, parameters, curator, and the web app's config.

    python deploy/deploy.py --rpc <url> --key-file admin.key --profile testnet [--token 0x...]

Profiles:
  testnet   1-hour epochs, 10-minute commit/reveal windows, 100 USD verifier stake; deploys
            MockUSD (open faucet) unless --token is given.
  mainnet   30-day epochs, 12-hour windows, 1,000 USD verifier stake; --token is required.
            Do not use before an external audit.

Writes deploy/deployments/<chainId>.json and web/config.json.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "py"))

from web3 import Web3  # noqa: E402
from web3.middleware import ExtraDataToPOAMiddleware

from seedstake.__main__ import deploy  # noqa: E402
from seedstake.chain import Hub, load_key  # noqa: E402

PROFILES = {
    "testnet": dict(fee_bps=1000, verifier_share_bps=5000, quorum_bps=6667, stake_bps=20000, miss_penalty_bps=1000,
                    committee_size=5, min_reveals=3, max_strikes=2, max_soft_strikes=3, proof_blocks=2,
                    commit_window=600, reveal_window=600, min_epoch=3600, max_epoch=86400,
                    unbonding=86400 + 1200, verifier_stake=100),
    "mainnet": dict(fee_bps=1000, verifier_share_bps=5000, quorum_bps=6667, stake_bps=20000, miss_penalty_bps=1000,
                    committee_size=5, min_reveals=3, max_strikes=2, max_soft_strikes=3, proof_blocks=2,
                    commit_window=43200, reveal_window=43200, min_epoch=86400, max_epoch=31 * 86400,
                    unbonding=35 * 86400, verifier_stake=1000),
}
ORDER = ["fee_bps", "verifier_share_bps", "quorum_bps", "stake_bps", "miss_penalty_bps", "committee_size",
         "min_reveals", "max_strikes", "max_soft_strikes", "proof_blocks", "commit_window", "reveal_window",
         "min_epoch", "max_epoch", "unbonding"]


def main(argv=None) -> dict:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rpc", required=True)
    p.add_argument("--key-file", help="admin private key file (or SEEDSTAKE_KEY)")
    p.add_argument("--profile", choices=list(PROFILES), default="testnet")
    p.add_argument("--token", help="stablecoin address; omit on testnet to deploy MockUSD")
    p.add_argument("--treasury", help="fee recipient; defaults to the admin")
    p.add_argument("--curator", action="append", default=[], help="extra curator address (repeatable)")
    p.add_argument("--name", help="network name shown in the web app")
    p.add_argument("--web-config", default=str(ROOT / "web" / "config.json"))
    p.add_argument("--relayer", help="URL of the Nym-reachable relayer for signed web transactions")
    p.add_argument("--issuer", help="URL of the private-inference token issuer, shown in the app")
    p.add_argument("--verify", action="store_true",
                   help="verify every contract on BscScan with forge (needs ETHERSCAN_API_KEY or BSCSCAN_API_KEY)")
    a = p.parse_args(argv)

    key = load_key(a.key_file)
    if not key:
        sys.exit("needs --key-file or SEEDSTAKE_KEY")
    if a.profile == "mainnet" and not a.token:
        sys.exit("mainnet needs --token (the real stablecoin); MockUSD has an open faucet")
    w3 = Web3(Web3.HTTPProvider(a.rpc))
    w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
    chain_id = w3.eth.chain_id

    out = deploy(a.rpc, key, a.token, a.treasury)
    hub = Hub(a.rpc, out["hub"], key)
    prof = PROFILES[a.profile]
    params = tuple(prof[k] for k in ORDER) + (prof["verifier_stake"] * 10**18,)
    hub.send(hub.c.functions.setParams(params))
    role = hub.c.functions.CURATOR_ROLE().call()
    for c in [out["admin"], *a.curator]:
        hub.send(hub.c.functions.grantRole(role, Web3.to_checksum_address(c)))

    record = {
        "chainId": chain_id, "profile": a.profile, "hub": out["hub"], "token": out["token"], "forwarder": out["forwarder"],
        "admin": out["admin"], "curators": [out["admin"], *a.curator], "mockToken": not a.token,
        "deployBlock": w3.eth.block_number, "params": prof, "vault": out["vault"], "registry": out["registry"],
        "vaultDomain": out["vault_domain"],
    }
    dep = ROOT / "deploy" / "deployments"
    dep.mkdir(parents=True, exist_ok=True)
    (dep / f"{chain_id}.json").write_text(json.dumps(record, indent=1))
    cfg = {
        "name": a.name or f"chain {chain_id}", "chainId": chain_id, "rpc": a.rpc, "hub": out["hub"],
        "testnet": a.profile == "testnet", "fromBlock": record["deployBlock"], "forwarder": out["forwarder"],
        "vault": out["vault"], "registry": out["registry"],
        **({"explorer": EXPLORERS[chain_id]} if chain_id in EXPLORERS else {}),
        **({"relayer": a.relayer} if a.relayer else {}),
        **({"issuer": a.issuer} if a.issuer else {}),
    }
    Path(a.web_config).write_text(json.dumps(cfg, indent=1))
    # lock the pages' Content Security Policy to exactly this RPC and relayer
    sys.path.insert(0, str(ROOT / "tools"))
    from build_site import apply_csp
    apply_csp(Path(a.web_config).parent, cfg)
    if a.verify:
        verify_all(out, chain_id, out["admin"], a.token, a.treasury)
    print(json.dumps(record, indent=1))
    print(f"\nwrote {dep / f'{chain_id}.json'} and {a.web_config}")
    print(f"next: export SEEDSTAKE_RPC={a.rpc} SEEDSTAKE_HUB={out['hub']}")
    return record


EXPLORERS = {97: "https://testnet.bscscan.com", 56: "https://bscscan.com"}


def verify_all(out: dict, chain_id: int, admin: str, token: str | None, treasury: str | None) -> None:
    """Verify each deployed contract's source on BscScan (Etherscan-compatible API) with forge."""
    import os
    import subprocess
    from eth_abi import encode
    keyv = os.environ.get("ETHERSCAN_API_KEY") or os.environ.get("BSCSCAN_API_KEY")
    if not keyv:
        print("skipping verification: set ETHERSCAN_API_KEY (or BSCSCAN_API_KEY)")
        return
    C = Web3.to_checksum_address
    items = [
        ("SeedstakeForwarder", out["forwarder"], b""),
        ("SeedstakeHub", out["hub"], encode(["address", "address", "address", "address"],
                                            [C(out["token"]), C(admin), C(treasury or admin), C(out["forwarder"])])),
        ("CreditVault", out["vault"], encode(["address", "address", "address", "bytes32"],
                                            [C(out["token"]), C(admin), C(out["forwarder"]), bytes.fromhex((out.get("vault_domain") or out["vaultDomain"])[2:])])),
        ("InferenceRegistry", out["registry"], encode(["address", "uint256", "uint64"], [C(out["token"]), 100 * 10**18, 24 * 3600])),
    ]
    if not token:
        items.insert(0, ("MockUSD", out["token"], b""))
    for name, addr, args in items:
        cmd = ["forge", "verify-contract", addr, f"src/{name}.sol:{name}", "--chain-id", str(chain_id),
               "--etherscan-api-key", keyv, "--watch"] + (["--constructor-args", "0x" + args.hex()] if args else [])
        print("verifying", name, addr)
        subprocess.run(cmd, cwd=ROOT / "contracts", check=False)


if __name__ == "__main__":
    main()
