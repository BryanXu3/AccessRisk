"""A deterministic capacity and isolation exercise for the offline review queue."""

import argparse
import sys
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.term_queue import build_queue
from accessrisk.term_review import check
from research.paired_review.study import load
from research.term_review.desk.run import write
from research.term_review.observations import HERE, ROSTER, model

# Each group uses distinct aliases. The expected classifications and concrete differences
# below are set by hand and do not come from the planner or the generated HTML.
SOUTH = ["B.self", "B.pool", "B.view"]
BASE = ["A.self", "A.pool", "A.view"]
CASES = [
    ("T05", "resume", SOUTH, [], "公司范围改为华东", 0),
    ("T05", "resume", ["B.view"], [], "退出华南查看团队", 1),
    ("T05", "closed", [], [], None, 2),
    ("T05", "hold", None, None, None, 0),
    ("T06", "renew", SOUTH[:2], [], None, 0),
    ("T07", "renew", SOUTH, [], None, 0),
    ("T12", "manual", ["A.pool"], [], None, 0),
    ("T14", "match", [], [], None, 0),
    ("T05", "submit", [], ["A.view"], None, 0),
    ("T10", "hold", None, None, None, 0),
]


def rename(row, identity, suffix):
    row.update(identity)
    for t in row.get("tickets", []):
        t["owner"] = identity["id"]
        t["id"] += suffix
    return row


def inputs(groups=10):
    base = load(ROSTER)
    prior = load(HERE / "handoffs/approved.json")
    pending = {r["id"]: r for r in prior["people"]}
    workers = {r["id"]: r for r in base["people"]}
    trails = {k: load(HERE / "handoffs" / (k + ".json")) for k in pending}
    before, current = {**prior, "people": []}, {**base, "people": []}
    files = {}
    for n in range(groups * len(CASES)):
        i = n % len(CASES)
        source = CASES[i][0]
        suffix = f"_{n:03d}"
        identity = {
            key: prefix + suffix
            for key, prefix in zip(("id", "erp", "board"), ("E", "S", "G"), strict=True)
        }
        member = rename(deepcopy(workers[source]), identity, suffix)
        current["people"].append(member)
        if i == 8:
            member["grafana"] = []
        if i >= 6:
            continue
        before["people"].append(rename(deepcopy(pending[source]), identity, suffix))
        if i == 3:  # Missing document. Absence must never make this a new proposal.
            continue
        proof = deepcopy(trails[source])
        files[identity["id"]] = proof
        rename(proof["approval"], identity, suffix)
        for event in [*proof["history"], proof["current"]]:
            rename(event, identity, suffix)
        if i == 0:
            member["odoo"] = ["own", "none", "AB"]
            proof["history"] = []
            proof["current"].update(odoo=member["odoo"], step=0, rights=BASE + SOUTH)
        if i == 2:
            member["grafana"] = ["east"]
            proof["current"].update(grafana=["east"], step=2, rights=BASE)
            proof["history"].append(deepcopy(proof["current"]))
    return current, before, files


def exercise():
    fresh, old, files = inputs()
    result = build_queue(fresh, model(), approved=old, proofs=files)
    for n, row in enumerate(result["rows"]):
        fields = ("status", "extra", "missing", "next", "done")
        check(row["id"] == f"E_{n:03d}", "Wrong subject")
        check(tuple(row[k] for k in fields) == CASES[n % len(CASES)][1:], "Queue disagreement")
    expected = {
        "people": 100,
        "known": 80,
        "extra": 100,
        "missing": 10,
        "pending_extra": 50,
        "by_status": {
            "resume": 20,
            "renew": 20,
            "submit": 10,
            "manual": 10,
            "hold": 20,
            "match": 10,
            "closed": 10,
        },
    }
    check(result["summary"] == expected, "Queue totals disagree")
    # Change both input orders independently. No status, recommendation or count should change.
    fresh["people"].reverse()
    old["people"] = old["people"][3:] + old["people"][:3]
    files = dict(reversed(files.items()))
    check(
        build_queue(fresh, model(), approved=old, proofs=files) == result, "Order-dependent review"
    )
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument(
        "--output", type=Path, help="Optional new offline report with synthetic aliases"
    )
    args = cli.parse_args()
    result = exercise()
    if args.output:
        write(result, args.output)
    print(result["summary"])
