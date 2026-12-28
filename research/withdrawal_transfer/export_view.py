"""Show the predeclared transfer panels and all subsets of the largest-gap example."""

import argparse
import hashlib
import json
import sys
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
from accessrisk.joint_withdrawal import WithdrawalCatalog

TARGET = ROOT / "web/joint-transfer-data.js"


def render():
    doc = json.loads((HERE / "results.json").read_bytes())
    if (
        doc["schema"] != "withdrawal-transfer/1"
        or doc["synthetic"] is not True
        or doc["plan_sha256"] != hashlib.sha256((HERE / "PLAN.md").read_bytes()).hexdigest()
    ):
        raise ValueError("Unexpected transfer results")
    sample = doc["grid"]["largest_gap"]
    employee = sample["id"]
    subject = WithdrawalCatalog().prepare({**sample, "status": "active"})
    ids = [g["source"] for g in sample["grants"]]
    trials = [
        subject.simulate(employee, choice)
        for size in range(len(ids) + 1)
        for choice in combinations(ids, size)
    ]
    for label in ("exact", "exposure_tie"):
        result = sample[label]
        full = subject.simulate(employee, result["remove"])
        if full["lost_item_days"] or any(result[k] != full[k] for k in result):
            raise ValueError("Summary differs from replay")
    if subject.recommend(employee)["remove"] != sample["exact"]["remove"]:
        raise ValueError("Unexpected exact solution")
    sample["trials"] = trials
    data = json.dumps(doc, separators=(",", ":"), sort_keys=True, allow_nan=False)
    return f"globalThis.JOINT_TRANSFER = {data};\n".encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group(required=True)
    options.add_argument("--check", action="store_true")
    options.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = render()
    if args.write:
        TARGET.write_bytes(result)
    elif TARGET.read_bytes() != result:
        raise SystemExit("Transfer projection differs. Verify the study before --write.")
    print(f"Verified {TARGET.name}: {len(result):,} bytes")


if __name__ == "__main__":
    main()
