"""Compare bounded least-privilege search with a set-based exhaustive reference."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from itertools import combinations
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter_ns

from accessrisk.enterprise_catalog import build_catalog
from accessrisk.least_privilege import MAX_ATOMS, MAX_CANDIDATES, MAX_CONFLICTS, MAX_PLANS, solve

OUTPUT = Path(__file__).resolve().parents[1] / "web/least-privilege-data.js"
SEED = 20261213
GROUPS = ("coverage", "ceiling", "separation", "alternatives", "mixed")
TRIALS = 5000


def exhaustive(*, required, allowed, held, candidates, conflicts, limit):
    """Try every subset without bitsets, search pruning, or the solver's filters."""

    def compliant(atoms):
        if not atoms.issubset(allowed):
            return False
        by_region = {}
        for action, _, region in atoms:
            by_region.setdefault(region, set()).add(action)
        return not any(
            left in actions and right in actions
            for actions in by_region.values()
            for left, right in conflicts
        )

    if not compliant(held):
        return "existing_violation", [], 0, None

    visited = 0
    valid = []
    for n in range(len(candidates) + 1):
        for selection in combinations(sorted(candidates), n):
            visited += 1
            effective = held.union(*(candidates[key] for key in selection))
            if not required <= effective or not compliant(effective):
                continue
            redundant = any(
                required <= held.union(*(candidates[k] for k in selection if k != drop))
                for drop in selection
            )
            if not redundant:
                valid.append(
                    {
                        "roles": list(selection),
                        "role_count": len(selection),
                        "extra": len(effective - required),
                        "total": len(effective),
                        "added": len(effective - held),
                    }
                )
    if not valid:
        return "infeasible", [], visited, None
    valid.sort(key=lambda plan: (plan["extra"], plan["role_count"], plan["roles"]))
    by_count = min(valid, key=lambda plan: (plan["role_count"], plan["extra"], plan["roles"]))
    return "optimal", valid[:limit], visited, by_count


def instances(trials: int, seed: int):
    random = Random(seed)
    base = [(f"read{n}", f"f{n}", area) for n in range(4) for area in ("east", "west")]
    duties = [(op, "account", area) for op in ("make", "check") for area in ("east", "west")]

    def subset(pool, p):
        return {atom for atom in pool if random.random() < p}

    for i in range(trials):
        group = GROUPS[i % len(GROUPS)]
        conflict = {("make", "check")} if group in ("separation", "mixed") else set()
        pool = base + duties if conflict else base
        allowed = set(pool)
        held = subset(base, 0.12)
        required = subset(base, 0.4)
        if group == "ceiling":
            allowed = subset(pool, 0.75)
            held &= allowed
            required &= allowed
        elif group == "mixed":
            held = subset(pool, 0.24)
            allowed = subset(pool, 0.74)
            required = subset(pool, 0.3)
        candidates = {f"r{n}": subset(pool, 0.32) for n in range(random.randrange(10))}
        if group == "alternatives":
            required = set(base[:4])
            held = subset(base[4:], 0.15)
            candidates.update(
                {
                    "wide": set(base[:6]),
                    "left": set(base[:2]),
                    "right": set(base[2:4]),
                }
            )
        yield (
            group,
            {
                "required": required,
                "allowed": allowed,
                "held": held,
                "candidates": candidates,
                "conflicts": conflict,
                "limit": random.randint(1, 5),
            },
        )


def compare(trials=TRIALS, seed=SEED):
    cases = {group: Counter() for group in GROUPS}
    statuses = Counter()
    for group, case in instances(trials, seed):
        result = solve(**case)
        status, plans, subsets, by_count = exhaustive(**case)
        row = cases[group]
        row["trials"] += 1
        row["subsets"] += subsets
        row["mismatches"] += int(status != result["status"] or plans != result["plans"])
        statuses[status] += 1
        row["optimal"] += int(status == "optimal")
        counted = bool(plans and plans[0]["roles"])
        row["nonempty"] += int(counted)
        row["role_first_worse"] += int(counted and by_count["extra"] > plans[0]["extra"])
    totals = Counter()
    for row in cases.values():
        totals.update(row)
    return {"seed": seed, **totals, "status_counts": dict(statuses), "groups": cases}


