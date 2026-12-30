"""Reconcile all source observations and count outcomes against sealed requirements."""

from collections import Counter, defaultdict
from itertools import chain, pairwise

from accessrisk.cross_review import conflicts, ordered
from accessrisk.quote_scope import BOARD, TIERS, coverage, fingerprint
from accessrisk.term_review import check, keys
from research.blind_review.design import load_design
from research.blind_review.panel import original
from research.paired_review.study import RESULTS, load
from research.quote_scope.design import ARMS, SCHEMA, identity, points, quotes, schedule
from research.term_review.observations import check_probe, duration, task
from research.term_review.settling import agrees

MODELS = ["sale.order", "sale.order.line"]


def readback(item, expected):
    for table in ("orders", "lines"):
        check(item[table] == {"list": expected, "read": expected}, "Unexpected quote or detail")


def controls(items):
    keys(
        items,
        "grid unmanaged_before unmanaged_after old add replaced late_sales late_denied duplicate original rolled_back",
    )
    grid = items["grid"]
    check(sorted(grid) == list(TIERS), "Missing calibration")
    for pair, entries in grid.items():
        keys(entries, "A B AB")
        for firms, entry in entries.items():
            keys(entry, "orders lines")
            readback(entry, ordered({k for k in coverage(pair, "AB") if k[0] in firms}))
    for name, pair in {
        "old": "20",
        "add": "20",
        "replaced": "10",
        "late_sales": "10",
        "duplicate": "00",
        "unmanaged_before": "33",
        "unmanaged_after": "33",
        "original": "20",
        "rolled_back": "20",
    }.items():
        keys(items[name], "orders lines")
        readback(items[name], ordered(coverage(pair, "AB")))
    check(items["late_denied"] == MODELS, "Reintroduced Sales role could mutate a record")


def labels():
    rows, _ = load_design()
    a, b = [{x["id"]: x for x in sheet} for sheet in original(rows)]
    for uid, x in a.items():
        y = b[uid]
        check(
            x["verdict"] == y["verdict"] and all(set(x[k]) == set(y[k]) for k in ("must", "may")),
            "Disputed case",
        )
    return a


def check_record(record, item):
    row, i, state, previous = item
    expected = identity(row, i, state)
    keys(
        record,
        "id arm erp board step system sales companies sources orders lines dashboards denied_updates probe",
    )
    check(
        type(record["step"]) is int and all(record[k] == v for k, v in expected.items()),
        "Unexpected account, order or commitment",
    )
    readback(record, quotes(state))
    check(
        record["dashboards"] == [k for k in state["rights"] if k in BOARD], "Unexpected dashboard"
    )
    check(
        record["denied_updates"] == (MODELS if state["sales"] in TIERS else []),
        "Missing update evidence",
    )
    probe = record["probe"]
    if probe is not None:
        keys(probe, "zone expected outcome samples")
    check_probe(probe, task(state, previous))


def analyze_path(row, steps, label):
    required, optional = set(label["must"]), set(label["may"])
    allowed = required | optional
    check(label["verdict"] == "assess" and not conflicts(required), "Not a reviewable case")
    plan = row["plan"]
    check(
        set(plan["required"]) == required and set(plan["allowed"]) == allowed,
        "Business reference differs",
    )
    states = [set(s["orders"]["read"]) | set(s["dashboards"]) for s in steps]
    before, last = states[0], states[-1]
    for a, b in pairwise(states):
        check((a & required) <= b, "Interrupted required action")
        check(b - allowed <= a - allowed, "Added excess access")
        check(set(conflicts(b)) <= set(conflicts(a)), "Introduced a duty conflict")
    if row["pending"]:
        check(len(states) == 1 and row["pending"] == ["company"], "Unexpected held state")
    else:
        target = required | (before & optional if row["arm"] == "keep" else set())
        check(last == target, "Profile did not reach the requested minimum")
    return {
        "resolved": int(required <= last <= allowed and not conflicts(last)),
        "held": int(bool(row["pending"])),
        "excess_before": len(before - allowed),
        "gap_before": len(required - before),
        "conflicts_before": len(conflicts(before)),
        "held_required": len(required & before),
        "held_optional": len(optional & before),
        "excess": len(last - allowed),
        "gap": len(required - last),
        "optional": len(last & optional),
        "conflicts": len(conflicts(last)),
        "interruptions": len((required & before) - set.intersection(*states)),
        "actions": len(steps) - 1,
        "erp_changes": sum(s["system"] == "Odoo" for s in steps),
        "board_changes": sum(s["system"] == "Grafana" for s in steps),
    }


def evaluate(data):
    keys(data, "schema reverse schedule_sha256 source controls observations timings")
    check(data["schema"] == SCHEMA and type(data["reverse"]) is bool, "Invalid capture")
    check(data["source"] == load(RESULTS)["source"], "Unexpected source build")
    rows = schedule(data["reverse"])
    check(data["schedule_sha256"] == fingerprint(rows), "Stale plans")
    controls(data["controls"])
    history = defaultdict(list)
    probes = []
    saves = 0
    events = data["observations"]
    for obs, point in zip(events, chain.from_iterable(points(rows)), strict=True):
        check_record(obs, point)
        history[obs["arm"], obs["id"]].append(obs)
        if obs["probe"]:
            probes.append(obs["probe"])
        saves += sum(k.endswith(".view") for k in obs["dashboards"])
    panel = labels()
    totals = {k: Counter() for k in ARMS}
    for row in rows:
        key = row["arm"], row["id"]
        totals[key[0]].update(analyze_path(row, history[key], panel[key[1]]))
    clocks = data["timings"]
    keys(clocks, "fixture_rpc review_rpc grafana_calls total_ms install_ms postgres_ms")
    for field in ("postgres_ms", "install_ms", "total_ms"):
        duration(clocks[field])
    check(clocks["total_ms"] >= clocks["install_ms"] + clocks["postgres_ms"], "Truncated run")
    n_readonly = sum(len(x["denied_updates"]) for x in events)
    for tag, n, denied in [("fixture_rpc", 57, 2), ("review_rpc", len(events), n_readonly)]:
        check(
            clocks[tag] == {"search": 2 * n, "read": 12 * n, "write": denied}
            and all(type(i) is int for i in clocks[tag].values()),
            "Wrong application counters",
        )
    check(
        type(clocks["grafana_calls"]) is int
        and clocks["grafana_calls"]
        >= 7 * len(events) + 2 * saves + 3 * sum(len(r["samples"]) for r in probes),
        "Missing dashboard calls",
    )
    normalized = [
        {k: v for k, v in e.items() if k != "probe"}
        for key in sorted(history)
        for e in history[key]
    ]
    summary = {
        "arms": {k: dict(v) for k, v in totals.items()},
        "review_accounts_per_system": len(rows),
        "checkpoints": len(events),
        "header_reads": 6 * len(events),
        "line_reads": 6 * len(events),
        "denied_updates": n_readonly,
        "dashboard_gets": 2 * len(events),
        "dashboard_saves_attempted": saves,
        "visible_changes": len(probes),
        "semantic_sha256": fingerprint({"observations": normalized, "controls": data["controls"]}),
    }
    timing = {
        "reverse": data["reverse"],
        "total_ms": clocks["total_ms"],
        "grafana_calls": clocks["grafana_calls"],
        "first_disagreements": sum(not agrees(r["samples"][0], r["expected"]) for r in probes),
        "slowest_confirmation_ms": max(r["samples"][-1]["ms"] for r in probes),
    }
    return summary, timing
