"""Create a read-only, unsigned quotation review handoff. No network or database calls."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.quote_intake import review
from accessrisk.quote_scope import POLICIES
from accessrisk.term_intake import strict_json
from research.term_review.observations import model


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--cases", type=Path, required=True)
    cli.add_argument("--manifest", type=Path, required=True)
    cli.add_argument("--as-of", required=True)
    cli.add_argument("--policy", choices=POLICIES, default="strict")
    cli.add_argument("--releases", type=Path)
    args = cli.parse_args()
    try:
        result = review(
            strict_json(args.cases),
            strict_json(args.manifest),
            model(),
            as_of=args.as_of,
            policy=args.policy,
            releases=strict_json(args.releases) if args.releases else None,
        )
        payload = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        # Do not print paths, raw receipt data, names or the contents of a malformed export.
        cli.error(
            f"Review input rejected ({type(exc).__name__}). Check the schema, date and inventory."
        )
    sys.stdout.buffer.write(payload + b"\n")


if __name__ == "__main__":
    main()
