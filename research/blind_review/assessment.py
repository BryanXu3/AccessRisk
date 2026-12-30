"""Recompute a sealed study from raw forms, two native runs and the frozen input book."""

from collections import Counter
from itertools import zip_longest

from accessrisk.business_panel import (
    METHODS,
    compare,
    compare_reviewers,
    read_answers,
    score_path,
)
from accessrisk.cross_review import CATALOG, ordered
from accessrisk.term_review import check, keys
from research.blind_review.design import (
    ARMS,
    DAY,
    HERE,
    LOCK,
    POLICIES,
    digest,
    encoded,
    load_design,
    strict_json,
)
from research.blind_review.measure import paired, verify
from research.blind_review.panel import SEAL, original
from research.term_review.settling import agrees

RAW = (HERE / "observed.json", HERE / "repeat.json")
RESULT = HERE / "results.json"
REVIEW_REV = "73a0430e56337a81ef22d95c1a262afa23d4f007"


def trace_digest(traces):
    """Include all participants, both identities, the point, and the two products."""
    index = [[who, step, entry] for (who, step), entry in sorted(traces.items())]
    return digest(encoded(index))


def sample_summary(capture):
    probes = [r for r in capture["observed"] if r["probe"]]
    results = {}
    for direction, target in (("grant", True), ("withdraw", False)):
        group = [r["probe"]["samples"] for r in probes if r["probe"]["expected"] is target]
        results[direction] = {
            "changes": len(group),
            "confirmed_twice": sum(all(agrees(row, target) for row in s[-2:]) for s in group),
            "first_read": dict(sorted(Counter(str(s[0]["get"]) for s in group).items())),
            "first_listed": sum(s[0]["listed"] for s in group),
            "first_agreed": sum(agrees(s[0], target) for s in group),
            "inconsistent_at_least_once": sum(
                any(r["listed"] != (r["get"] == 200) for r in s) for s in group
            ),
            "max_confirmation_ms": max((s[-1]["ms"] for s in group), default=None),
        }
    return results


def technical(capture, traces):
    """Summaries of diagnostic timings cannot affect the business panel."""
    stats = capture["timings"]
    work = capture["observed"]
    waits = {}
    for r in work:
        if r["probe"]:
            waits[r["step"]] = max(waits.get(r["step"], 0), r["probe"]["samples"][-1]["ms"])
    spent = sum(stats[k] for k in stats if k.endswith("_ms") and k != "total_ms")
    spent += sum(r["apply_ms"] + r["read_ms"] for r in work)
    check(stats["total_ms"] + 2 >= spent, "Report shorter than recorded phases")
    check(stats["total_ms"] >= sum(waits.values()), "Impossible sample duration")
    # Identity, team list, permissions and both fixture/user GETs. Reading a
    # dashboard adds a save attempt and a version check. Probes add 3 calls each.
    # Exclude health, installation and membership setup from this lower bound.
    minimum = sum(
        7
        + 2 * sum(k.endswith(".view") for k in row["dashboards"])
        + (3 * len(row["probe"]["samples"]) if row["probe"] else 0)
        for row in work
    )
    check(stats["grafana_calls"] >= minimum, "Missing dashboard probes")
    return {
        "reverse": capture["reverse"],
        "accounts_per_system": len({k for k, _ in traces}),
        "checkpoints": len(work),
        "interventions": sum(row["step"] != 0 for row in work),
        "searches": stats["search"],
        "quotation_reads": stats["read"],
        "get_calls_to_two_boards_at_checkpoints": 2 * len(work),
        "elapsed_ms": stats["total_ms"],
        "readback_sha256": trace_digest(traces),
        "visibility": sample_summary(capture),
    }


def structure(capture):
    keys(capture, "schema source reverse timings observed")
    check(type(capture["observed"]) is list, "Expected an observation sequence")
    for row in capture["observed"]:
        check(type(row) is dict and "probe" in row, "Missing observation or probe")
        probe = row["probe"]
        if probe is not None:
            keys(probe, "zone expected samples outcome")


def check_replay(capture, cards, target):
    structure(capture)
    traces = verify(capture, cards)
    check(trace_digest(traces) == target, "Native observations do not match the archive")
    return technical(capture, traces)


def observed_cards(cards, traces):
    """Replace predictions by the rights reconstructed from the ordinary accounts."""
    measured = []
    for card in cards:
        rebuilt = {**card}
        for arm, prefix in zip(ARMS, ("E", "R"), strict=True):
            trajectory = [card["before"], *card[arm]["steps"]]
            states = []
            for stage, expected in enumerate(trajectory):
                point = traces[prefix + card["id"], stage]
                rights = [*point["read"], *point["dashboards"]]
                check(
                    len(rights) == len(set(rights)) and set(rights) <= CATALOG.keys(), "Bad probe"
                )
                states.append({**expected, "rights": ordered(rights)})
            check(states[0] == rebuilt["before"], "Initial probe differs")
            rebuilt[arm] = {**card[arm], "steps": states[1:]}
        measured.append(rebuilt)
    check(measured == cards, "Business evaluation cannot substitute unobserved rights")
    return measured


def run_data():
    rows, cards = load_design()
    captures = [strict_json(f) for f in RAW]
    for capture in captures:
        structure(capture)
    traces = paired(captures, cards)
    measured = observed_cards(cards, traces)
    checks = [technical(capture, traces) for capture in captures]
    return rows, measured, captures, checks


def case_scores(card, label):
    return {
        method: score_path(card["before"]["rights"], card[method], label) for method in POLICIES
    }


def matrix(rows, cards, answers):
    ids = [r["id"] for r in rows]
    a, b = (read_answers(sheet, ids) for sheet in answers)
    consensus, _ = compare_reviewers(a, b)
    profile = []
    for row, card in zip_longest(rows, cards):
        check(row and card and row["id"] == card["id"], "Misaligned case")
        uid = row["id"]
        verdict = consensus.get(uid)
        profile.append(
            {
                "id": uid,
                "verdict": verdict["verdict"] if verdict else "disputed",
                "outcomes": case_scores(card, verdict) if verdict else {},
                "omissions": [
                    {
                        "id": test["id"],
                        "silent": score_path(card["before"]["rights"], test["silent"], verdict),
                        "guarded": score_path(card["before"]["rights"], test["guarded"], verdict),
                    }
                    for test in card["omissions"]
                    if verdict
                ],
            }
        )
    return profile


def summary(rows, cards, captures, checks):
    check(POLICIES == METHODS, "Different policy lists")
    answers = original(rows)
    score = compare(cards, *answers)
    profile = matrix(rows, cards, answers)
    return {
        "schema": "accessrisk.shift-report.v1",
        "as_of": DAY,
        "panel_type": "simulated_same_model",
        "ballot_commit": REVIEW_REV,
        "ballot_record_sha256": digest(SEAL.read_bytes()),
        "lock_sha256": digest(LOCK.read_bytes()),
        "source": captures[0]["source"],
        "observations": {f.name: digest(f.read_bytes()) for f in RAW},
        "measurements": checks,
        **score,
        "cases": {entry["id"]: digest(encoded(entry)) for entry in profile},
    }
