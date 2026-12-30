"""Recompute handoff outcomes and compare each paired control with its expected job duties."""

from accessrisk.cross_review import ordered
from accessrisk.term_guard import person
from accessrisk.term_review import check, forecast, keys
from research.paired_review.study import load
from research.term_review.handoff_lab.snapshots import (
    CATALOG,
    PREVIOUS,
    SUBJECTS,
    TWINS,
    WORKERS,
    handoff,
    load_reports,
    read_back,
    replace,
    review,
    selected,
)
from research.term_review.observations import EVIDENCE, check_probe, duration

# The comparison subjects are separate aliases observed at the same milestones.
CHECKPOINTS = {
    "initial": SUBJECTS,
    "acknowledged": ("T05", "U05"),
    "revisit": SUBJECTS,
    "blind_middle": TWINS,
    "guarded": WORKERS,
    "blind": TWINS,
    "approved_erp": ("T06", "T07"),
    "approved_board": ("T07",),
}
# Expected changes count sheet entries even when an assignment is already absent.
ATTEMPTS = [
    ["interruption", "T05", "limit_company", True],
    ["interruption", "U05", "limit_company", True],
    ["blind", "U05", "limit_company", False],
    ["blind", "U06", "limit_company", True],
    ["blind", "U07", "limit_company", True],
    ["resume", "T05", "remove_south", True],
    ["blind", "U05", "remove_south", True],
    ["blind", "U06", "remove_south", True],
    ["blind", "U07", "remove_south", False],
    ["reapproved", "T06", "limit_company", True],
    ["reapproved", "T07", "limit_company", True],
    ["reapproved", "T07", "remove_direct", True],
]
FINAL = {"T05": "guarded", "T06": "approved_erp", "T07": "approved_board"}


def expect_state(stage, k):
    who = k[-1]
    if stage == "initial":
        return "AB", ["east", "south"]
    if stage == "acknowledged":
        return "A", ["east", "south"]
    if stage == "revisit":
        return ("A" if who == "5" else "AB"), ["east", "direct" if who == "7" else "south"]
    if stage == "blind_middle":
        return "A", ["east", "direct" if who == "7" else "south"]
    if stage == "blind":
        return "A", (["east", "direct"] if who == "7" else ["east"])
    if stage == "guarded" and who != "5":
        return "AB", ["east", "direct" if who == "7" else "south"]
    if stage == "approved_erp":
        return "A", ["east", "direct" if who == "7" else "south"]
    return "A", ["east"]


def records(data):
    keys(data, "measurements attempts probes decisions timings source")
    check(data["source"] == load(EVIDENCE)["source"], "Incompatible process versions")
    expected = [(stage, k) for stage, participants in CHECKPOINTS.items() for k in participants]
    for name in ("measurements", "attempts", "probes", "decisions"):
        check(type(data[name]) is list, "Expected an ordered sequence")
    index = {}
    for r, pair in zip(data["measurements"], expected, strict=True):
        keys(
            r,
            "stage id accounts odoo grafana erp_status erp_list erp_reads board_list board_reads board_get",
        )
        stage, k = pair
        check((r["stage"], r["id"]) == pair, "Subject or stage mismatch")
        read_back(r)
        scope, paths = expect_state(stage, k)
        check(r["odoo"] == ["own", "none", scope] and r["grafana"] == paths, "Grant path mismatch")
        quotes = [z + "." + s for z in scope for s in ("self", "pool")]
        boards = ["A.view", "B.view"] if len(paths) > 1 else ["A.view"]
        check(r["erp_reads"] == quotes and r["board_reads"] == boards, "Incorrect observation")
        check(
            r["board_get"] == {"A": 200, "B": 200 if len(paths) > 1 else 403}
            and all(type(v) is int for v in r["board_get"].values()),
            "Wrong HTTP result",
        )
        index[pair] = r
    check(
        data["attempts"] == ATTEMPTS and all(type(c[-1]) is bool for c in data["attempts"]),
        "Wrong operation attempts",
    )
    probes = [
        (label, user)
        for label, user, action, changed in ATTEMPTS
        if changed and action.startswith("remove_")
    ]
    for p, tag in zip(data["probes"], probes, strict=True):
        keys(p, "stage id trace")
        check((p["stage"], p["id"]) == tag, "Incorrect readback subject")
        keys(p["trace"], "zone expected outcome samples")
        check_probe(p["trace"], ("B", False))
    counts = data["timings"]
    keys(counts, "search read grafana_calls postgres_ms install_ms total_ms")
    for key, factor in (("search", 1), ("read", 6)):
        check(
            type(counts[key]) is int and counts[key] == factor * len(expected), "Odoo call totals"
        )
    check(
        type(counts["grafana_calls"]) is int and counts["grafana_calls"] >= len(expected),
        "Grafana calls",
    )
    for name in ("total_ms", "install_ms", "postgres_ms"):
        duration(counts[name])
    early = max(p["trace"]["samples"][-1]["ms"] for p in data["probes"][:-1])
    late = data["probes"][-1]["trace"]["samples"][-1]["ms"]
    check(
        counts["total_ms"] > early + late + counts["install_ms"] + counts["postgres_ms"],
        "Incomplete runtime",
    )
    return index


