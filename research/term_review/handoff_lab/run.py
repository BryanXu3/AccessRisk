"""Verify a handoff replay, export the three synthetic cases, or compare a fresh run."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.term_intake import strict_json
from accessrisk.term_review import RosterError, check
from research.term_review.handoff_lab.audit import evaluate, records
from research.term_review.handoff_lab.snapshots import (
    SAVED,
    WORKERS,
    handoff,
    load_reports,
    write_snapshot,
)

WEB = ROOT / "web/handoff-data.js"


def encode(value):
    return json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)


def render(result):
    return "window.TERM_HANDOFF = " + encode(result) + ";\n"


def export(directory, data):
    """Reconstruct both CSV batches from measured roles. Never take new grants from a plan."""
    evaluate(data)
    index = records(data)
    _, revisit = load_reports(index)
    dst = directory.resolve()
    check(
        not directory.is_symlink()
        and (not dst.is_relative_to(ROOT) or dst.is_relative_to(ROOT / "private")),
        "Choose a new folder outside the checkout or under private/",
    )
    dst.mkdir(mode=0o700)
    write_snapshot(dst / "approved", [index["initial", k] for k in WORKERS], old=True)
    write_snapshot(dst / "revisit", [index["revisit", k] for k in WORKERS])
    for k in WORKERS:
        history = [index["acknowledged", k]] if k == "T05" else []
        proof = handoff(index["revisit", k], history, revisit)
        with (dst / (k + ".json")).open("x", encoding="utf-8") as f:
            f.write(encode(proof) + "\n")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_mutually_exclusive_group(required=True)
    modes.add_argument("--check", action="store_true", help="Verify observations and browser data")
    modes.add_argument("--build", action="store_true", help="Regenerate only from bundled evidence")
    modes.add_argument("--case", choices=WORKERS)
    modes.add_argument("--compare", type=Path, help="Compare a fresh capture with the reference")
    modes.add_argument("--export", type=Path, help="Write synthetic batches into a new folder")
    args = cli.parse_args()
    data = strict_json(SAVED)
    result = evaluate(data)
    if args.compare:
        other = evaluate(strict_json(args.compare))
        check(other == result, "Matched observations or decisions differ")
        print("Matched subjects, duties, observations, actions and final access agree.")
    elif args.export:
        export(args.export, data)
        print("Wrote two synthetic CSV batches and three handoff documents.")
    elif args.case:
        print(encode(result[args.case]))
        return
    elif args.build:
        WEB.write_text(render(result), encoding="utf-8")
    else:
        check(WEB.read_bytes() == render(result).encode(), "Stale handoff panel data")
    print(f"{len(data['measurements'])} paired readbacks across {len(result)} matched cases")
    for k, row in result.items():
        blind = row["blind"]
        print(
            f"{k} {row['decision']} | old sheet: missing {blind['missing']}, "
            f"extra {blind['excess']} | pending extra {row['guarded']['excess']} | "
            f"after review: missing {row['final']['missing']}, extra {row['final']['excess']}"
        )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, OSError, RecursionError, OverflowError) as err:
        if isinstance(err, FileExistsError):
            print("Choose a new, unused export directory", file=sys.stderr)
        elif isinstance(err, RosterError):
            print(err, file=sys.stderr)
        else:
            print("Cannot verify this handoff capture or path", file=sys.stderr)
        sys.exit(2)
