"""Exhaust every two-ticket window on a fixed seven-day calendar.

Compares three expiry policies on a common rights model. No live accounts or wall-time
measurements. A separate day-bitset is the oracle and never calls the policy evaluator.
"""

import argparse
import json
import sys
from datetime import date, timedelta
from functools import cache
from itertools import combinations, combinations_with_replacement
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.cross_review import search
from accessrisk.term_review import boundary
from research.paired_review.study import load
from research.term_review.observations import HERE, model

OUTPUT = HERE / "calendar.json"
EAST = {"A.self", "A.pool", "A.view"}
SOUTH = {
    "sales": frozenset({"B.self", "B.pool"}),
    "view": frozenset({"B.view"}),
    "both": frozenset({"B.self", "B.pool", "B.view"}),
}
DAYS = [(date(2027, 1, 1) + timedelta(days=i)).isoformat() for i in range(8)]


def trial():
    catalog = model()

    @cache
    def solve(state, needs):
        path = search(catalog, state, needs, needs)
        if not path:
            raise ValueError("Unrepresentable task")
        return path[-1]

    def blank():
        return {
            "schedules_with_gaps": 0,
            "days_with_gaps": 0,
            "missing_right_days": 0,
            "schedules_with_excess": 0,
            "days_with_excess": 0,
            "excess_right_days": 0,
        }

    out = {arm: blank() for arm in ("remove_on_expiry", "wait_for_last", "review_active")}
    controls = [(a, b, k) for a, b in combinations(range(8), 2) for k in SOUTH]
    counts = {"schedules": 0, "days": 0, "both_active": 0, "shared_right_days": 0}
    for pair in combinations_with_replacement(controls, 2):
        counts["schedules"] += 1
        expected = {key: 0 for key in SOUTH["both"]}
        tickets = []
        for i, (a, b, kind) in enumerate(pair):
            for key in SOUTH[kind]:
                expected[key] |= ((1 << (b - a)) - 1) << a
            tickets.append(
                {
                    "id": str(i),
                    "start": DAYS[a],
                    "end": DAYS[b],
                    "rights": sorted(SOUTH[kind]),
                    "optional": [],
                }
            )
        remove = set()
        keep = set()
        state = ("own", "none", "A", 1)
        seen = set()
        for n, day in enumerate(DAYS[:7]):
            counts["days"] += 1
            required = {key for key, mask in expected.items() if mask & (1 << n)}
            starts = set()
            expires = set()
            active = []
            for a, b, kind in pair:
                if a == n:
                    starts.update(SOUTH[kind])
                if b == n:
                    expires.update(SOUTH[kind])
                if a <= n < b:
                    active.append(SOUTH[kind])
            if len(active) == 2:
                counts["both_active"] += 1
                counts["shared_right_days"] += len(active[0] & active[1])
            # End old duties before adding same-day starts. Never grant a future task early.
            remove = (remove - expires) | starts
            keep = keep | starts if active else set()
            request = boundary(tickets, day)
            needs = frozenset(EAST | set(request["required"]))
            state = solve(state, needs)
            computed = catalog[state] - EAST
            for arm, rights in (
                ("remove_on_expiry", remove),
                ("wait_for_last", keep),
                ("review_active", computed),
            ):
                m = out[arm]
                for kind, delta in (("gaps", required - rights), ("excess", rights - required)):
                    if delta:
                        m["days_with_" + kind] += 1
                        m["missing_right_days" if kind == "gaps" else "excess_right_days"] += len(
                            delta
                        )
                        if (arm, kind) not in seen:
                            m["schedules_with_" + kind] += 1
                            seen.add((arm, kind))
    if any(out["review_active"].values()):
        raise ValueError("Disagreement with day-bitset oracle")
    return {**counts, "policies": out}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    data = trial()
    if args.check and load(OUTPUT) != data:
        raise SystemExit("Calendar drift")
    print(json.dumps(data, indent=2))
