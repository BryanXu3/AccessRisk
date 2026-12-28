"""Independent set-based check of saved routes, without the optimizer or its bit codes."""

import json
from itertools import combinations, product
from pathlib import Path

DATA = json.loads(Path(__file__).with_name("results.json").read_bytes())
NAMES = ("A", "B")
SIX = ("order_id", "region", "phone", "state", "case_status", "service")
PAIR = ("region", "phone")
REGIONS = ("east", "south", "west", "north")
ROW_SETS = [
    "+".join(selection) or "none"
    for length in range(5)
    for selection in combinations(REGIONS, length)
]


def rights(rows, columns):
    return {f"{region}.{field}" for region, field in product(rows, columns)}


def read(settings, who):
    roles = [who, "G"] if settings[who + ".in_G"] == "yes" else [who]
    rows, columns = set(), set()
    for role in roles:
        policy = settings[role + ".rows"]
        if policy != "none":
            rows.update(policy.split("+"))
        columns.update(SIX if settings[role + ".cols"] == "six" else PAIR)
    return rights(rows, columns)


def inspect(settings, profiles):
    seen = [read(settings, p) for p in NAMES]
    reference = DATA["archived_single_group_visible_by_profile"]
    assert seen == [set(reference[str(code)]) for code in profiles]
    return seen


def neighbors(settings, mode):
    owners = {
        "joint": "AGB",
        "shared_only": "G",
        "personal_A_only": "A",
        "single_target": "AG",
        "single_target_row_bits": "AG",
    }
    for key, current in settings.items():
        if key[0] not in owners[mode]:
            continue
        choices = {"rows": ROW_SETS, "cols": ("pair", "six"), "in_G": ("yes", "no")}
        for value in choices[key.split(".")[1]]:
            if value == current:
                continue
            if mode.endswith("row_bits") and key.endswith("rows"):
                old = set(current.split("+")) - {"none"}
                new = set(value.split("+")) - {"none"}
                if len(old ^ new) != 1:
                    continue
            yield f"{key}={value}", {**settings, key: value}


def shortest_orders(start, mode, duty):
    # Generate all short edit sequences by depth, including edits that undo a
    # preceding change. The shared-only case has only two writable controls.
    work = [((), start)]
    for _ in range(3 if mode == "personal_A_only" else 2):
        work = [
            (prefix + (edit,), updated)
            for prefix, settings in work
            for edit, updated in neighbors(settings, mode)
        ]
        matches = {
            path
            for path, settings in work
            if read(settings, "A") == duty[0]
            and (mode.startswith("single_target") or read(settings, "B") == duty[1])
        }
        if matches:
            return matches
    return set()


def audit():
    start = dict(change.split("=") for change in DATA["start"]["controls"])
    before = inspect(start, DATA["start"]["profiles"])
    duty = [rights(["north", "east"], SIX), rights(["south"], SIX)]
    assert duty == list(map(set, DATA["required"]))
    assert [w - v for w, v in zip(duty, before)] == list(map(set, DATA["start"]["prior_gaps"]))
    assert [v - w for w, v in zip(duty, before)] == list(map(set, DATA["start"]["prior_extra"]))

    # One region in a union may come from either role or both. Independently,
    # at least one of the two profiles must supply all required columns.
    a_in, b_in = 3**2 * 3, 3**1 * 3
    local = 32 + a_in
    joint = 32 + a_in + b_in + (2**2 + 1)
    control = {
        # states, exact, min edits, nearest, orders, safe, with loss, with expansion
        "single_target": (32**2 * 2, local, 1, 2, 2, 0, 0, 2),
        "joint": (32**3 * 4, joint, 2, 3, 6, 4, 0, 2),
        "shared_only": (32, 0, None, 0, 0, 0, 0, 0),
        "personal_A_only": (32 * 2, 1, 3, 1, 6, 3, 3, 0),
        "single_target_row_bits": (32**2 * 2, local, 2, 2, 4, 2, 0, 2),
    }
    names = (
        "states",
        "exact_states",
        "min_edits",
        "nearest_states",
        "shortest_orders",
        "safe_orders",
        "orders_with_loss",
        "orders_with_expansion",
    )
    assert DATA["comparisons"].keys() == control.keys()
    for mode, expected in control.items():
        result = DATA["comparisons"][mode]
        assert tuple(result[k] for k in names) == expected
        endings, orders = set(), set()
        counts = [0, 0, 0]
        for route in result["routes"]:
            current, old = start.copy(), before
            lost = expanded = False
            actions = tuple(step["edit"] for step in route["steps"])
            assert len(actions) == result["min_edits"] and actions not in orders
            orders.add(actions)
            for step in route["steps"]:
                control_name, value = step["edit"].split("=")
                current[control_name] = value
                new = inspect(current, step["profiles"])
                missing = [w - v for w, v in zip(duty, new)]
                outside = [v - w for w, v in zip(duty, new)]
                loss = [len(v & gap) for v, gap in zip(old, missing)]
                gains = [len(extra - v) for v, extra in zip(old, outside)]
                assert loss == step["required_lost"] and gains == step["extra_gained"]
                assert sum(map(len, missing)) == step["missing"]
                assert sum(map(len, outside)) == step["outside"]
                lost |= any(loss)
                expanded |= any(gains)
                old = new
            assert old[0] == duty[0] and (mode.startswith("single_target") or old[1] == duty[1])
            assert route["safe"] == (not lost and not expanded)
            counts = [x + y for x, y in zip(counts, (route["safe"], lost, expanded))]
            endings.add(tuple(sorted(current.items())))
        assert (len(endings), len(orders), *counts) == expected[3:]
        assert orders == shortest_orders(start, mode, duty)
    print("Independent set checks passed for every recorded step and all five comparisons")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Use Python without -O to run these checks")
    audit()
