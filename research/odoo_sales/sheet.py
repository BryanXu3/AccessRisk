"""Create and reconcile a local CSV for the six synthetic Odoo quotation controls per task."""

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from accessrisk.odoo_sales import EvidenceError
from research.odoo_sales.audit import CARDS, EVIDENCE, KEYS, reconcile, report, require

COLUMNS = ["case", "company", "owner", "job", "search", "state_read"]
OBS = {"yes": True, "no": False, "": None, "unknown": None}


def roster():
    return {
        (code, k): (code, *k.split("."), "required" if k in needed else "outside")
        for code, _, _, needed in CARDS
        for k in KEYS
    }


def write(dest, fill):
    rows = {}
    if fill:
        data = json.loads(EVIDENCE.read_text())
        report(data)
        rows = {c["id"]: c for c in data["cases"]}
    with dest.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        for (code, key), prefix in roster().items():
            answers = (
                ["yes" if key in rows[code][col] else "no" for col in ("observed", "confirmed")]
                if fill
                else ["", ""]
            )
            writer.writerow([*prefix, *answers])


def check(src):
    expected = roster()
    listed = {}
    reads = {}
    with src.open(encoding="utf-8-sig", newline="") as f:
        it = csv.reader(f, strict=True)
        require(next(it, None) == COLUMNS, "Wrong sheet columns")
        for row in it:
            require(len(row) == 6, "Broken row")
            code, company, owner, _, s, r = row
            pair = (code, f"{company}.{owner}")
            require(
                tuple(row[:4]) == expected.pop(pair, None), "Unknown, repeated or altered task row"
            )
            require(s in OBS and r in OBS, "Use yes, no, unknown or a blank")
            listed[pair] = OBS[s]
            reads[pair] = OBS[r]
    require(not expected, "Incomplete sheet")
    result = {}
    for code, _, _, required in CARDS:
        missing = [k for k in KEYS if listed[code, k] is None]
        items = [k for k in KEYS if listed[code, k] is True]
        decision = reconcile(
            required,
            required,
            KEYS,
            items if not missing else None,
            {k: reads[code, k] for k in KEYS},
        )
        decision["unlisted_evidence"] = missing
        result[code] = decision
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["blank", "sample", "check"])
    p.add_argument("path", type=Path)
    args = p.parse_args()
    try:
        if args.action != "check":
            write(args.path, args.action == "sample")
            return 0
        results = check(args.path)
    except (EvidenceError, OSError, csv.Error, UnicodeError) as exc:
        p.error(str(exc))
    print(json.dumps(results, indent=2))
    states = {v["status"] for v in results.values()}
    return 3 if "review" in states else 1 if "change" in states else 0


if __name__ == "__main__":
    sys.exit(main())
