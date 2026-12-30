"""Compare complete synthetic work orders under separate Odoo and Grafana limits."""

import argparse
import json
import sys
from dataclasses import asdict, dataclass, field
from itertools import product
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.cross_review import conflicts, ordered
from accessrisk.quote_scope import fingerprint
from accessrisk.term_review import check
from research.blind_review.design import digest, export_json
from research.quote_scope.combined import run as combined
from research.quote_scope.combined.design import CONTROL, cohort, pending, route
from research.quote_scope.design import simulation

REPORT = HERE / "results.json"
ARMS = ("fixed", "expanded")
PRIORITIES = ("coverage", "duties")
WINDOWS = tuple(product(range(13), repeat=2))
DEFAULT = ("expanded", "duties", 6, 3)


@dataclass(frozen=True)
class Job:
    id: str
    erp: int
    boards: int
    conflicts: int
    gaps: int
    excess: int


def job(row, card):
    """Only a complete bounded path can earn all of its starting benefits."""
    check(
        row["arm"] == "bounded"
        and all(card[k] == row[k] for k in ("id", "arm", "erp", "board"))
        and card["held"] is False
        and card["terminal_exact"] is True
        and card["path_exact"] is True,
        "Expected a complete bounded path for this account pair",
    )
    plan = row["plan"]
    check(
        plan["policy"] == "strict" and all(plan[k] == card[k] for k in ("required", "allowed")),
        "Wrong quotation target",
    )
    required, allowed = set(card["required"]), set(card["allowed"])
    steps = card["steps"]
    for i, (step, expected) in enumerate(zip(steps, route(row), strict=True)):
        rights = set(step["orders"]) | set(step["dashboards"])
        check(
            step["step"] == i
            and step["system"] == expected["system"]
            and rights == set(expected["rights"])
            and step["gaps"] == ordered(required - rights)
            and step["excess"] == ordered(rights - allowed)
            and type(step["conflicts"]) is int
            and step["conflicts"] == len(conflicts(rights)),
            "Path or business outcome differs from the strict order",
        )
    start = steps[0]
    changes = [s["system"] for s in steps[1:]]
    check(
        start["system"] == "start" and changes and set(changes) <= {"Odoo", "Grafana"},
        "Expected a readback followed by provider changes",
    )
    return Job(
        row["id"],
        changes.count("Odoo"),
        changes.count("Grafana"),
        start["conflicts"],
        len(start["gaps"]),
        len(start["excess"]),
    )


def inputs(doc, rows):
    people = [r for r in rows if r["arm"] == "bounded"]
    bounded = {r["id"]: r for r in people}
    check(
        doc["schema"] == "accessrisk.combined-results.v1"
        and doc["synthetic_owner_decisions"] is True
        and len(people) == len(bounded) == 12
        and bounded.keys() == doc["people"].keys(),
        "Expected the original twelve synthetic employees",
    )
    jobs = [job(bounded[k], doc["people"][k]) for k in sorted(bounded)]
    check(
        sum(j.erp for j in jobs) == sum(j.boards for j in jobs) == 12,
        "Window bounds no longer cover the cohort",
    )
    held = {arm: [] for arm in ARMS}
    for arm, code in product(ARMS, sorted(bounded)):
        row = bounded[code]
        trial = {**row, "approvals": simulation(row["plan"], arm)}
        waiting = pending(trial)
        check(
            waiting == (["company"] if arm == "fixed" and code == CONTROL else []),
            "Approval assumptions changed",
        )
        if waiting:
            held[arm].append(code)
    return jobs, held


class Benefit(NamedTuple):
    conflicts: int = 0
    people: int = 0
    gaps: int = 0
    excess: int = 0

    def rank(self, priority):
        if priority == "coverage":
            return self
        return self.conflicts, self.gaps, self.excess, self.people


@dataclass(frozen=True)
class Best:
    benefit: Benefit = field(default_factory=Benefit)
    count: int = 1
    example: tuple[str, ...] = ()
    required: frozenset[str] = frozenset()
    possible: frozenset[str] = frozenset()

    def include(self, order):
        value = self.benefit
        return Best(
            Benefit(
                value.conflicts + order.conflicts,
                value.people + 1,
                value.gaps + order.gaps,
                value.excess + order.excess,
            ),
            self.count,
            (order.id, *self.example),
            self.required | {order.id},
            self.possible | {order.id},
        )


