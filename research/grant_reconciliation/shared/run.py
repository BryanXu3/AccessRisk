"""Offline two-person policy experiment using only recorded synthetic evidence."""

import argparse
import json
import sys
from collections import Counter
from itertools import permutations, product
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
AREAS = ("east", "south", "west", "north")
FIELDS = ("order_id", "region", "phone", "state", "case_status", "service", "control_only")
BITS = (16, 0, 32, 64, 128, 256, 512)  # Every remaining role includes the region selector.
KEYS = tuple(f"{area}.{field}" for area, field in product(AREAS, FIELDS))
PAIR, SIX = 32, 496
SOUTH, NORTH = 2, 8
PEOPLE = ("A", "B")
JOBS = (("east", "north"), ("south",))
NEED = tuple(frozenset(f"{r}.{c}" for r in job for c in FIELDS[:6]) for job in JOBS)

# Row predicate and column template per role, then the two group memberships.
LABELS = ("G.rows", "G.cols", "A.rows", "A.cols", "B.rows", "B.cols", "A.in_G", "B.in_G")
START = (SOUTH, SIX, NORTH, PAIR, SOUTH, SIX, True, True)
DOMAINS = (range(16), (PAIR, SIX)) * 3 + ((False, True),) * 2


def require(condition, message):
    if not condition:
        raise ValueError(message)


def status(code):
    """Combine simultaneously applicable SELECT rights and permissive rows separately."""
    if code is None:
        return "D" * 28
    return "".join(
        "D" if bit and not code & bit else "V" if code & row else "F"
        for row, bit in product((1, 2, 4, 8), BITS)
    )


def cells(text):
    return frozenset(key for key, marker in zip(KEYS, text, strict=True) if marker == "V")


# No saved or generated solution is used as a decision oracle.
VIS = tuple(cells(status(code)) for code in range(1024))


def archived(root):
    """Check the restricted access model against two existing independent fixture sets."""
    grid = json.loads((root / "research/grant_reconciliation/database/results.json").read_bytes())
    raw = (root / "web/grant-acceptance-data.js").read_text()
    older = json.loads(raw.removeprefix("window.GRANT_ACCEPTANCE = ").removesuffix(";\n"))
    require(grid["schema"] == "accessrisk/pg-grid-1", "Unexpected grid schema")
    require(older["schema"] == "grant-acceptance/1", "Unexpected acceptance schema")
    require(grid["selection_bits"] == [*AREAS, *(f for f in FIELDS if f != "region")], "Bit order")
    for source in (grid, older):
        require(source["synthetic"] is True and source["postgres"].startswith("17."), "Source")
        require(source["regions"] == list(AREAS) and source["columns"] == list(FIELDS), "Order")
    readings = grid["cells"]
    require(len(readings) == 1024, "Incomplete grid")
    require(all(status(i) == text for i, text in enumerate(readings)), "Single-role drift")

    # The existing ten-case fixture has a different pair of roles. These values
    # transcribe its SQL control settings, including no membership and control_only.
    direct, team = 497, 547
    controls = {
        "matched": direct,
        "missing_column": direct - 256,
        "wide_rows": SIX | 15,
        "table_grant": direct | 512,
        "inherited": direct | team,
        "residual": team,
        "no_policy": SIX,
        "bad_mask": direct,
        "repaired": direct,
        "revoked": None,
    }
    labels = {"visible": "V", "denied": "D", "filtered": "F"}
    seen = {}
    for (name, mask), case in zip(controls.items(), older["cases"], strict=True):
        rows = case["cells"]
        require(len(rows) == len(AREAS) and all(len(r) == len(FIELDS) for r in rows), "Grid shape")
        recorded = "".join(labels[v] for row in rows for v in row)
        require(case["id"] == name and status(mask) == recorded, "Acceptance drift")
        seen[name] = cells(recorded)
    separate = seen["matched"] | seen["residual"]
    return readings, {
        "postgres": grid["postgres"],
        "grid_settings": len(readings),
        "grid_cells": sum(map(len, readings)),
        "ten_case_cells": len(seen) * 28,
        "separate_union": len(separate),
        "joint_visibility": len(seen["inherited"]),
        "only_together": sorted(seen["inherited"] - separate),
    }


def profiles(state):
    rows, cols, a_rows, a_cols, b_rows, b_cols, a_member, b_member = state
    group = rows | cols
    # OR the flags, not the visible cells. One role can supply a field
    # while another provides the permissive row policy for that field.
    return (
        a_rows | a_cols | (group if a_member else 0),
        b_rows | b_cols | (group if b_member else 0),
    )


def observation(state):
    return tuple(VIS[code] for code in profiles(state))


