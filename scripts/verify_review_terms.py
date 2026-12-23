"""Recount synthetic review evidence with day-by-day sets, including post-task dates."""

import argparse
import csv
import json
from collections import Counter
from itertools import product
from pathlib import Path

from accessrisk.enterprise_catalog import build_catalog
from accessrisk.enterprise_fixture import DUTIES, PEOPLE, PERMITTED_FIELDS, REGIONS, defaults, grant
from accessrisk.enterprise_iam import directory
from accessrisk.governance import review
from accessrisk.review_intake import build_report

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "examples/access-review"
# A separate reading of the fixed catalog, including inherited operations.
OPERATIONS = {
    "orders": "order_lookup",
    "contacts": "contact_masked",
    "board": "order_summary",
    "service": "order_lookup contact_masked order_summary",
    "order_admin": "order_lookup order_summary order_export phone_plain",
    "callback": "contact_masked phone_plain",
    "customer_ops": "contact_masked contact_export",
    "settle": "cash_reconcile",
    "maker": "cash_reconcile pay_submit",
    "checker": "cash_reconcile pay_approve",
    "audit": "audit_view",
    "legacy": "legacy_export",
}
PROJECTIONS = json.loads((ROOT / "src/accessrisk/operation_projections_v1.json").read_bytes())
BOUNDARY = {
    "R001": "substitute",
    "R002": "sod",
    "R003": "sensitive",
    "R004": "mixed_gap",
    "R005": "check_term",
    "R006": "redundant",
    "R007": "check_term",
    "R008": "excess",
}


def _equal(label, actual, expected):
    # JSON equality also distinguishes boolean values from integer counts.
    if json.dumps(actual, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError(f"{label} expected {expected!r}, got {actual!r}")


def _rights(home, roles, scope):
    areas = REGIONS if scope == "all" else [home if scope == "home" else scope]
    return {
        (op, field, region)
        for role in roles
        for op in OPERATIONS[role].split()
        for field in PROJECTIONS[op]["fields"]
        for region in areas
    }


def _task(home, duty):
    required = set()
    for op in duty["needs"]:
        asset, columns = PERMITTED_FIELDS[op].split(":")
        for region in REGIONS if duty["nationwide"] else [home]:
            required.update((op, f"{asset}.{col}", region) for col in columns.split())
    return required


def _after_task(days, selected, removed):
    seen, paths = set(), {}
    item_days = extra_days = 0
    for day in days:
        today = set()
        for source, cells in day.items():
            if source in removed or not (covered := selected & cells):
                continue
            today.update(covered)
            if source not in paths:
                paths[source] = {"grant": source, "items": len(covered), "extra_days": 0}
            paths[source]["extra_days"] += 1
        seen.update(today)
        extra_days += bool(today)
        item_days += len(today)
    return {
        "items": len(seen),
        "item_days": item_days,
        "extra_days": extra_days,
        "paths": [paths[k] for k in sorted(paths)],
    }


def _fill_conflict(held, offered, need):
    def payment_ops(cells, area):
        return {op for op, _, r in cells if r == area} & {"pay_submit", "pay_approve"}

    result = []
    for area in sorted(REGIONS):
        # A new conflict requires one endpoint from the offer and the other from the
        # duty. If either endpoint is already held, one of the earlier checks owns it.
        wanted, given = payment_ops(need, area), payment_ops(offered, area)
        if not payment_ops(held, area) and len(wanted) == len(given) == 1 and wanted != given:
            result.append(["pay_submit", "pay_approve", area])
    return result


def check(label, person, params, report, decision=None):
    """Read only raw grants and the selection when constructing expected facts."""
    home = person["region"]
    duty = DUTIES[person["duty"]]
    horizon = duty["days"]
    required = _task(home, duty)
    removed = set(params["remove"])
    offered = _rights(home, params["roles"], params["scope"])
    last = max([horizon, *(int(g["end"]) for g in person["grants"])])
    calendar = [{} for _ in range(max(last, 1))]
    for i, g in enumerate(person["grants"], 1):
        key = g.get("grant", f"{params['subject']}-G{i}")
        rights = _rights(home, [g["role"]], g["scope"])
        for day in range(max(0, int(g["start"])), int(g["end"])):
            calendar[day][key] = rights
    today = calendar[0]
    selected = set().union(*(today[key] for key in removed)) if removed else offered
    tail = calendar[horizon:]
    expected = {
        "before": _after_task(tail, selected, set()),
        "retained": _after_task(tail, selected, removed),
    }
    facts = report["facts"]
    _equal(f"{label}.term", facts["term"], expected)
    _equal(f"{label}.too_long", facts["too_long"], int(params["days"]) > horizon)
    held = set().union(*today.values())
    fill = _fill_conflict(held, offered, required) if not removed else []
    _equal(f"{label}.fill_conflict", facts["fill_conflict"], fill)

    prior, shortened, missing = set(), set(), set()
    for offset, day in enumerate(calendar[:horizon]):
        before = set().union(*day.values())
        after = set().union(*(cells for key, cells in day.items() if key not in removed))
        prior.update(required - before)
        shortened.update((required & before) - after)
        if offset < int(params["days"]):
            after.update(offered)
        missing.update(required - after)
    if removed:
        removal = facts["removal"]
        _equal(f"{label}.prior_missing", removal["prior_missing"], len(prior))
        _equal(f"{label}.shortened", removal["shortened"], len(shortened))
    _equal(f"{label}.missing", report["counts"]["missing"], len(missing))
    if decision:
        _equal(f"{label}.decision", report["decision"]["code"], decision)


def _sample(folder, published):
    def rows(table):
        with (SAMPLES / folder / f"{table}.csv").open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.DictReader(stream))

    people = {r["subject"]: {**r, "grants": []} for r in rows("people")}
    for row in rows("grants"):
        people[row["subject"]]["grants"].append(row)
    sample = build_report(SAMPLES / folder)
    _equal(folder, sample["schema"], "access-review/4")
    if sample != json.loads((SAMPLES / published).read_bytes()):
        raise ValueError(f"{folder} report differs from its published copy")
    tickets = {r["case"]: r for r in rows("requests")}
    _equal(f"{folder}.cases", [c["id"] for c in sample["cases"]], sorted(tickets))
    if folder == "boundary":
        _equal(folder, sorted(tickets), sorted(BOUNDARY))
    for case in sample["cases"]:
        key = case["id"]
        raw = tickets[key]
        params = {**raw, **{k: raw[k].split("|") if raw[k] else [] for k in ("roles", "remove")}}
        code = BOUNDARY[key] if folder == "boundary" else None
        check(f"{folder}.{key}", people[raw["subject"]], params, case, code)
    return len(tickets)