def merge(skip, take, priority):
    if skip.benefit != take.benefit:
        return max((skip, take), key=lambda candidate: candidate.benefit.rank(priority))
    # The families are disjoint: only the second one includes the current person.
    return Best(
        skip.benefit,
        skip.count + take.count,
        min(skip.example, take.example),
        skip.required & take.required,
        skip.possible | take.possible,
    )


def solve(jobs, priority):
    """0/1 dynamic program. Each state covers all sets fitting *at most* both limits."""
    check(priority in PRIORITIES, "Unknown priority")
    table = dict.fromkeys(WINDOWS, Best())
    # Prepending successively smaller IDs keeps every example in ASCII order.
    for order in sorted(jobs, key=lambda j: j.id, reverse=True):
        previous = table
        table = previous.copy()
        for (erp, boards), skip in previous.items():
            if order.erp <= erp and order.boards <= boards:
                tail = previous[erp - order.erp, boards - order.boards]
                table[erp, boards] = merge(skip, tail.include(order), priority)
    return table


def cases(jobs, held):
    by_id = {j.id: j for j in jobs}
    for arm, priority in product(ARMS, PRIORITIES):
        available = [j for j in jobs if j.id not in held[arm]]
        for (erp, boards), best in solve(available, priority).items():
            chosen = [by_id[k] for k in best.example]
            yield {
                "arm": arm,
                "priority": priority,
                "erp": erp,
                "boards": boards,
                "used_erp": sum(j.erp for j in chosen),
                "used_boards": sum(j.boards for j in chosen),
                **best.benefit._asdict(),
                "count": best.count,
                "example": list(best.example),
                "required": sorted(best.required),
                "possible": sorted(best.possible),
            }


def derive():
    # Reconcile both archived directions and require byte equality with combined/results.json.
    source = combined.checked()
    jobs, held = inputs(source, cohort())
    grid = {(r["arm"], r["priority"], r["erp"], r["boards"]): r for r in cases(jobs, held)}
    summary = {"cases": len(grid), "windows_per_priority": len(WINDOWS)}
    for arm in ARMS:
        summary[arm] = {
            "held": held[arm],
            "priority_differences": sum(
                grid[arm, "coverage", e, b]["example"] != grid[arm, "duties", e, b]["example"]
                for e, b in WINDOWS
            ),
            "tied_windows": {
                p: sum(grid[arm, p, e, b]["count"] > 1 for e, b in WINDOWS) for p in PRIORITIES
            },
        }
    return {
        "schema": "accessrisk.quote-waves.v1",
        "synthetic_owner_decisions": True,
        "combined_sha256": digest(export_json(source)),
        "jobs": [asdict(j) for j in jobs],
        "summary": summary,
        "example": grid[DEFAULT],
        "cases_sha256": fingerprint(list(grid.values())),
    }, grid


def checked(build=False):
    report, grid = derive()
    raw = export_json(report)
    if build:
        REPORT.write_bytes(raw)
    check(REPORT.read_bytes() == raw, "Different archived capacity analysis")
    return report, grid


def arguments(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Verify the archive and print counts")
    mode.add_argument("--build", action="store_true", help="Rebuild only waves/results.json")
    mode.add_argument("--all", action="store_true", help="Print all 676 cases as one JSON array")
    cli.add_argument("--arm", choices=ARMS, help="Company approval scenario (default expanded)")
    cli.add_argument("--priority", choices=PRIORITIES, help="Benefit order (default duties)")
    cli.add_argument("--erp", type=int, choices=range(13), metavar="0..12", help="Odoo limit (6)")
    cli.add_argument(
        "--boards", type=int, choices=range(13), metavar="0..12", help="Grafana limit (3)"
    )
    args = cli.parse_args(argv)
    fields = args.arm, args.priority, args.erp, args.boards
    if (args.check or args.build or args.all) and any(x is not None for x in fields):
        cli.error("Single-case options cannot be combined with --check, --build or --all")
    key = tuple(d if x is None else x for d, x in zip(DEFAULT, fields, strict=True))
    return args, key


def main():
    args, key = arguments()
    report, grid = checked(build=args.build)
    if args.all:
        print(json.dumps(list(grid.values()), separators=(",", ":")))
    else:
        print(json.dumps(report["summary"] if args.check or args.build else grid[key], indent=2))


if __name__ == "__main__":
    main()
