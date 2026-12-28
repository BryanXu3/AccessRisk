"""Preview local coded duty and grant calendars. JSON or offline HTML on standard output."""

import argparse
import re
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from accessrisk.schedule_intake import (
    DEFAULT_STATES,
    MAX_REPORT,
    ScheduleError,
    build_report,
    encode,
)
from accessrisk.schedule_view import render


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally includes rejected option values and file paths.
        raise ScheduleError("arguments")


def _check():
    example = ROOT / "examples/schedule-review"
    report = build_report(example / "csv", as_of="2026-12-13")
    saved = example / "report.json"
    try:
        if not stat.S_ISREG(saved.lstat().st_mode):
            raise ScheduleError("example_reference")
        with saved.open("rb") as stream:
            expected = stream.read(MAX_REPORT + 1)
    except OSError:
        raise ScheduleError("example_reference") from None
    if encode(report) != expected:
        raise ScheduleError("example_mismatch")
    print("Schedule review example verified")
    return 0


def _review(argv):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("directory", nargs="?", help="Directory with duties.csv and grants.csv")
    parser.add_argument("--as-of", metavar="YYYY-MM-DD", help="First day of review")
    parser.add_argument("--html", choices=("zh", "en"), help="Print a standalone local report")
    parser.add_argument("--order", choices=("min_open", "source"), default="min_open")
    parser.add_argument("--allow-optional-loss", action="store_true")
    parser.add_argument("--conflicts-first", action="store_true")
    parser.add_argument("--max-states", default=str(DEFAULT_STATES))
    parser.add_argument("--check", action="store_true", help="Replay the bundled example only")
    args = parser.parse_args(argv)
    if args.check and argv == ["--check"]:
        return _check()
    options = [arg.partition("=")[0] for arg in argv if arg.startswith("--")]
    if (
        args.check
        or not args.directory
        or not args.as_of
        or len(options) != len(set(options))
        or not re.fullmatch("[1-9][0-9]{0,3}", args.max_states)
    ):
        raise ScheduleError("arguments")
    report = build_report(
        Path(args.directory),
        as_of=args.as_of,
        order=args.order,
        max_states=int(args.max_states),
        preserve_optional=not args.allow_optional_loss,
        conflicts_first=args.conflicts_first,
    )
    sys.stdout.buffer.write(render(report, args.html) if args.html else encode(report))
    totals = report["totals"]
    return 0 if totals["exact"] == totals["employees"] else 3


def main():
    try:
        return _review(sys.argv[1:])
    except ScheduleError as error:
        print("Schedule review refused", error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
