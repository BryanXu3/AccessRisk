"""Count all minimum plans and rank their reads on the approved setting."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[3]
    sys.path[:0] = [str(root / "src"), str(root)]

from research.grant_reconciliation.audit.run import CELLS, read_grid


def analyze(rows: list[str], target: int = 497) -> dict:
    """A bit in column j means that recording j would exclude that alternative."""
    goal = rows[target]
    needed = ((1 << len(rows)) - 1) ^ (1 << target)
    masks = [
        sum(1 << i for i, value in enumerate(column) if value != expected)
        for expected, column in zip(goal, zip(*rows, strict=True), strict=True)
    ]
    phones = {i for i, cell in enumerate(CELLS) if cell.endswith(".phone")}
    other = [i for i in range(len(goal)) if i not in phones]
    twins = [
        i for i, row in enumerate(rows) if i != target and all(row[c] == goal[c] for c in other)
    ]
    frontier = []
    for size in range(len(goal) + 1):
        examined = 0
        minimum_left = len(rows)
        costs = Counter()
        example = None
        for plan in combinations(range(len(goal)), size):
            examined += 1
            cover = 0
            for pos in plan:
                cover |= masks[pos]
            minimum_left = min(minimum_left, (needed ^ cover).bit_count())
            if cover == needed:
                visible = [pos for pos in plan if goal[pos] == "V"]
                cost = len(visible), sum(pos in phones for pos in visible)
                costs[cost] += 1
                candidate = (cost, plan)
                if example is None or candidate < example:
                    example = candidate
        frontier.append(minimum_left)
        if example is not None:
            (reads, phone_reads), chosen = example
            return {
                "target": target,
                "minimum_left_by_budget": frontier,
                "size": size,
                "examined_at_size": examined,
                "identifying": sum(costs.values()),
                "min_visible": reads,
                "min_visible_plans": sum(n for (v, _), n in costs.items() if v == reads),
                "min_phone_at_min_visible": phone_reads,
                "tied": costs[example[0]],
                "example": [f"{CELLS[i]}={goal[i]}" for i in chosen],
                "indistinguishable_without_phone": twins,
            }
    raise ValueError("No plan separates this target")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data, _ = read_grid()
    report = analyze(data["cells"])
    if args.check and report != {
        "target": 497,
        "minimum_left_by_budget": [1023, 255, 63, 15, 3, 1, 0],
        "size": 6,
        "examined_at_size": 376740,
        "identifying": 960,
        "min_visible": 1,
        "min_visible_plans": 720,
        "min_phone_at_min_visible": 0,
        "tied": 576,
        "example": [
            "east.order_id=V",
            "east.control_only=D",
            "south.phone=F",
            "south.state=F",
            "west.case_status=F",
            "north.service=F",
        ],
        "indistinguishable_without_phone": [465],
    }:
        raise ValueError("Exposure analysis changed")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
