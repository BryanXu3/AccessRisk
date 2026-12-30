"""Verify archived or freshly captured synthetic quotation scopes. No application writes."""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.term_intake import strict_json
from accessrisk.term_review import check
from research.blind_review.design import BOOK, digest, encoded, export_json
from research.quote_scope.design import schedule
from research.quote_scope.independent import assess, audit_capture
from research.quote_scope.measure import evaluate

CAPTURES = (HERE / "forward.json", HERE / "reverse.json")
WEB = ROOT / "web/scope-data.js"
REPORT = HERE / "results.json"
TEMPLATES = HERE / "independent/summary.json"


def derive(paths=CAPTURES):
    forward, reverse = [strict_json(path) for path in paths]
    check(forward["reverse"] is False and reverse["reverse"] is True, "Use one run per direction")
    result, first = evaluate(forward)
    repeat, second = evaluate(reverse)
    check(result == repeat, "Direction changed observed outcomes")
    templates = assess.assess(assess.read_inputs(ROOT, None))
    check(
        encoded(templates) == encoded(strict_json(TEMPLATES)), "Independent catalog result differs"
    )
    audited = audit_capture.run(paths, audit_capture.inputs(ROOT, None))
    for record in audited["captures"]:
        for key, arm in record["arms"].items():
            summary = result["arms"][key]
            check(
                (arm["end_excess"], arm["end_gaps"], arm["end_optional_held"], arm["end_conflicts"])
                == (summary["excess"], summary["gap"], summary["optional"], summary["conflicts"]),
                "Independent auditor differs",
            )
    report = {
        "schema": "accessrisk.quotation-results.v1",
        "exploratory": True,
        "synthetic_owner_decisions": True,
        "employees": 12,
        "summary": result,
        "timings": [first, second],
        "templates_sha256": digest(encoded(templates)),
        "independent": audited,
    }
    return report, web_data(forward, reverse, templates, report)


def web_data(first, second, templates, report):
    book = {r["id"]: r for r in strict_json(BOOK)}
    rows = schedule()

    def point_key(entry):
        return entry["arm"], entry["id"], entry["step"]

    other = {point_key(o): o["probe"] for o in second["observations"]}
    for row in rows:
        uid = row["id"]
        row.update({k: book[uid][k] for k in ("department", "job", "memo")})
        row["steps"] = [
            {**s, "reverse_probe": other[point_key(s)]}
            for s in first["observations"]
            if s["id"] == uid and s["arm"] == row["arm"]
        ]
    data = {
        "rows": rows,
        "templates": templates,
        "controls": first["controls"],
        "summary": report["summary"],
        "timings": report["timings"],
    }
    return b"window.QUOTE_SCOPE = " + encoded(data).rstrip() + b";\n"


def checked():
    report, data = derive()
    check(REPORT.read_bytes() == export_json(report), "Recompute the archived comparison")
    check(WEB.read_bytes() == data, "Web observations differ")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--compare", nargs=2, type=Path, metavar=("FORWARD", "REVERSE"))
    mode.add_argument("--case", metavar="CODE")
    mode.add_argument(
        "--plan", action="store_true", help="Print dry runs, without opening judgments"
    )
    mode.add_argument(
        "--build",
        action="store_true",
        help="Regenerate two tracked artifacts from saved observations",
    )
    args = parser.parse_args()
    if args.plan:
        print(json.dumps(schedule(), ensure_ascii=False, indent=2))
        return
    if args.build:
        report, data = derive()
        REPORT.write_bytes(export_json(report))
        WEB.write_bytes(data)
    expected = checked()
    if args.compare:
        observed, _ = derive(args.compare)
        check(
            observed["summary"] == expected["summary"], "New readbacks differ from archived results"
        )
        print(json.dumps(observed, ensure_ascii=False, indent=2))
    elif args.case:
        matches = [r for r in schedule() if r["id"] == args.case]
        check(matches, "Choose an employee from the twelve original cases")
        raw = strict_json(CAPTURES[0])
        print(
            json.dumps(
                {
                    "review": matches,
                    "readbacks": [x for x in raw["observations"] if x["id"] == args.case],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(
            "Twelve synthetic reviews, two application runs, three conditions. Simulated approvals."
        )
        print(json.dumps(expected["summary"], indent=2))


if __name__ == "__main__":
    main()
