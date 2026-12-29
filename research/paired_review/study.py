"""Join the separate calibrations and re-evaluate the recorded checkpoints."""

import json
from pathlib import Path

from accessrisk.cross_review import CATALOG, build_model, conflicts, ordered, review, sources
from research.odoo_sales.audit import EVIDENCE, require, sweep

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / "fixture.json"
RESULTS = HERE / "results.json"
WEB = HERE.parents[1] / "web/pair-evidence.js"


def load(path):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate JSON key")
        return obj

    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=unique)


def expected(mask):
    return [
        key
        for flag, key in [(5, "A.view"), (4, "A.edit"), (26, "B.view"), (8, "B.edit")]
        if mask & flag
    ]


def model_for(grants):
    edges = load(EVIDENCE)["transitions"]
    require(all(set(e) == {"before", "after"} for e in edges), "Unexpected transition keys")
    sweep(edges)
    orders = {
        tuple(p["state"]): set(p["read"]) for edge in edges for p in (edge["before"], edge["after"])
    }
    require(
        grants == [{"sources": sources(i), "rights": expected(i)} for i in range(32)],
        "Grafana calibration mismatch",
    )
    return build_model(orders, {i: set(r["rights"]) for i, r in enumerate(grants)})


def plan(manifest, calibration):
    rows = review(manifest, model_for(calibration))
    return {
        "as_of": manifest["as_of"],
        "catalog": CATALOG,
        "cases": rows,
        "stats": {"odoo_states": 18, "grafana_states": 32, "checked": 0, "elapsed_ms": 0},
    }


def checkpoints(data):
    for row in data["cases"]:
        if row["before"]:
            for i, p in enumerate([row["before"], *row["steps"]]):
                yield row, i, p


def web(data):
    return "window.PAIR_AUDIT = " + json.dumps(data, ensure_ascii=False, indent=2) + ";\n"


def baseline(case):
    # Move the Odoo change before both Grafana changes, same endpoints as E02.
    start = case["before"]["state"]
    steps = [p["state"] for p in case["steps"]]
    require(
        case["id"] == "E02"
        and [p["system"] for p in case["steps"]] == ["Grafana", "Grafana", "Odoo"],
        "Precondition drift",
    )
    return [start, *[[*steps[-1][:3], s[-1]] for s in [start, *steps[:2]]]]


def verify_run(record):
    import math

    from research.paired_review.grafana import VERSION

    require(record["source"] == dict(load(EVIDENCE)["source"], grafana=VERSION), "Release mismatch")
    data = plan(load(FIXTURE), record["calibration"])
    model = model_for(record["calibration"])
    stats = data["stats"]

    def duration(value, *, zero=False):
        require(
            type(value) in (int, float)
            and math.isfinite(value)
            and (value >= 0 if zero else value > 0),
            "Invalid duration",
        )

    timing = record.get("timings", {})
    count = sum(1 for _ in checkpoints(data)) + len(baseline(data["cases"][1]))
    for key, n in [("search", count), ("read", 6 * count)]:
        require(type(timing.get(key)) is int and timing[key] == n, "Wrong ERP read count")
    require(
        type(timing.get("grafana_calls")) is int and timing["grafana_calls"] >= count,
        "Missing HTTP call count",
    )
    for key in (
        "erp_seed",
        "postgres",
        "install",
        "grafana_start",
        "grafana_seed",
        "calibration",
        "planning",
        "total",
    ):
        duration(timing.get(key + "_ms"))

    def identifiers(sample):
        require(
            type(sample["step"]) is int
            and isinstance(sample["state"], list)
            and len(sample["state"]) == 4
            and type(sample["state"][3]) is int,
            "Malformed state",
        )

    def check(row, i, state, actual):
        identifiers(actual)
        rights = ordered(model[tuple(state)])
        require(
            (actual["case"], actual["step"], actual["state"]) == (row["id"], i, state),
            "Wrong checkpoint",
        )
        require([row["erp"], row["board"]] == actual["accounts"], "Wrong subject")
        require(
            actual["status"] == ("model_denied" if state[:2] == ["none", "none"] else "ok"),
            "ERP status",
        )
        require(actual["sources"] == sources(state[-1]), "Unexpected grant")
        require(
            actual["list"]
            == actual["read"]
            == [k for k in rights if k.endswith((".self", ".pool", ".peer"))],
            "Quote mismatch",
        )
        require(
            actual["boards"] == [k for k in rights if k.endswith((".view", ".edit"))],
            "Board mismatch",
        )
        duration(actual.get("ms"))
        duration(actual.get("apply_ms"), zero=True)

    for (row, i, p), actual in zip(checkpoints(data), record["observed"], strict=True):
        check(row, i, p["state"], actual)
        p["verified"] = True
        stats["checked"] += 1
        stats["elapsed_ms"] += actual["ms"]
    stats["elapsed_ms"] = round(stats["elapsed_ms"], 2)
    changes = [(r, i, p) for r, i, p in checkpoints(data) if p.get("system") == "Grafana"]
    for (r, i, p), sample in zip(changes, record["immediate_search"], strict=True):
        identifiers(sample)
        require(
            (sample["case"], sample["step"], sample["state"]) == (r["id"], i, p["state"]),
            "Wrong sample",
        )
        require(
            set(sample["get"]) == {"A", "B"}
            and all(type(s) is int and s in (200, 403, 404) for s in sample["get"].values()),
            "Bad sample",
        )
        require(
            sample["listed"] == sorted(set(sample["listed"]) & {"A.view", "B.view"}),
            "Unknown listing",
        )
        p["immediate"] = {k: sample[k] for k in ("listed", "get")}
    case = data["cases"][1]
    for i, (state, actual) in enumerate(zip(baseline(case), record["erp_first"], strict=True)):
        check(case, i, state, actual)

    case["comparison"] = {
        "conflict_steps": sum(
            bool(conflicts(set(p["read"] + p["boards"]))) for p in record["erp_first"][1:]
        ),
        "total_steps": len(record["erp_first"]) - 1,
    }
    return data