def counterexample():
    actions = {row["id"]: row for row in build_catalog()["actions"]}

    def access(name):
        return {(name, field, "east") for field in actions[name]["fields"]}

    orders, contacts = access("order_lookup"), access("contact_masked")
    optional = access("order_summary")
    role_sets = {"orders": orders, "contacts": contacts, "service": orders | contacts | optional}
    case = {
        "required": orders | contacts,
        "allowed": orders | contacts | optional,
        "held": set(),
        "candidates": role_sets,
        "conflicts": set(),
        "limit": 3,
    }
    result = solve(**case)
    _, plans, _, baseline = exhaustive(**case)
    if result["plans"] != plans:
        raise ValueError("Counterexample disagrees with enumeration")
    return {
        "required": len(case["required"]),
        "allowed": len(case["allowed"]),
        "region": "east",
        "candidates": {key: len(atoms) for key, atoms in role_sets.items()},
        "titles": {"orders": "订单只读", "contacts": "客户核对", "service": "客服综合岗"},
        "optional_fields": sorted(field for _, field, _ in optional),
        "best": plans[0],
        "role_first": baseline,
    }


def stress_cases():
    def atom(n):
        return "read", f"field{n}", "east"

    def make(group_count, copies):
        return {f"r{i:02}": {atom(i % group_count)} for i in range(group_count * copies)}

    roles = make(6, 3)
    base = {
        "required": {atom(n) for n in range(6)},
        "allowed": {atom(n) for n in range(6)},
        "held": set(),
        "conflicts": set(),
        "candidates": roles,
    }
    yield "alternatives_18", base
    split = make(9, 2)
    for i, rights in enumerate(split.values()):
        if i % 9 in (7, 8):
            rights.add(("make" if i % 9 == 7 else "check", "account", "east"))
    yield (
        "incompatible_18",
        base
        | {
            "required": {atom(n) for n in range(9)},
            "allowed": set.union(*split.values()),
            "conflicts": {("make", "check")},
            "candidates": split,
        },
    )
    dense = {f"r{i:02}": {atom(n) for n in range(i, MAX_ATOMS, 18)} for i in range(18)}
    yield (
        "full_universe",
        base
        | {
            "required": set.union(*dense.values()),
            "allowed": set.union(*dense.values()),
            "candidates": dense,
        },
    )
    yield "over_limit", base | {"candidates": roles | {"r18": {atom(0)}}}


def study():
    stats = compare()
    if stats["mismatches"]:
        raise ValueError("Solver does not match independent exhaustive search")
    stress = []
    for name, case in stress_cases():
        result = solve(**case)
        if name in {"alternatives_18", "incompatible_18"}:
            status, plans, _, _ = exhaustive(**case, limit=3)
            if status != result["status"] or plans != result["plans"]:
                raise ValueError("Stress result disagrees with exhaustive search")
        stress.append(
            {
                "name": name,
                "atoms": len(case["allowed"]),
                **{
                    k: result[k]
                    for k in ("status", "candidate_count", "visited", "evaluated", "reason")
                },
            }
        )
    return {
        "schema": 1,
        "oracle": stats,
        "counterexample": counterexample(),
        "stress": stress,
        "limits": {
            "candidates": MAX_CANDIDATES,
            "atoms": MAX_ATOMS,
            "conflicts": MAX_CONFLICTS,
            "plans": MAX_PLANS,
        },
    }


def benchmark():
    for name, case in stress_cases():
        solve(**case)
        times = []
        for _ in range(21):
            start = perf_counter_ns()
            solve(**case)
            times.append((perf_counter_ns() - start) / 1e6)
        print(f"{name} median {median(times):.3f} ms, range {min(times):.3f}–{max(times):.3f} ms")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument(
        "--check", action="store_true", help="Recompute without changing the artifact"
    )
    parser.add_argument("--benchmark", action="store_true", help="Report local timings separately")
    args = parser.parse_args()
    body = json.dumps(study(), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    payload = f"window.LEAST_PRIVILEGE = {body};\n".encode()
    if args.check:
        if args.output.read_bytes() != payload:
            raise SystemExit("Least-privilege results differ from the reconstructed artifact")
    else:
        args.output.write_bytes(payload)
    print(f"{hashlib.sha256(payload).hexdigest()}  {args.output}")
    if args.benchmark:
        benchmark()


if __name__ == "__main__":
    main()