def snapshot(record, k, roster):
    emp = person(roster, k)
    duty = forecast({**roster, "people": [emp]}, CATALOG)["cases"][0]["points"][0]
    rights = ordered(read_back(record))
    required = {"A.self", "A.pool", "A.view"}
    if k == "T06" and emp["revision"] == 2:
        required.add("B.view")
    check(duty["required"] == duty["allowed"] == ordered(required), "Duty assignment drift")
    return {
        "odoo": record["odoo"],
        "grafana": record["grafana"],
        "rights": rights,
        "revision": emp["revision"],
        "required": ordered(required),
        "missing": ordered(required - set(rights)),
        "excess": ordered(set(rights) - required),
    }


def evaluate(data):
    index = records(data)
    original, now = load_reports(index)
    check(
        original == selected(True) and now == selected(False),
        "Captured inventory differs from the paired exercise",
    )
    guard = replace(now, [index["guarded", k] for k in WORKERS])
    renewed = replace(guard, [index["approved_erp", k] for k in ("T06", "T07")])
    final = replace(renewed, [index["approved_board", "T07"]])
    decisions = []

    def expect(tag, k, outcome, status):
        check(outcome.status == status, "Incorrect handoff outcome")
        decisions.append([tag, k, outcome.status, outcome.done, outcome.next_step])
        return outcome

    ack = [index["acknowledged", "T05"]]
    lost = expect(
        "missing_receipt",
        "T05",
        review(original, now, ack, index["revisit", "T05"], lose=True),
        "hold",
    )
    result = {}
    for k, control in zip(WORKERS, TWINS, strict=True):
        history = ack if k == "T05" else []
        check(
            handoff(index["revisit", k], history, now) == load(PREVIOUS / (k + ".json")),
            "Different receipt fixture",
        )
        decision = expect(
            "original",
            k,
            review(original, now, history, index["revisit", k]),
            "partial" if k == "T05" else "stale",
        )

        def n(label, worker):
            return sum(op[:2] == [label, worker] for op in data["attempts"])

        item = {
            "decision": decision.status,
            "done": decision.done,
            "lost": lost.status if k == "T05" else None,
            "resumed": n("resume", k),
            "blind_attempts": n("blind", control),
            "renewed": n("reapproved", k),
            "initial": snapshot(index["initial", k], k, original),
            "revisit": snapshot(index["revisit", k], k, now),
            "guarded": snapshot(index["guarded", k], k, now),
            "blind": snapshot(index["blind", control], k, now),
            "final": snapshot(index[FINAL[k], k], k, now),
        }
        check(
            not item["final"]["missing"] and not item["final"]["excess"],
            "Final state violates the duty",
        )
        result[k] = item
    finish = index["guarded", "T05"]
    expect("done", "T05", review(original, guard, [*ack, finish], finish), "complete")
    for k in ("T06", "T07"):
        expect("new_approval", k, review(guard, guard, [], index["guarded", k], new=True), "ready")
    for k in ("T06", "T07"):
        record = index["approved_erp", k]
        expect(
            "post_erp",
            k,
            review(guard, renewed, [record], record, new=True),
            "complete" if k == "T06" else "partial",
        )
    last = index["approved_board", "T07"]
    done = [index["approved_erp", "T07"], last]
    expect("post_board", "T07", review(guard, final, done, last, new=True), "complete")
    check(
        decisions == data["decisions"] and all(type(d[3]) is int for d in data["decisions"]),
        "Decision log disagreement",
    )
    return result
