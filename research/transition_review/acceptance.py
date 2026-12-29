"""Replay independent synthetic readbacks for every planned person-day.

Only the review ID is taken from the report to bind the observations. The
calendar, grant inventory, field matrix and expected outcomes below are a
separate transcription of the retail exercise. The simulated rows exercise
the offline comparator. No live directory or database is measured.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from research.transition_review.office import review, sample
from research.transition_review.receipt import reconcile

ORIGIN = date(2026, 12, 13)
HEADER = [
    "review_id",
    "subject",
    "on",
    "kind",
    "source",
    "role",
    "scope",
    "via",
    "action",
    "field",
    "region",
    "result",
]
INVENTORY = ("inventory", "", "", "", "", "", "", "")
REGIONS = ("east", "south", "west", "north")

# Every offered or existing route is included. Empty windows mean always absent.
# Each row records source, role, region, route type and expected [start, end) runs.
CALENDAR = {
    "P101": (
        14,
        [
            ("G1", "order_admin", "east", "group", ()),
            ("G2", "orders", "east", "direct", ((0, 4),)),
            ("G3", "orders", "east", "group", ((0, 2),)),
            ("G4", "service", "south", "group", ()),
            ("G5", "orders", "south", "direct", ((0, 14),)),
            ("G6", "contacts", "south", "direct", ((0, 14),)),
        ],
    ),
    "P102": (
        10,
        [
            ("G1", "orders", "west", "group", ((0, 10),)),
            ("G2", "callback", "west", "direct", ((2, 3),)),
        ],
    ),
    "P201": (
        10,
        [
            ("G1", "maker", "east", "group", ((0, 3),)),
            ("G2", "checker", "east", "direct", ((3, 10),)),
        ],
    ),
    "P203": (
        10,
        [
            ("G1", "settle", "north", "group", ((0, 10),)),
            ("G2", "checker", "north", "direct", ((0, 2),)),
            ("G3", "checker", "north", "direct", ((2, 3), (7, 10))),
        ],
    ),
    "P301": (
        7,
        [
            ("G1", "audit", "all", "group", ()),
            ("G2", "audit", "east", "direct", ((0, 7),)),
            ("G3", "audit", "south", "direct", ((0, 7),)),
            ("G4", "audit", "west", "direct", ((0, 7),)),
            ("G5", "audit", "north", "direct", ((0, 7),)),
        ],
    ),
}

ACTIONS = {
    "orders": "order_lookup",
    "order_admin": "order_lookup phone_plain order_export order_summary",
    "contacts": "contact_masked",
    "service": "order_lookup contact_masked order_summary",
    "callback": "contact_masked phone_plain",
    "settle": "cash_reconcile",
    "maker": "cash_reconcile pay_submit",
    "checker": "cash_reconcile pay_approve",
    "audit": "audit_view",
}

# The observation domain also covers fields that should never be visible.
COLUMNS = {
    "order_lookup": "order_masked order_id region phone state case_status service",
    "phone_plain": "customer customer_id phone",
    "order_export": "order_export_file order_id region phone amount_minor",
    "order_summary": "order_summary_board region order_count gross_minor",
    "cash_reconcile": "reconciliation order_id region due_minor paid_minor delta_minor account_tail",
    "pay_submit": "payment order_id bank_account paid_minor",
    "pay_approve": "payment payment_id bank_account paid_minor stage",
    "contact_masked": "customer_masked customer_id region phone tier",
    "contact_export": "customer_export_file customer_id region phone email",
    "audit_view": "audit_event actor_key action_code time_bucket outcome",
}


def _check(ok, reason):
    if not ok:
        raise ValueError("Readback acceptance failed for " + reason)


def _cell(action, field, region):
    return ("cell", "", "", "", "", action, field, region)


def _projection(action, region):
    table, *fields = COLUMNS[action].split()
    return {_cell(action, table + "." + field, region) for field in fields}


def _visible(routes):
    cells = set()
    for _, _, role, scope, *_ in routes:
        for action in ACTIONS[role].split():
            for region in REGIONS if scope == "all" else (scope,):
                cells.update(_projection(action, region))
    return cells


def _days():
    domain = set().union(*(_projection(a, r) for a in COLUMNS for r in REGIONS))
    _check(len(domain) == 160, "observation domain")
    for subject, (duration, sources) in CALENDAR.items():
        for offset in range(duration):
            baseline = {INVENTORY: "complete"}
            active = set()
            for key, role, scope, via, windows in sources:
                route = ("source", key, role, scope, via, "", "", "")
                if any(start <= offset < end for start, end in windows):
                    active.add(route)
                baseline[route] = "present" if route in active else "absent"
            visible = _visible(active)
            baseline.update({k: "visible" if k in visible else "denied" for k in sorted(domain)})
            yield subject, (ORIGIN + timedelta(days=offset)).isoformat(), baseline, active, visible


def _trials(active, visible):
    """Yield an experiment name, known differences and unresolved observations."""
    first = min(active)
    lost = visible - _visible(active - {first})
    old = ("source", "G99", "order_admin", "east", "group", "", "", "")
    excess = _visible({old}) - visible
    allowed = min(visible)
    hidden = _cell("phone_plain", "customer.phone", "east")
    _check(hidden not in visible, "unexpected baseline phone visibility")
    yield "aligned", {}, {}
    yield "source_failed", {first: "absent"} | dict.fromkeys(lost, "denied"), {}
    yield (
        "unexpected_group",
        {old: "present", INVENTORY: "unexpected"} | dict.fromkeys(excess, "visible"),
        {},
    )
    yield "one_field_denied", {allowed: "denied"}, {}
    yield "one_field_extra", {hidden: "visible"}, {}
    yield "empty_result", {}, {allowed: "empty"}
    yield "unknown_denial", {}, {hidden: "unknown"}
    yield "blank_source", {}, {first: ""}
    yield "missing_rows", {}, {INVENTORY: None, hidden: None}
    yield "mixed", {allowed: "denied", hidden: "visible"}, {first: "unknown", INVENTORY: None}


def _write(path, binding, values, *, duplicate=False):
    with path.open("w", encoding="utf-8", newline="") as stream:
        out = csv.writer(stream)
        out.writerow(HEADER)
        for key, observation in values.items():
            if observation is not None:
                out.writerow([*binding, *key, observation])
        if duplicate:
            out.writerow([*binding, *INVENTORY, "complete"])


def _verify(result, binding, baseline, changes, gaps, name):
    def details(edits):
        return [
            {
                "target": [value for value in key if value],
                "goal": baseline.get(key, "absent"),
                "observed": value or "unknown",
            }
            for key, value in sorted(edits.items())
        ]

    remaining = Counter(key[0] for key in baseline if key not in changes and key not in gaps)
    expected = {
        "schema": "staff-readback/1",
        "review_id": binding[0],
        "subject": binding[1],
        "on": binding[2],
        "verdict": "drift" if changes else "incomplete" if gaps else "matched",
        "matched": {kind: remaining[kind] for kind in ("inventory", "source", "cell")},
        "drift_count": len(changes),
        "unresolved_count": len(gaps),
        "drift": details(changes),
        "unresolved": details(gaps),
    }
    _check(result == expected, f"{name} {binding[1]} {binding[2]}")


def _rejected(bundle, path):
    """Check invalid evidence separately from a well-formed negative observation."""
    review_id, uid, stamp = bundle["review_id"], "P101", ORIGIN.isoformat()
    binding = (review_id, uid, stamp)
    row = {INVENTORY: "complete"}
    checks = {
        "wrong_review": (("stale", uid, stamp), row),
        "wrong_employee": ((review_id, "P102", stamp), row),
        "wrong_date": ((review_id, uid, "2026-12-14"), row),
        "duplicate": (binding, row),
        "unknown_field": (binding, {_cell("order_lookup", "unlisted.field", "east"): "denied"}),
        "bad_outcome": (binding, {INVENTORY: "visible"}),
        "blocked": ((review_id, "P202", stamp), row),
        "unknown": ((review_id, "P401", stamp), row),
        "past_horizon": ((review_id, uid, "2026-12-27"), row),
    }
    for name, (observed, values) in checks.items():
        _write(path, observed, values, duplicate=name == "duplicate")
        _, subject, when = observed if name in ("blocked", "unknown", "past_horizon") else binding
        try:
            reconcile(bundle, subject, when, path)
        except ValueError:
            continue
        raise ValueError("Accepted invalid readback for " + name)
    return sorted(checks)


def acceptance():
    totals = defaultdict(Counter)
    known = Counter()
    unchanged = 0
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        for filename, contents in sample().items():
            (folder / filename).write_text(contents, encoding="utf-8")
        bundle = review(folder)
        _check(bundle["as_of"] == ORIGIN.isoformat(), "anchor")
        path = folder / "observations.csv"
        for uid, stamp, baseline, active, visible in _days():
            binding = (bundle["review_id"], uid, stamp)
            known.update(baseline.values())
            for name, changes, gaps in _trials(active, visible):
                _write(path, binding, baseline | changes | gaps)
                result = reconcile(bundle, uid, stamp, path)
                _verify(result, binding, baseline, changes, gaps, name)
                stats = totals[name]
                stats[result["verdict"] + "_days"] += 1
                stats["matched_rows"] += sum(result["matched"].values())
                stats["drift_rows"] += result["drift_count"]
                stats["unresolved_rows"] += result["unresolved_count"]
                if name == "source_failed" and result["drift_count"] == 1:
                    unchanged += 1
        rejected = _rejected(bundle, path)
    _check(
        known == {"complete": 51, "present": 99, "absent": 90, "visible": 523, "denied": 7637},
        "independent totals",
    )
    _check(unchanged == 8, "surviving duplicate routes")
    return {
        "schema": "staff-acceptance/1",
        "synthetic": True,
        "subjects": len(CALENDAR),
        "person_days": known["complete"],
        "baseline_rows": known,
        "trials": totals,
        "source_failures_without_cell_loss": unchanged,
        "rejected": rejected,
    }


if __name__ == "__main__":
    print(json.dumps(acceptance(), sort_keys=True, indent=2))
