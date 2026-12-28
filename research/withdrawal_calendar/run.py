"""Replay the scheduled withdrawal study or inspect one fixed illustration with dates."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.enterprise_fixture import AS_OF
from accessrisk.governance_intake import SEED, export_sample, load_sample
from accessrisk.joint_withdrawal import Ineligible, WithdrawalCatalog
from accessrisk.withdrawal_calendar import WithdrawalCalendar
from research.withdrawal_calendar import fixtures, oracle
from research.withdrawal_calendar.oracle import require

OUTPUT = Path(__file__).with_name("results.json")
REFERENCE = ROOT / "research/joint_withdrawal/results.json"


def selections(ids):
    for size in range(len(ids) + 1):
        yield from combinations(ids, size)


def overlap(calendar):
    reference = json.loads(REFERENCE.read_bytes())
    with TemporaryDirectory() as directory:
        path = Path(directory) / "synthetic"
        export_sample(path)
        digest = hashlib.sha256()
        for table in sorted(path.glob("*.csv")):
            digest.update(table.name.encode("ascii") + b"\0" + table.read_bytes())
        records = load_sample(path)
    require(digest.hexdigest() == reference["input_sha256"], "Unexpected roster")

    old = WithdrawalCatalog()
    require(old.policy_atoms == calendar.policy_atoms, "Policy dictionaries differ")
    excluded = Counter()
    eligible = subsets = subset_days = 0
    for record in records:
        try:
            previous = old.prepare(record)
        except Ineligible as outcome:
            try:
                calendar.prepare(record)
            except Ineligible as new:
                require(str(new) == str(outcome), "Exclusion differs")
                excluded[str(outcome)] += 1
                continue
            raise ValueError("Unexpected inclusion") from outcome
        review = calendar.prepare(record)
        days = oracle.daily(record)
        baseline = review.baseline()
        require(
            review.sources == previous.sources and baseline == previous.baseline(),
            "Baseline differs",
        )
        oracle.check_baseline(record, days, calendar.policy_atoms, baseline)
        eligible += 1
        for remove in selections(review.sources):
            result = review.simulate(review.employee, remove)
            shared = previous.simulate(review.employee, remove)
            require(
                all(result[key] == value for key, value in shared.items()), "Common trial differs"
            )
            oracle.check_trial(days, calendar.policy_atoms, remove, result)
            subsets += 1
            subset_days += len(days)
    require(
        len(records) == reference["cohort"]["people"]
        and excluded == reference["cohort"]["excluded"]
        and eligible == reference["cohort"]["eligible"]
        and subsets == reference["oracle"]["subsets"]
        and subset_days == reference["oracle"]["subset_days"],
        "Incomplete reference coverage",
    )
    return digest.hexdigest(), {
        "people": len(records),
        "eligible": eligible,
        "excluded": excluded,
        "subsets": subsets,
        "subset_days": subset_days,
    }


def illustrate(calendar, record):
    review = calendar.prepare(record)
    before = review.baseline()
    days = oracle.daily(record)
    oracle.check_baseline(record, days, calendar.policy_atoms, before)
    trials = []
    for remove in selections(review.sources):
        result = review.simulate(review.employee, remove)
        counts = oracle.check_trial(days, calendar.policy_atoms, remove, result)
        trials.append(
            {
                **result,
                "today_lost_items": counts[0],
                "last_end_lost_item_days": sum(oracle.last_end(days, remove)),
            }
        )
    return {**record, **before, "trials": trials}


def score(totals, actual, last):
    lost = sum(actual)
    totals["schedules"] += 1
    totals["with_new_gaps"] += int(lost > 0)
    for name, alarm in (("today", actual[0]), ("last_end", sum(last))):
        stats = totals[name]
        if lost and not alarm:
            stats["missed"] += 1
            stats["missed_case_item_days"] += lost
        elif not lost and alarm:
            stats["false_alarms"] += 1
    totals["last_end"]["wrong_windows"] += int(actual != last)


def controls(calendar):
    def prefix(mask):
        return (1 << mask.bit_length()) - 1

    n = fixtures.DAYS
    size = 1 << n
    dimensions = {"task": size - 1, "selected": size // 2, "backup": size}
    groups = {}
    for name in ("all", "prefix_only", "delayed", "split"):
        initial = {"missed": 0, "false_alarms": 0, "missed_case_item_days": 0}
        groups[name] = {
            "schedules": 0,
            "with_new_gaps": 0,
            "today": initial.copy(),
            "last_end": {**initial, "wrong_windows": 0},
        }
    for group, record, (task, selected, backup) in fixtures.grid():
        review = calendar.prepare(record)
        days = oracle.daily(record)
        oracle.check_baseline(record, days, calendar.policy_atoms, review.baseline())
        trial = review.simulate(review.employee, [1])
        actual = oracle.check_trial(days, calendar.policy_atoms, [1], trial)
        last = oracle.last_end(days, [1])
        # A third check uses raw bit positions before they became interval rows.
        expected = task & selected & ~backup
        require(actual == [3 * ((expected >> i) & 1) for i in range(n)], "Mask disagrees")
        collapsed = prefix(task) & prefix(selected) & ~prefix(backup)
        require(last == [3 * ((collapsed >> i) & 1) for i in range(n)], "Last-end mask disagrees")
        score(groups[group], actual, last)
        score(groups["all"], actual, last)
    require(groups["all"]["schedules"] == (size - 1) * (size // 2) * size, "Incomplete grid")
    return {"days": n, "dimensions": dimensions, **groups}


def study():
    calendar = WithdrawalCalendar()
    digest, checked = overlap(calendar)
    return {
        "schema": "withdrawal-calendar/1",
        "synthetic": True,
        "as_of": AS_OF.isoformat(),
        "seed": SEED,
        "input_sha256": digest,
        "overlap": checked,
        "control": controls(calendar),
        "examples": [illustrate(calendar, record) for record in fixtures.examples()],
    }


def inspect_example(example, remove):
    record = next(r for r in fixtures.examples() if r["id"] == example)
    return dated_review(record, record["focus"] if remove is None else remove)


def inspect_schedule(rows):
    """Five literal days, left to right. Grid masks use bit zero for the first day."""
    if len(rows) != 3 or any(len(s) != fixtures.DAYS or set(s) - {"0", "1"} for s in rows):
        raise ValueError("Use three five-day schedules (one bit per day)")
    if "1" not in rows[0] or rows[1][0] != "1":
        raise ValueError("Supply a nonempty task and a selected source active on the first day")
    bits = tuple(int(s[::-1], 2) for s in rows)
    group, record = fixtures.schedule(*bits)
    return {
        "days": dict(zip(("task", "selected", "backup"), rows, strict=True)),
        "group": group,
        **dated_review(record, [1]),
    }


def dated_review(record, remove):
    calendar = WithdrawalCalendar()
    review = calendar.prepare(record)
    trial = review.simulate(review.employee, remove)
    result = {**review.baseline(), **trial, "as_of": AS_OF.isoformat(), "synthetic": True}
    for field in ("prior", "impact", "outside_removed", "optional_lost"):
        result[field] = calendar.dated(result[field])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--example", choices=[r["id"] for r in fixtures.examples()])
    mode.add_argument(
        "--schedule",
        nargs=3,
        metavar=("TASK", "SELECTED", "BACKUP"),
        help="Five days in order, 1 for active. Remove the selected source.",
    )
    parser.add_argument("--remove", type=int, nargs="*", help="Employee-local IDs for --example")
    args = parser.parse_args()
    if args.example:
        try:
            result = inspect_example(args.example, args.remove)
        except ValueError as error:
            parser.error(str(error))
        print(json.dumps(result, indent=2))
        return
    if args.remove is not None:
        parser.error("--remove requires --example")
    if args.schedule:
        try:
            result = inspect_schedule(args.schedule)
        except ValueError as error:
            parser.error(str(error))
        print(json.dumps(result, indent=2))
        return
    result = study()
    data = (
        json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()
    if args.write:
        OUTPUT.write_bytes(data)
    if OUTPUT.read_bytes() != data:
        raise SystemExit("Calendar replay differs from the saved study")
    print(json.dumps({k: result[k] for k in ("overlap", "control")}, sort_keys=True))


if __name__ == "__main__":
    main()
