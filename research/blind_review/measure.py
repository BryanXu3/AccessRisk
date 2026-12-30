"""Reconstruct the expected checkpoint schedule and validate each account's readbacks."""

from itertools import chain

from accessrisk.term_review import check, keys
from research.blind_review.design import ARMS, DAY
from research.paired_review.study import RESULTS, load
from research.term_review.observations import duration, events, match


def schedule(cards, reverse):
    """Keep both workers even for identical routes and for a hold at the start."""
    rows = []
    for case in cards:
        for arm in ARMS:
            token = ("E" if arm == "export" else "R") + case["id"]
            rows.append(
                {
                    "id": token,
                    "erp": "U" + token,
                    "board": "D" + token,
                    "points": [
                        {"date": DAY, "before": case["before"], "steps": case[arm]["steps"]}
                    ],
                }
            )
    if reverse:
        rows.reverse()
    return {"cases": rows}


def verify(capture, cards):
    keys(capture, "schema source reverse timings observed")
    check(
        capture["schema"] == "accessrisk.shift-observations.v1"
        and type(capture["reverse"]) is bool,
        "Wrong capture schema or order",
    )
    check(capture["source"] == load(RESULTS)["source"], "Unexpected application version")
    expected = schedule(cards, capture["reverse"])
    points = list(chain.from_iterable(batch for _, batch in events(expected)))
    observations = capture["observed"]
    check(type(observations) is list and len(observations) == len(points), "Missing checkpoint")
    traces = {}
    for ((when, stage), user, _, now, prev), row in zip(points, observations, strict=True):
        keys(
            row,
            "case date step accounts state sources status list read dashboards apply_ms read_ms probe",
        )
        check(
            type(row["state"]) is list and len(row["state"]) == 4 and type(row["state"][3]) is int,
            "Malformed account state",
        )
        match(row, when, stage, user, now, prev)
        traces[user["id"], stage] = {
            k: row[k]
            for k in ("accounts", "state", "sources", "status", "list", "read", "dashboards")
        }
    check(len(traces) == len(points), "Duplicate checkpoint")
    for case in cards:
        pair = [traces[arm + case["id"], 0] for arm in ("E", "R")]
        check(
            pair[0]["accounts"] != pair[1]["accounts"]
            and all(
                pair[0][k] == pair[1][k]
                for k in ("state", "sources", "status", "read", "dashboards")
            ),
            "Starting effective scopes differ",
        )
    t = capture["timings"]
    keys(
        t,
        "board_setup_ms erp_seed_ms search read wait_ms postgres_ms install_ms grafana_setup_ms grafana_calls total_ms",
    )
    for k, v in t.items():
        if k.endswith("_ms"):
            duration(v, k == "wait_ms")
        else:
            check(type(v) is int and v > 0, "Non-integral call count")
    check(t["search"] == len(points) and t["read"] == 6 * len(points), "Read count mismatch")
    check(t["wait_ms"] < t["total_ms"] and t["install_ms"] < t["total_ms"], "Inconsistent timer")
    return traces


def paired(captures, cards):
    first, second = captures
    check(first["reverse"] is False and second["reverse"] is True, "Expected a reversed repeat")
    original = verify(first, cards)
    check(original == verify(second, cards), "A technical readback differs on repetition")
    return original
