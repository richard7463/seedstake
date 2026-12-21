"""Copy ABI + bytecode from the Foundry build into the Python package."""

import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
out = root / "contracts" / "out"
dest = root / "py" / "seedstake" / "abi"
dest.mkdir(parents=True, exist_ok=True)
web = root / "web" / "abi"
web.mkdir(parents=True, exist_ok=True)
for name in ("SeedstakeHub", "MockUSD", "SeedstakeForwarder", "CreditVault", "InferenceRegistry"):
    src = out / f"{name}.sol" / f"{name}.json"
    if not src.exists():
        sys.exit(f"missing {src}; run `forge build` in contracts/ first")
    art = json.loads(src.read_text())
    (dest / f"{name}.json").write_text(json.dumps({"abi": art["abi"], "bytecode": art["bytecode"]["object"]}))
    (web / f"{name}.json").write_text(json.dumps({"abi": art["abi"]}))
    print("wrote", dest / f"{name}.json", "and", web / f"{name}.json")
