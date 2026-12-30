"""Check the exit rehearsal against a second, explicit table of case expectations."""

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
from research.quote_scope.end.design import NAMES, branches
from research.term_review.observations import check_probe, duration

FILES = (HERE / "forward.json", HERE / "reverse.json")
REPORT = HERE / "results.json"
WEB = ROOT / "web/shift-end-data.js"

# Indexed by fixture state, not by the exit planner. The control is intentionally wrong.
PACKAGES = {
    "cover": ("02", "AB", 2, ["B.self", "B.pool"]),
    "viewer": ("00", "A", 2, []),
    "release": ("00", "A", 0, []),
    "external": ("00", "AB", 2, []),
    "membership": ("00", "AB", 0, []),
    "additional": ("00", "A", 18, []),
    "old_sales": ("own", "A", 2, ["A.self", "A.pool"]),
    "old_only": ("own", "A", 0, ["A.self", "A.pool"]),
    "old": ("own", "A", 1, ["A.self", "A.pool"]),
}
BOARDS = {
    0: ([], []),
    1: (["east"], ["A.view"]),
    2: (["south"], ["B.view"]),
    18: (["south", "direct"], ["B.view"]),
}
EXPECTED = {
    "before": ("done", "active", "cover", None),
    "closed": ("done", "verified", "cover viewer release", None),
    "restore": ("control", "restore", "cover old_sales old_only old", None),
    "renewed": ("done", "active", "cover", None),
    "report": ("done", "verified", "cover viewer", None),
    "other": ("done", "verified", "cover external membership", None),
    "incomplete": ("hold", "approval", "cover", None),
    "resume": ("done", "verified", "cover viewer release", True),
    "refresh": ("done", "verified", "cover viewer", False),
    "drift": ("hold", "drift", "cover viewer additional", False),
}


def state(name):
    profile, company, mask, orders = PACKAGES[name]
    sources, rights = BOARDS[mask]
    return {
        "orders": {"list": orders, "read": orders},
        "lines": {"list": orders, "read": orders},
        "config": {"sales": profile, "companies": company, "mask": mask},
        "sources": sources,
        "dashboards": rights,
    }


def verify(raw):
    keys(raw, "schema reverse design source timings cases")
    reverse = raw["reverse"]
    check(type(reverse) is bool and raw["schema"] == "accessrisk.cover-end.v1", "Wrong rehearsal")
    check(raw["source"] == load(RESULTS)["source"], "Different application build")
    design = branches(reverse)
    check(
        fingerprint(design) == raw["design"] and list(design) == list(raw["cases"]),
        "Missing or reordered case",
    )
    normalized = {}
    probes = []
    counts = Counter()
    for key in NAMES:
        item = raw["cases"][key]
        outcome, reason, route, retry = EXPECTED[key]
        keys(item, "track decision why retry")
        check((item["decision"], item["why"]) == (outcome, reason), "Exit classification differs")
        counts[outcome] += 1
        expected = route.split()
        track = []
        previous = set()
        for i, (label, point, action) in enumerate(
            zip(expected, item["track"], design[key]["changes"], strict=True)
        ):
            keys(point, "orders lines config sources dashboards system probe")
            if point["probe"] is not None:
                keys(point["probe"], "zone expected outcome samples")
            wanted = state(label)
            check(
                action["state"] == wanted["config"]
                and point["system"] == action["system"]
                and {k: v for k, v in point.items() if k not in ("system", "probe")} == wanted
                and type(point["config"]["mask"]) is int,
                "State or action differs",
            )
            visible = set(wanted["dashboards"])
            diff = visible ^ previous
            target = None
            if i and diff:
                check(len(diff) == 1, "Two dashboard changes")
                right = next(iter(diff))
                target = (right[0], right in visible)
                probes.append(point["probe"])
            check_probe(point["probe"], target)
            previous = visible
            track.append({**wanted, "system": point["system"]})
        if retry is None:
            check(item["retry"] is None, "Unexpected resume")
        else:
            r = item["retry"]
            keys(r, "readback authorized")
            step = 2 if key == "drift" else 1
            check(
                r["authorized"] is retry and r["readback"] == state(expected[step]),
                "Invalid retry evidence",
            )
            check(type(r["readback"]["config"]["mask"]) is int, "Malformed retry mask")
            counts["resumed"] += 1
        counts["points"] += len(track)
        normalized[key] = {**item, "track": track}
    timings = raw["timings"]
    keys(timings, "total_ms postgres_ms install_ms rpc grafana_calls")
    for k in ("total_ms", "postgres_ms", "install_ms"):
        duration(timings[k])
    visits = counts["points"] + counts["resumed"]
    check(
        timings["total_ms"] >= timings["postgres_ms"] + timings["install_ms"]
        and all(type(v) is int for v in timings["rpc"].values())
        and timings["rpc"] == {"search": 2 * visits, "read": 12 * visits}
        and type(timings["grafana_calls"]) is int
        and timings["grafana_calls"] >= visits * 7 + sum(3 * len(r["samples"]) for r in probes),
        "Incomplete observations",
    )
    return {
        "branches": len(normalized),
        **counts,
        "readback_visits": visits,
        "header_reads": 6 * visits,
        "line_reads": 6 * visits,
        "visibility_changes": len(probes),
        "semantic_sha256": fingerprint(normalized),
    }, normalized


def derive(pair=FILES):
    first, second = [strict_json(p) for p in pair]
    check(first["reverse"] is False and second["reverse"] is True, "One run per direction")
    summary, paths = verify(first)
    check(verify(second) == (summary, paths), "Different readbacks or decisions")
    bundle = {
        "schema": "accessrisk.cover-results.v1",
        "summary": summary,
        "paths": paths,
        "milliseconds": [d["timings"]["total_ms"] for d in (first, second)],
        "captures": [fingerprint(d) for d in (first, second)],
    }
    data = {**bundle, "source": first["source"], "scenarios": branches()}
    return bundle, b"window.SHIFT_RESULTS = " + encoded(data).rstrip() + b";\n"


def checked():
    bundle, js = derive()
    check(
        REPORT.read_bytes() == export_json(bundle) and WEB.read_bytes() == js,
        "Regenerate the exit study",
    )
    return bundle


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--compare", type=Path, nargs=2, metavar=("FORWARD", "REVERSE"))
    mode.add_argument("--case", choices=NAMES)
    mode.add_argument("--build", action="store_true")
    args = cli.parse_args()
    if args.build:
        b, js = derive()
        REPORT.write_bytes(export_json(b))
        WEB.write_bytes(js)
    expected = checked()
    if args.compare:
        other, _ = derive(args.compare)
        check(other["summary"] == expected["summary"], "Different observed outcome")
        print(json.dumps(other, ensure_ascii=False, indent=2))
    elif args.case:
        print(json.dumps(expected["paths"][args.case], indent=2))
    else:
        print(json.dumps(expected["summary"], indent=2))


if __name__ == "__main__":
    main()
