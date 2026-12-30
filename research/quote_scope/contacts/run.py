"""Compare quotation and independent contact duties against ordinary Odoo readbacks."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.quote_scope import fingerprint
from accessrisk.term_review import check, keys
from research.blind_review.design import encoded, export_json, strict_json
from research.paired_review.study import RESULTS, load
from research.quote_scope.contacts.design import ARMS, SCHEMA, cohort, contract
from research.quote_scope.measure import readback
from research.term_review.observations import duration

FILES = (HERE / "forward.json", HERE / "reverse.json")
REPORT = HERE / "results.json"
WEB = ROOT / "web/scope-contacts.js"
DIRECTORY = {
    "base_security.xml": "b80ed3bff7c859ba5858def1be231a52e1401394a16fddc0c652e9e18bdadd1b",
    "ir.model.access.csv": "f692122710a0ac7bb94156508d3c167cdad4bee255f29f24ad11291457a40318",
}


def verify(raw):
    keys(raw, "schema reverse design observations source timings")
    check(raw["schema"] == SCHEMA and type(raw["reverse"]) is bool, "Unexpected trial")
    expected = {k: v for k, v in load(RESULTS)["source"].items() if k != "grafana"}
    check(raw["source"] == {**expected, "directory": DIRECTORY}, "Different source")
    people = cohort(raw["reverse"])
    check(raw["design"] == contract(people), "Study changed")
    cards = {}
    sums = {k: Counter() for k in ARMS}
    for r, p in zip(raw["observations"], people, strict=True):
        keys(r, "arm id account before after")
        check(all(r[k] == p[k] for k in ("arm", "id", "account")), "Wrong account or order")
        arm = p["arm"]
        count = sums[arm]
        old = list(p["directory"])
        for phase in ("before", "after"):
            snap = r[phase]
            before = phase == "before"
            keys(snap, "directory_role ceiling directory lines orders")
            check(snap["ceiling"] is (not before and p["ceiling"]), "Directory limit changed")
            check(snap["directory_role"] is (before or arm != "reset"), "Directory role changed")
            readback(snap, p["old_quotes" if before else "quotes"])
            # Distinct expectation from the measured ACL, write and list/read replies.
            permitted = old if before or arm == "bounded" else list(p["to"]["companies"])
            writable = permitted if before or arm != "reset" else []
            check(
                snap["directory"] == {"list": permitted, "read": permitted, "edit": writable},
                "Directory read or edit differed from the expected control",
            )
        count["people"] += 1
        count["start_regions"] += len(old)
        count["quotes_exact"] += int(r["after"]["orders"]["read"] == p["quotes"])
        actual = r["after"]["directory"]
        count["both_exact"] += int(actual["read"] == old == actual["edit"])
        for op in ("read", "edit"):
            count["missing_" + op] += len(set(old) - set(actual[op]))
            count["excess_" + op] += len(set(actual[op]) - set(old))
        card = cards.setdefault(p["id"], {"was": old, "goal": p["quotes"], "arms": {}})
        card["arms"][arm] = {
            "read": actual["read"],
            "edit": actual["edit"],
            "ceiling": r["after"]["ceiling"],
        }
    timing = raw["timings"]
    keys(timing, "rpc total_ms postgres_ms install_ms")
    for k in ("total_ms", "postgres_ms", "install_ms"):
        duration(timing[k])
    n = 2 * len(people)
    check(
        timing["total_ms"] >= timing["postgres_ms"] + timing["install_ms"]
        and fingerprint(timing["rpc"])
        == fingerprint({"search": 3 * n, "read": 14 * n, "write": 2 * n}),
        "Incomplete observation counts",
    )
    return {
        "employees": len(cards),
        "accounts": len(people),
        "checkpoints": n,
        "directory_reads": 2 * n,
        "edit_attempts": 2 * n,
        "arms": {k: dict(v) for k, v in sums.items()},
        "semantic_sha256": fingerprint(
            raw["observations"][::-1] if raw["reverse"] else raw["observations"]
        ),
    }, cards


def derive(files=FILES):
    a, b = [strict_json(f) for f in files]
    check(a["reverse"] is False and b["reverse"] is True, "Expected both directions")
    summary, people = verify(a)
    check(verify(b) == (summary, people), "Different outcomes across runs")
    return {
        "schema": "accessrisk.directory-results.v1",
        "synthetic_duties": True,
        "summary": summary,
        "people": people,
        "milliseconds": [i["timings"]["total_ms"] for i in (a, b)],
        "captures": [fingerprint(i) for i in (a, b)],
    }


def script(doc):
    return b"window.QUOTE_CONTACTS = " + encoded(doc).rstrip() + b";\n"


def checked():
    doc = derive()
    check(
        REPORT.read_bytes() == export_json(doc) and WEB.read_bytes() == script(doc),
        "Directory results or Web records changed",
    )
    return doc


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--build", action="store_true")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--compare", type=Path, nargs=2, metavar=("FORWARD", "REVERSE"))
    mode.add_argument("--case", metavar="CODE")
    args = cli.parse_args()
    if args.build:
        doc = derive()
        REPORT.write_bytes(export_json(doc))
        WEB.write_bytes(script(doc))
    base = checked()
    out = base["summary"]
    if args.compare:
        out = derive(args.compare)
        check(out["summary"] == base["summary"], "Readback differs from the archive")
    if args.case:
        check(args.case in base["people"], "Unknown case")
        out = base["people"][args.case]
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
