"""Compare independently observed sources and field outcomes to a dated proposal."""

from __future__ import annotations

from accessrisk.transfer_catalog import code
from research.transition_review.office import as_csv, day, require, table

COLUMNS = "review_id subject on kind source role scope via action field region result"
MAX_ROWS = 16384


def targets(bundle, subject, when):
    offset = (day(when) - day(bundle["as_of"])).days
    result = next((row for row in bundle["cases"] if row["subject"] == subject), None)
    require(result and result["status"] == "optimal", "No proposal for subject")
    require(0 <= offset < result["request"]["horizon"], "Date outside reviewed window")
    period = next(i for i, p in enumerate(result["periods"]) if p["start"] <= offset < p["end"])
    step = result["methods"]["plan"]["periods"][period]
    selected = set(step["selected"])
    visible = {tuple(result["atoms"][i]) for i in step["effective"]}
    catalog = bundle["catalog"]
    require(
        all(item["complete"] for item in catalog["actions"].values()),
        "Full readback requires a complete action catalog",
    )
    domains = sum(len(a["fields"]) for a in catalog["actions"].values()) * len(catalog["regions"])
    require(
        1 + domains + len(result["request"]["sources"]) <= MAX_ROWS, "Readback domain too large"
    )
    expected = {("inventory", "", "", "", "", "", "", ""): "complete"}
    for route in result["request"]["sources"]:
        key = ("source", route["id"], route["role"], route["scope"], route["via"], "", "", "")
        expected[key] = "present" if route["id"] in selected else "absent"
    for action, record in sorted(catalog["actions"].items()):
        for col in sorted(record["fields"]):
            for region in sorted(catalog["regions"]):
                key = ("cell", "", "", "", "", action, col, region)
                expected[key] = "visible" if key[-3:] in visible else "denied"
    require(
        all(("cell", "", "", "", "", *atom) in expected for atom in visible),
        "Proposed access outside catalog",
    )
    return expected


def blank(bundle, subject, when):
    expected = targets(bundle, subject, when)
    return as_csv(COLUMNS, ([bundle["review_id"], subject, when, *key, ""] for key in expected))


def reconcile(bundle, subject, when, observations):
    expected = targets(bundle, subject, when)
    observed = {}
    supported = {
        "source": {"present", "absent"},
        "inventory": {"complete", "unexpected"},
        "cell": {"visible", "denied", "empty", "wrong_mask", "wrong_scope"},
    }
    for record in table(observations, COLUMNS, MAX_ROWS + 64, max_bytes=8 * 1024 * 1024):
        require(
            (record["review_id"], record["subject"], record["on"])
            == (bundle["review_id"], subject, when),
            "Stale or unrelated evidence",
        )
        identity = tuple(record[key] for key in COLUMNS.split()[3:-1])
        kind = record["kind"]
        unexpected_source = (
            kind == "source"
            and record["result"] == "present"
            and all(code(record[k]) for k in ("source", "role", "scope"))
            and record["via"] in {"direct", "group"}
            and not any(identity[5:])
        )
        require(identity in expected or unexpected_source, "Unexpected evidence key")
        require(identity not in observed, "Duplicate evidence key")
        require(record["result"] in supported[kind] | {"unknown", ""}, "Invalid outcome")
        observed[identity] = record["result"]
    gaps = []
    drift = []
    counts = {"cell": 0, "source": 0, "inventory": 0}
    for key in sorted(expected.keys() | observed.keys()):
        outcome = observed.get(key, "") or "unknown"
        goal = expected.get(key, "absent")
        if outcome == goal:
            counts[key[0]] += 1
            continue
        detail = {"target": [v for v in key if v], "goal": goal, "observed": outcome}
        if outcome in {"empty", "unknown"}:
            gaps.append(detail)
        else:
            drift.append(detail)
    return {
        "schema": "staff-readback/1",
        "review_id": bundle["review_id"],
        "subject": subject,
        "on": when,
        "verdict": "drift" if drift else "incomplete" if gaps else "matched",
        "matched": counts,
        "drift_count": len(drift),
        "unresolved_count": len(gaps),
        "drift": drift,
        "unresolved": gaps,
    }