def steps(goal, split_rows):
    for i, (old, new) in enumerate(zip(START, goal, strict=True)):
        if old == new:
            continue
        if split_rows and i in (0, 2, 4):
            for bit in (1, 2, 4, 8):
                if (old ^ new) & bit:
                    yield i, bit
        else:
            yield i, None


def label(i, value):
    if i in (0, 2, 4):
        shown = "+".join(area for j, area in enumerate(AREAS) if value & (1 << j)) or "none"
    elif i in (1, 3, 5):
        shown = "six" if value == SIX else "pair"
    else:
        shown = "yes" if value else "no"
    return f"{LABELS[i]}={shown}"


def walk(goal, order):
    state = list(START)
    trace = []
    for i, bit in order:
        before = observation(state)
        state[i] = goal[i] if bit is None else state[i] ^ bit
        after = observation(state)
        loss, excess = [], []
        for job, old, new in zip(NEED, before, after, strict=True):
            # Compare each pair of adjacent commits by person and cell.
            loss.append(len((job & old) - new))
            excess.append(len(new - old - job))
        trace.append(
            {
                "edit": label(i, state[i]),
                "profiles": profiles(state),
                "required_lost": loss,
                "extra_gained": excess,
                "missing": sum(len(job - v) for job, v in zip(NEED, after, strict=True)),
                "outside": sum(len(v - job) for job, v in zip(NEED, after, strict=True)),
            }
        )
    require(tuple(state) == goal, "Incomplete change order")
    return trace


def search(editable, *, a_only=False, split_rows=False):
    space = [values if i in editable else (START[i],) for i, values in enumerate(DOMAINS)]
    checked = exact = 0
    best, goals = None, []
    for state in product(*space):
        checked += 1
        a, b = observation(state)
        if a != NEED[0] or (not a_only and b != NEED[1]):
            continue
        exact += 1
        edits = tuple(steps(state, split_rows))
        if best is None or len(edits) < best:
            best = len(edits)
            goals = []
        if len(edits) == best:
            goals.append((state, edits))

    # Each independently writable control must change at least once. Every
    # shortest path to a nearest goal visits each differing control once.
    routes = []
    summary = Counter()
    for goal, edits in goals:
        for order in permutations(edits):
            trace = walk(goal, order)
            loss = any(any(step["required_lost"]) for step in trace)
            extra = any(any(step["extra_gained"]) for step in trace)
            safe = not (loss or extra)
            summary["safe"] += safe
            summary["work_loss"] += loss
            summary["expansion"] += extra
            routes.append({"safe": safe, "steps": trace})
    return {
        "states": checked,
        "exact_states": exact,
        "min_edits": best,
        "nearest_states": len(goals),
        "shortest_orders": len(routes),
        "safe_orders": summary["safe"],
        "orders_with_loss": summary["work_loss"],
        "orders_with_expansion": summary["expansion"],
        "routes": routes,
    }


def study(root=ROOT):
    readings, reference = archived(root)
    runs = {
        "single_target": search((0, 1, 2, 3, 6), a_only=True),
        "joint": search(range(8)),
        "shared_only": search((0, 1)),
        "personal_A_only": search((2, 3, 6)),
        "single_target_row_bits": search((0, 1, 2, 3, 6), a_only=True, split_rows=True),
    }
    before = observation(START)
    codes = set(profiles(START))
    for result in runs.values():
        for route in result["routes"]:
            for step in route["steps"]:
                codes.update(step["profiles"])
    return {
        "schema": "two-person-grant-study/1",
        "synthetic": True,
        "database_queries": 0,
        "archived": reference,
        "people_in_order": PEOPLE,
        "required": [sorted(job) for job in NEED],
        "start": {
            "controls": [label(i, value) for i, value in enumerate(START)],
            "profiles": profiles(START),
            "prior_gaps": [sorted(job - seen) for job, seen in zip(NEED, before, strict=True)],
            "prior_extra": [sorted(seen - job) for job, seen in zip(NEED, before, strict=True)],
        },
        "archived_single_group_visible_by_profile": {
            str(c): sorted(cells(readings[c])) for c in sorted(codes)
        },
        "comparisons": runs,
    }


def encode(result):
    return (json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument(
        "--case",
        choices=(
            "single_target",
            "joint",
            "shared_only",
            "personal_A_only",
            "single_target_row_bits",
        ),
    )
    args = parser.parse_args()
    results = study()
    if args.check:
        require(encode(results) == (HERE / "results.json").read_bytes(), "Result drift")
        for name, row in results["comparisons"].items():
            print(name, {k: v for k, v in row.items() if k != "routes"})
    elif args.case:
        print(json.dumps(results["comparisons"][args.case], indent=2))
    else:
        sys.stdout.buffer.write(encode(results))


if __name__ == "__main__":
    main()
