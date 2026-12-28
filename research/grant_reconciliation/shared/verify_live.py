"""Offline checks for all recorded reader cells, grants and transaction boundaries."""

import copy
import json
import re
import sys
from collections import Counter
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))

from research.grant_reconciliation.shared import run


def check(condition):
    if not condition:
        raise ValueError("Unexpected reader observation or incomplete route")


def flags(template):
    check(template in ("six", "pair"))
    return [
        name in ("region", "phone") or (template == "six" and name != "control_only")
        for name in run.FIELDS
    ]


def audit(data, model):
    check(data["schema"] == "two-reader-replay/1" and data["synthetic"] is True)
    check(data["regions"] == list(run.AREAS) and data["columns"] == list(run.FIELDS))
    check(re.fullmatch(r"17\.\d+", data["postgres"]))
    initial = dict(label.split("=") for label in model["start"]["controls"])
    totals, pending_codes = Counter(), Counter()
    used = set()

    def inspect(index, edits, profiles):
        check(type(index) is int and 0 <= index < len(data["samples"]))
        used.add(index)
        sample = data["samples"][index]
        controls = {**initial, **dict(action.split("=") for action in edits)}
        expected = {r: [controls[r + ".rows"], flags(controls[r + ".cols"])] for r in "GAB"}
        check(run.encode(sample["roles"]) == run.encode(expected))
        check(sample["readers"].keys() == set(run.PEOPLE))
        totals["full_checkpoints"] += 1
        seen = []
        for person, code in zip(run.PEOPLE, profiles, strict=True):
            measured = sample["readers"][person]
            team = controls[person + ".in_G"] == "yes"
            check(measured["member"] is team)
            grants = [
                own or (team and shared)
                for own, shared in zip(expected[person][1], expected["G"][1], strict=True)
            ]
            check(run.encode(measured["columns"]) == run.encode(grants))
            cells = measured["cells"]
            check(cells == run.status(code))
            visible = run.cells(cells)
            masks = [r for r in run.AREAS if r + ".phone" in visible]
            check(measured["mask_verified"] == masks)
            totals["verified_masks"] += len(masks)
            totals["cell_probes"] += len(cells)
            seen.append(visible)
        return seen

    def baseline(index):
        return inspect(index, [], model["start"]["profiles"])

    committed = {}
    expected = [
        (mode, route)
        for mode in ("joint", "personal_A_only")
        for route in model["comparisons"][mode]["routes"]
    ]
    for branch, (mode, route) in zip(data["separate"], expected, strict=True):
        actions = [s["edit"] for s in route["steps"]]
        check(branch["mode"] == mode and branch["actions"] == actions)
        before = baseline(branch["states"][0])
        lost = expanded = False
        pairs = zip(branch["states"][1:], route["steps"], strict=True)
        for i, (index, step) in enumerate(pairs, 1):
            after = inspect(index, actions[:i], step["profiles"])
            for j, need in enumerate(run.NEED):
                losses = (before[j] & need) - after[j]
                extras = after[j] - before[j] - need
                check(len(losses) == step["required_lost"][j])
                check(len(extras) == step["extra_gained"][j])
                lost |= bool(losses)
                expanded |= bool(extras)
            before = after
        check(tuple(before) == run.NEED and route["safe"] == (not lost and not expanded))
        committed[tuple(actions)] = branch["states"][-1], route["steps"][-1]["profiles"]
        totals["separate_orders"] += 1
        totals["orders_with_expansion"] += expanded
        totals["orders_with_loss"] += lost
        totals["safe_" + mode] += route["safe"]

    edits = ["G.rows=east", "B.in_G=no"]
    combinations = product(("commit", "rollback"), (edits, edits[::-1]))
    for branch, (end, order) in zip(data["transactions"], combinations, strict=True):
        check(branch["outcome"] == end and branch["actions"] == order)
        baseline(branch["before"])
        check(len(branch["pending"]) == 2)
        for i, state in enumerate(branch["pending"], 1):
            expected_lock = ["AccessExclusiveLock"] if edits[0] in order[:i] else []
            check(state["writer_table_locks"] == expected_lock)
            check(state["readers"].keys() == set(run.PEOPLE))
            for actual in state["readers"].values():
                check(actual["member"] is True)
                # A timeout has no V/D/F meaning. Count only the targeted statement.
                code = actual["east.service"]
                check(code in ("55P03", "F"))
                pending_codes[code] += 1
        if end == "rollback":
            check(branch["after"] == branch["before"])
            baseline(branch["after"])
        else:
            index, codes = committed[tuple(order)]
            check(branch["after"] == index)
            check(tuple(inspect(index, order, codes)) == run.NEED)
        totals["atomic_" + end] += 1
    check(used == set(range(len(data["samples"]))))
    return {**totals, "pending_east_service": dict(pending_codes)}


def check_saved(data, model):
    check(run.encode(audit(data, model)) == run.encode(data["summary"]))
    # Compare the two targeted observations per reader in this recording.
    # The live capture always issues the queries, even when a lock is held.
    for branch in data["transactions"]:
        expected = ["55P03", "55P03"] if branch["actions"][0] == "G.rows=east" else ["F", "55P03"]
        for reader in run.PEOPLE:
            seen = [step["readers"][reader]["east.service"] for step in branch["pending"]]
            check(seen == expected)


def swap_pending(data):
    # Preserve aggregate counts while attributing a timeout to the wrong order.
    a, b = [case["pending"][0]["readers"]["A"] for case in data["transactions"][:2]]
    a["east.service"], b["east.service"] = b["east.service"], a["east.service"]


def main():
    data = json.loads((HERE / "live_results.json").read_bytes())
    model = run.study()
    check_saved(data, model)
    for corrupt in (
        swap_pending,
        lambda d: d["samples"][0]["readers"]["A"].update(member=False),
        lambda d: d["samples"][0]["roles"]["G"][1].reverse(),
        lambda d: d["samples"][0]["readers"]["B"].update(cells="F" * 28),
        lambda d: d["samples"][0]["readers"]["B"].update(mask_verified=[]),
        lambda d: d["separate"][0]["states"].pop(),
        lambda d: d["transactions"][0]["pending"][0]["writer_table_locks"].clear(),
        lambda d: d["transactions"][0]["pending"][0]["readers"]["A"].update({"east.service": "D"}),
        lambda d: d["transactions"][0]["pending"][0]["readers"]["A"].update({"east.service": "F"}),
        lambda d: d["transactions"][-1].update(after=d["transactions"][0]["after"]),
    ):
        changed = copy.deepcopy(data)
        corrupt(changed)
        try:
            check_saved(changed, model)
        except ValueError:
            continue
        raise ValueError("Invalid evidence accepted")
    print(data["postgres"], data["summary"])


if __name__ == "__main__":
    main()
