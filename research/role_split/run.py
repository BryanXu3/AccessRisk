"""Audit a simulated role substitution or check the independent Odoo experiment."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.role_split import propose
from accessrisk.term_intake import read_roster, strict_json
from accessrisk.term_review import RosterError, check
from research.role_split.audit import HERE, OBSERVED, WEB, model, roster, study, verify
from research.role_split.controls import controls
from research.term_review.desk.run import embedded
from research.term_review.run import write_report


def results(evidence):
    states, catalog = verify(evidence)
    snapshot, plan = study(evidence)
    examples = [person for sample in states.values() for person in sample]
    summary = {
        "checkpoints": len(states),
        "searches": len(examples),
        "individual_reads": len(evidence["inventory"]) * len(examples),
        "returned": sum(len(x["read_ids"]) for x in examples),
        "model_acl_checks": 4 * len(examples),
        "joint_controls": controls(catalog),
        "panel_plan": plan,
    }
    return "window.ACCESSRISK_SPLIT = " + embedded(snapshot) + ";\n", summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--compare", type=Path, help="Check an independent capture")
    mode.add_argument("--build", action="store_true", help="Regenerate only the bundled example")
    mode.add_argument("--example", type=Path, help="Write a fresh, editable synthetic panel")
    mode.add_argument("--input", type=Path, help="Read a local roster with --scope and --output")
    parser.add_argument("--scope", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if (args.input is not None) != (args.scope is not None) or (args.input is not None) != (
        args.output is not None
    ):
        parser.error("Use --input, --scope and --output together")
    try:
        data = strict_json(OBSERVED)
        if args.input is not None:
            _, catalog = verify(data)
            report = propose(read_roster(args.input), strict_json(args.scope), model(), catalog)
            write_report(report, args.output)
            print("Local proposal:", report["status"], "· No role changes applied.")
            return
        if args.example is not None:
            folder = args.example.resolve()
            check(
                not folder.is_relative_to(ROOT) or folder.is_relative_to(ROOT / "private"),
                "Use a private folder",
            )
            folder.mkdir(mode=0o700)
            write_report(roster(), folder / "roster.json")
            write_report(strict_json(HERE / "panel.json"), folder / "scope.json")
            print("Created roster.json and scope.json.")
            return
        script, summary = results(data)
        stored = HERE / "results.json"
        encoded = json.dumps(summary, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        if args.build:
            WEB.write_text(script, encoding="utf-8")
            stored.write_text(encoded, encoding="utf-8")
        if args.compare is not None:
            other = strict_json(args.compare)
            verify(other)
            check(data == other, "New run and committed capture differ")
        check(
            WEB.read_text(encoding="utf-8") == script
            and stored.read_text(encoding="utf-8") == encoded,
            "Rebuild and review sales panel results",
        )
        print(
            "Odoo role split · verified",
            summary["checkpoints"],
            "checkpoints and",
            summary["individual_reads"],
            "individual reads.",
        )
        print(json.dumps(summary["joint_controls"], sort_keys=True))
    except (RosterError, OSError, UnicodeError) as error:
        reason = (
            str(error)
            if isinstance(error, RosterError)
            else "Check the local paths and file permissions"
        )
        parser.exit(2, f"No recommendation. {reason}\n")


if __name__ == "__main__":
    main()
