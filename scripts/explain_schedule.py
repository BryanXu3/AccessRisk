"""Explain one scheduled withdrawal choice. JSON or offline HTML on standard output."""

import argparse
import hashlib
import re
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from accessrisk.schedule_explanation import explain
from accessrisk.schedule_intake import DEFAULT_STATES, MAX_REPORT, ScheduleError, encode
from accessrisk.schedule_view import render

SAMPLE = ROOT / "examples/schedule-review"
REFERENCE = SAMPLE / "explanation/examples.json"


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ScheduleError("arguments")


def _examples():
    rows = []
    for subject, sources in (("P001", (1, 2, 3)), ("P003", (1, 2, 3)), ("P008", (16, 17, 22, 31))):
        for source in sources:
            result = explain(SAMPLE / "csv", subject, source, as_of="2026-12-13")
            direct, other = result["direct"], result["alternative"]
            rows.append(
                {
                    "subject": subject,
                    "source": source,
                    "decision": result["decision"],
                    "status": result["status"],
                    "reason": result.get("reason"),
                    "direct_lost_item_days": direct["trial"]["lost_item_days"] if direct else None,
                    "difference": other["difference"] if other else None,
                    "sha256": hashlib.sha256(encode(result)).hexdigest(),
                }
            )
    return {"as_of": "2026-12-13", "examples": rows}


def _check():
    try:
        if not stat.S_ISREG(REFERENCE.lstat().st_mode):
            raise ScheduleError("example_reference")
        with REFERENCE.open("rb") as stream:
            expected = stream.read(MAX_REPORT + 1)
    except OSError:
        raise ScheduleError("example_reference") from None
    if encode(_examples()) != expected:
        raise ScheduleError("example_mismatch")
    print("Schedule explanations verified")
    return 0


def _review(argv):
    if argv == ["--check"]:
        return _check()
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("directory", help="Directory with duties.csv and grants.csv")
    parser.add_argument("--as-of", metavar="YYYY-MM-DD", required=True)
    parser.add_argument("--subject", metavar="P001", required=True)
    parser.add_argument("--source", metavar="ID", required=True)
    parser.add_argument("--html", choices=("zh", "en"), help="Print a standalone local report")
    parser.add_argument("--order", choices=("min_open", "source"), default="min_open")
    parser.add_argument("--allow-optional-loss", action="store_true")
    parser.add_argument("--conflicts-first", action="store_true")
    parser.add_argument("--max-states", default=str(DEFAULT_STATES))
    parser.add_argument("--check", action="store_true", help="Run alone to verify the examples")
    args = parser.parse_args(argv)
    options = [arg.partition("=")[0] for arg in argv if arg.startswith("--")]
    if (
        args.check
        or not args.directory
        or len(options) != len(set(options))
        or not re.fullmatch("[1-9][0-9]{0,4}", args.source)
        or not re.fullmatch("[1-9][0-9]{0,3}", args.max_states)
    ):
        raise ScheduleError("arguments")
    result = explain(
        Path(args.directory),
        args.subject,
        int(args.source),
        as_of=args.as_of,
        order=args.order,
        max_states=int(args.max_states),
        preserve_optional=not args.allow_optional_loss,
        conflicts_first=args.conflicts_first,
    )
    sys.stdout.buffer.write(render(result, args.html) if args.html else encode(result))
    return 0 if result["status"] in ("tie", "worse", "infeasible") else 3


def main():
    try:
        return _review(sys.argv[1:])
    except ScheduleError as error:
        print("Schedule explanation refused", error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
