"""Produce five fictional dated readbacks for the static page. No private input option."""

import argparse
import csv
import io
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from research.transition_review.office import as_csv, review, sample, write_new
from research.transition_review.receipt import COLUMNS, blank, reconcile

DAY = "2026-12-14"
USER = "P101"
OUTPUT = ROOT / "web/transition-readback.js"


def observation(row, scenario):
    if row["kind"] == "inventory":
        return "complete"
    if row["kind"] == "source":
        if scenario == "lost" and row["source"] == "G6":
            return "absent"
        return "present" if row["source"] in {"G2", "G3", "G5", "G6"} else "absent"
    if scenario == "mask" and (row["field"], row["region"]) == ("order_masked.phone", "east"):
        return "wrong_mask"
    if (row["field"], row["region"]) == ("customer.phone", "east"):
        return {"extra": "visible", "empty": "empty"}.get(scenario, "denied")
    if row["action"] == "order_lookup" and row["region"] in {"south", "east"}:
        return "visible"
    if row["action"] == "contact_masked" and row["region"] == "south" and scenario != "lost":
        return "visible"
    return "denied"


def build():
    cases = {}
    with TemporaryDirectory() as td:
        directory = Path(td) / "sample"
        write_new(directory, sample())
        bundle = review(directory)
        form = list(csv.DictReader(io.StringIO(blank(bundle, USER, DAY))))
        evidence = Path(td) / "evidence.csv"
        for name, expected in (
            ("extra", ("drift", 1, 0)),
            ("mask", ("drift", 1, 0)),
            ("lost", ("drift", 5, 0)),
            ("empty", ("incomplete", 0, 1)),
            ("aligned", ("matched", 0, 0)),
        ):
            rows = [[*list(r.values())[:-1], observation(r, name)] for r in form]
            evidence.write_text(as_csv(COLUMNS, rows), encoding="utf-8")
            result = reconcile(bundle, USER, DAY, evidence)
            if (result["verdict"], result["drift_count"], result["unresolved_count"]) != expected:
                raise ValueError(f"Unexpected readback for {name}")
            cases[name] = result
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    encoded = json.dumps(build(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    data = ("window.TRANSITION_READBACK=" + encoded.replace("<", "\\u003c") + ";\n").encode()
    if args.check:
        if OUTPUT.read_bytes() != data:
            raise SystemExit("Stale readback examples")
        print("Five dated readbacks matched")
    else:
        OUTPUT.write_bytes(data)