def _crossings(catalog):
    # One inherited role and two narrower sources can cover the same field on the
    # same day. Vary each expiry independently on both sides of the 30-day deadline.
    for ends in product((29, 30, 31, 45), repeat=3):
        person = PEOPLE["E102"] | {
            "grants": [
                grant("service", scope="all", end=ends[0]),
                grant("orders", scope="home", end=ends[1]),
                grant("contacts", scope="west", end=ends[2]),
                grant("orders", scope="west", end=35),
                grant("service", scope="home", end=0),
            ]
        }
        company = directory(catalog, roster={"P001": person})
        # Every version has pre-existing rights outside the employee's home area.
        # The two partial removals leave at least one western path in place.
        for roles, scope, remove, code in (
            (["orders", "contacts"], "home", [], "existing"),
            (["service"], "all", [], "existing"),
            ([], "home", [1], "partial"),
            ([], "home", [2, 3], "partial"),
            ([], "home", [1, 2, 3, 4], "replace"),
        ):
            params = {
                "subject": "P001",
                "mode": "inventory" if remove else "request",
                "days": 0 if remove else 30,
                "roles": roles,
                "scope": scope,
                "remove": [f"P001-G{i}" for i in remove],
            }
            check(f"{ends} {params}", person, params, review(company, params), code)
            yield params["mode"]


def _payment_pairs(catalog):
    total = 0
    for home, region in product(REGIONS, repeat=2):
        person = PEOPLE["E201"] | {"grants": [], "region": home, "uses": ()}
        company = directory(catalog, roster={"P001": person})
        params = {
            "subject": "P001",
            "mode": "request",
            "roles": ["maker"],
            "scope": region,
            "days": 7,
            "remove": [],
        }
        code = "substitute" if home == region else "realign"
        check(f"{home}/{region}", person, params, review(company, params), code)
        total += 1
    return total


def verify():
    samples = {
        folder: _sample(folder, published)
        for folder, published in (
            ("csv", "report.json"),
            ("handover", "handover.json"),
            ("boundary", "boundary.json"),
        )
    }
    catalog = build_catalog()
    company = directory(catalog)
    cases = defaults()
    expected = {"duplicate": "check_term", "overlap": "check_term", "shared": "no_fit"}
    for label, case in cases.items():
        params = case["input"]
        check(
            label, PEOPLE[params["subject"]], params, review(company, params), expected.get(label)
        )
    crossed = Counter(_crossings(catalog))
    return {
        "synthetic": True,
        "samples": samples,
        "defaults": len(cases),
        "crossings": dict(crossed),
        "payment_pairs": _payment_pairs(catalog),
        "mismatches": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print aggregate counts as JSON")
    args = parser.parse_args()
    try:
        summary = verify()
    except (KeyError, ValueError, TypeError, IndexError, OSError) as error:
        raise SystemExit(f"Review calendar check failed: {error}") from None
    if args.json:
        print(json.dumps(summary, sort_keys=True))
    else:
        print(
            "合成授权逐日核对 · 主目录 {defaults} 单，四表样本 {samples[csv]} + "
            "{samples[handover]} + {samples[boundary]} 单。\n"
            "另核对不同截止日和区域的申请 {crossings[request]} 单、"
            "试撤 {crossings[inventory]} 单，付款职责区域组合 {payment_pairs} 组。"
            "差异 {mismatches}。".format(**summary)
        )
