"""Check the complete row identities before computing classes or preparing a viewer.

No Odoo import. In particular this verifier does not share the collector's labeling,
membership change sequence, ACL constants, record mapping or reader.
"""

from pathlib import Path

from accessrisk.cross_review import ordered
from accessrisk.role_split import BOTH, MEMBERSHIPS, NARROW, SALES, differences, propose
from accessrisk.term_intake import strict_json
from accessrisk.term_review import check, keys, sequence
from research.term_review.observations import PAIR, ROSTER, model

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "research/role_split"
OBSERVED = HERE / "observed.json"
WEB = ROOT / "web/split-data.js"
STAFF = ("T12", "T13", "T14")
TRIAL = {
    "base": SALES,
    "bulk": NARROW,
    "restored": SALES,
    "add": BOTH,
    "finish_add": NARROW,
    "reset": SALES,
    "drop": (),
    "finish_drop": NARROW,
    "reset_again": SALES,
    "rolled_back": SALES,
    "replace": NARROW,
}
PATHS = {
    "bulk": ["base", "bulk", "restored"],
    "add": ["restored", "add", "finish_add"],
    "drop": ["reset", "drop", "finish_drop"],
    "replace": ["reset_again", "replace"],
    "rollback": ["reset_again", "rolled_back"],
}
# Conformance target for the single measured version, independently of labels in observations.
ROWS = {"T12": 1, "T13": 7, "T14": 13}
POOL = {2, 8, 14}
RULES = {
    "T12": (["W121"], ["A.self"], ["A.self"]),
    "T13": (["W131"], ["A.self", "A.pool"], ["A.self", "A.pool"]),
    "T14": (["W141", "W142"], ["A.self"], ["A.self", "A.pool"]),
}


def roster():
    full = strict_json(ROSTER)
    return {**full, "people": [p for p in full["people"] if p["id"] in STAFF]}


def check_inventory(rows):
    expected = [
        (region, owner) for person in STAFF for region in "AB" for owner in (person, "pool", "peer")
    ]
    for n, (item, pair) in enumerate(zip(sequence(rows, 18, 18), expected, strict=True), 1):
        keys(item, "row company owner")
        check(
            type(item["row"]) is int
            and item["row"] == n
            and (item["company"], item["owner"]) == pair,
            "Inventory changed",
        )


def check_sample(item, stage, actor):
    keys(item, "id groups search_status search_ids read_ids search read operations")
    check(item["id"] == actor, "Mismatched account")
    roles = TRIAL[stage] if actor == "T12" or stage == "bulk" else SALES
    check(item["groups"] == list(roles), "Wrong sales group")
    permitted = {ROWS[actor]} if roles else set()
    if "sales" in roles:
        permitted |= POOL
    for field in ("search_ids", "read_ids"):
        ids = sequence(item[field], 18, 0)
        check(
            all(type(n) is int for n in ids) and ids == sorted(permitted),
            "Unexpected row identity, duplicate or incomplete result",
        )
    check(item["search_status"] == ("ok" if roles else "model_denied"), "Unexpected search outcome")
    classes = {"A.self"} if permitted else set()
    if POOL <= permitted:
        classes.add("A.pool")
    check(item["search"] == item["read"] == ordered(classes), "Class differs from row evidence")
    operations = ["read", "write", "create"] if "sales" in roles else (["read"] if roles else [])
    check(item["operations"] == operations, "Unexpected model-level access")
    return roles, frozenset(item["read"])


def verify(data):
    keys(data, "schema source inventory states")
    check(data["schema"] == "accessrisk.sales-split.v1", "Unexpected evidence type")
    calibration = strict_json(PAIR)["source"]
    check(
        data["source"] == {k: v for k, v in calibration.items() if k != "grafana"},
        "Uncalibrated Odoo or PostgreSQL build",
    )
    check_inventory(data["inventory"])
    observed = {}
    catalog = {}
    for block, name in zip(sequence(data["states"], len(TRIAL), len(TRIAL)), TRIAL, strict=True):
        keys(block, "stage people")
        check(name == block["stage"], "Missing or reordered sales transition")
        samples = sequence(block["people"], 3, 3)
        for item, actor in zip(samples, STAFF, strict=True):
            groups, rights = check_sample(item, name, actor)
            check(catalog.setdefault(groups, rights) == rights, "Inconsistent result for a role")
        observed[name] = samples
    check(catalog.keys() == set(MEMBERSHIPS), "Missing sales control")
    return observed, catalog


def study(data):
    states, catalog = verify(data)
    request = propose(roster(), strict_json(HERE / "panel.json"), model(), catalog)
    check(request["status"] == "review", "No in-scope proposal")
    people = []
    for p in request["people"]:
        check(
            (sorted(p["tickets"]), p["required"], p["allowed"]) == RULES[p["id"]],
            "Business reference drift",
        )
        people.append(
            {k: p[k] for k in ("id", "department", "job", "erp", "required", "allowed", "tickets")}
        )
    stages = {}
    for name, entries in states.items():
        stages[name] = []
        for person, entry, base in zip(request["people"], entries, states["base"], strict=True):
            fields = (
                "id",
                "groups",
                "search_status",
                "search",
                "read",
                "operations",
                "search_ids",
                "read_ids",
            )
            stages[name].append(
                {
                    **{k: entry[k] for k in fields},
                    **differences(person, entry, base),
                }
            )
    for proposal, sample in zip(request["proposals"], states["replace"], strict=True):
        check(
            (sample["id"], sample["groups"]) == (proposal["id"], proposal["to"]),
            "Proposed roles do not match the observed replacement",
        )
    return {
        "schema": "accessrisk.split.v1",
        "day": request["as_of"],
        "people": people,
        "inventory": data["inventory"],
        "stages": stages,
        "paths": PATHS,
    }, request
