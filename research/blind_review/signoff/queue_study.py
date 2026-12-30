"""Exact post-hoc review budgets for the 25 archived two-signature decisions."""

import argparse
import json
import sys
from fractions import Fraction
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.term_review import check
from research.blind_review.signoff import run


def _cohort():
    """Verify the sealed comparison and the conditions for counting a selection as a stop."""
    data = run.verified()
    cases = data["cases"]
    check(len(cases) == 25, "Expected 25 proposals")
    for row in cases.values():
        check(type(row["changed"]) is bool, "Invalid change flag")
        check(type(row["receipts"]) is int and row["receipts"] >= 0, "Invalid receipt count")
        check(row["reference"] in ("sign", "return", "hold"), "Unknown reference")
    notices = {uid for uid, row in cases.items() if row["receipts"] > 0}
    changes = {uid for uid, row in cases.items() if row["changed"]}
    check(len(notices) == 9 and len(changes) == 12, "Proposal groups changed")

    wrong = {uid for uid, row in cases.items() if row["reference"] != "sign"}
    check(len(wrong) == 5, "Expected five unsafe proposals")
    for arm in ("snapshot", "supplemented"):
        result = data["two_required"][arm]
        check(
            (result["total"], result["eligible"], result["unsafe"]) == (25, 20, 5),
            f"Invalid {arm} denominators",
        )
        check(result["delayed"] == [], f"{arm} delayed an eligible proposal")
        expected = wrong if arm == "snapshot" else set()
        check(sorted(result["signed_unsafe"]) == sorted(expected), f"{arm} signatures changed")
        for uid, row in cases.items():
            votes = [v["decision"] for v in row["votes"].values() if v["arm"] == arm]
            check(len(votes) == 2, f"Expected two {arm} decisions for {uid}")
            signed = votes == ["sign", "sign"]
            check(
                signed == (arm == "snapshot" or uid not in wrong),
                f"Unexpected {arm} vote for {uid}",
            )
    return set(cases), notices, changes, wrong


def _priorities(ids, notices, changes, missed):
    """Only the presence of a notice and the proposed action can affect order."""
    check(
        missed is None or (type(missed) is str and missed in notices),
        "A missed notice must name one of the nine people with receipts",
    )
    return {
        "notice": notices - {missed},
        "change": changes,
        "keep": ids - changes,
        "random": set(),
    }


def _distribution(ids, first, slots, wrong):
    # At most one tier is partially sampled. All choices in that tier have equal weight.
    if slots < len(first):
        fixed, pool = set(), first
    else:
        fixed, pool = first, ids - first
    n, k = len(pool), slots - len(fixed)
    w = len(wrong & pool)
    remaining = len(wrong - fixed)
    draws = comb(n, k)
    pmf = [Fraction(0)] * (len(wrong) + 1)
    for caught in range(max(0, k - (n - w)), min(k, w) + 1):
        ways = comb(w, caught) * comb(n - w, k - caught)
        pmf[remaining - caught] = Fraction(ways, draws)

    support = [i for i, probability in enumerate(pmf) if probability]
    marginal = Fraction(k, n)
    return {
        "total": len(ids),
        "slots": slots,
        "first": len(first),
        "first_slots": min(slots, len(first)),
        "draws": draws,
        "low": min(support),
        "mean": str(sum(i * probability for i, probability in enumerate(pmf))),
        "high": max(support),
        "all": str(pmf[0]),
        "selected": {
            uid: str(marginal) if uid in pool else str(int(uid in fixed)) for uid in sorted(wrong)
        },
        "pmf": [str(p) for p in pmf],
    }


def _study(cohort, slots, missed):
    ids, notices, changes, wrong = cohort
    check(type(slots) is int and 0 <= slots <= len(ids), "Slots must be an integer from 0 to 25")
    tiers = _priorities(ids, notices, changes, missed)
    return {name: _distribution(ids, first, slots, wrong) for name, first in tiers.items()}


def study(slots=9, missed=None) -> dict:
    """Return exact outcomes for one budget, optionally hiding one person's routing notice."""
    return _study(_cohort(), slots, missed)


def settings():
    """Yield (slots, missed, results) for the full grid using one verified archive read."""
    cohort = _cohort()
    ids, notices, _, _ = cohort
    for missed in (None, *sorted(notices)):
        for slots in range(len(ids) + 1):
            yield slots, missed, _study(cohort, slots, missed)


def check_grid():
    count = 0
    for slots, missed, results in settings():
        for name, row in results.items():
            count += 1
            where = f"{name}, slots={slots}, missed={missed}"
            pmf = [Fraction(p) for p in row["pmf"]]
            selected = [Fraction(p) for p in row["selected"].values()]
            check(sum(pmf) == 1 and min(pmf) >= 0, f"Invalid distribution at {where}")
            check(all(0 <= p <= 1 for p in selected), f"Invalid selection probability at {where}")
            check(Fraction(row["mean"]) == 5 - sum(selected), f"Mean mismatch at {where}")
            check(row["all"] == row["pmf"][0], f"Interception mismatch at {where}")
            if slots in (0, 25):
                check(pmf[5 if slots == 0 else 0] == 1, f"Endpoint mismatch at {where}")
    check(count == 1040, "Incomplete budget grid")
    print(f"Verified {count} policy settings (26 budgets x 10 notice states x 4 policies).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--slots", type=int, help="Supplemented proposals, 0 through 25 (default 9)"
    )
    parser.add_argument(
        "--missed", action="append", help="Hide one receipt notice from routing only"
    )
    parser.add_argument("--check", action="store_true", help="Check all budgets and notice states")
    args = parser.parse_args()
    if args.check:
        if args.slots is not None or args.missed is not None:
            parser.error("--check runs the entire grid and takes no scenario options")
        check_grid()
    else:
        if args.missed and len(args.missed) > 1:
            parser.error("Only one --missed notice is supported")
        missed = args.missed[0] if args.missed else None
        print(json.dumps(study(9 if args.slots is None else args.slots, missed), indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError) as exc:
        sys.exit(f"Cannot evaluate queue: {exc}")
