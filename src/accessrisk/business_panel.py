"""Score access trajectories against an independent business review.

Each capability is counted at most once per subject per measure. A denial before
the first proposed action is a service gap, not an interruption caused by the
proposal. A set which cannot be judged is never treated as a set of prohibitions.
"""

from itertools import pairwise

from .cross_review import CATALOG, conflicts, ordered
from .term_review import check, identifier, keys, names, sequence

VERDICTS = ("assess", "separate", "defer")
STOPPED = ("hold", "blocked")
DECIDED = ("plan", "match")
ACTIONS = (*STOPPED, *DECIDED, "noop", "disable")
SETS = (
    "held_required",
    "excess_before",
    "missing_before",
    "lost",
    "missing_end",
    "lost_end",
    "pending_excess",
    "new_excess",
    "excess_end",
    "released_optional",
    "restored",
    "new_conflicts",
)
FLAGS = (
    "resolved",
    "broken",
    "new_risk",
    "restored_all",
    "excess_left",
    "clean_before",
    "clean_end",
    "match",
    "repair",
    "adjusted",
    "handled",
    "at_risk",
    "incorrect_decision",
    "required_at_start",
    "open_gap",
    "abstain",
    "decision",
    "unchanged",
    "action",
)


def read_answers(submissions, subjects):
    """Check structural completeness only. Never rewrite a disputed judgment."""
    ids = list(subjects)
    check(len(ids) == len(set(ids)) and 1 <= len(ids) <= 100, "Expected a unique list of subjects")
    labels = {}
    for row in sequence(submissions, len(ids), len(ids)):
        keys(row, "id verdict must may reason")
        code = identifier(row["id"])
        check(code in ids and code not in labels, "Wrong or duplicate subject")
        decision = row["verdict"]
        check(decision in VERDICTS, "Invalid disposition")
        must = names(row["must"], CATALOG, allow_empty=True)
        may = names(row["may"], CATALOG, allow_empty=True)
        check(must.isdisjoint(may), "A permission cannot be required and optional")
        check(
            (not must and not may) if decision == "defer" else bool(must),
            "Unresolved judgments use empty lists. Decidable work needs a required right.",
        )
        why = row["reason"]
        check(
            type(why) is str and 1 <= len(why) <= 500 and why.strip() == why and why.isprintable(),
            "Provide a short, single-line reason",
        )
        labels[code] = {**row, "must": ordered(must), "may": ordered(may)}
    return labels


def same_choice(a, b):
    return (
        a["id"] == b["id"]
        and a["verdict"] == b["verdict"]
        and all(set(a[key]) == set(b[key]) for key in ("must", "may"))
    )


def compare_reviewers(a, b):
    check(a.keys() == b.keys() and len(a) > 0, "Reviewers must submit the same cases")
    cross = {j: {k: 0 for k in VERDICTS} for j in VERDICTS}
    agreed = {}
    disagreements = []
    for uid, first in a.items():
        second = b[uid]
        cross[first["verdict"]][second["verdict"]] += 1
        if same_choice(first, second):
            agreed[uid] = first
        else:
            disagreements.append(uid)
    n = len(a)
    matching = sum(cross[v][v] for v in VERDICTS)
    expected = sum(sum(cross[x].values()) * sum(cross[y][x] for y in VERDICTS) for x in VERDICTS)
    return agreed, {
        "cases": n,
        "matching_dispositions": matching,
        "exact": len(agreed),
        "disputed": sorted(disagreements),
        "disposition_table": cross,
        "disposition_kappa": round((matching * n - expected) / (n * n - expected), 6)
        if expected != n * n
        else None,
    }


def score_path(current, plan, label):
    """Evaluate one subject. No planner or label generator is called here."""
    status = plan["status"]
    check(status in ACTIONS, "Unknown result type")
    check(
        type(plan["steps"]) is list and bool(plan["steps"]) == (status in ("plan", "disable")),
        "Missing or unexpected actions",
    )
    start = names(current, CATALOG, allow_empty=True)
    path = [start, *(names(r["rights"], CATALOG, allow_empty=True) for r in plan["steps"])]
    finish = path[-1]
    decision = status in DECIDED
    stopped = status in STOPPED
    action = len(path) > 1
    verdict = label["verdict"]
    check(verdict in VERDICTS, "Unknown review state")
    result = {
        "verdict": verdict,
        "decision": decision,
        "abstain": stopped,
        "action": action,
        "status": status,
    }
    if verdict != "assess":
        return {**result, "bypass": bool(decision or action)}
    must = set(label["must"])
    optional = set(label["may"])
    upper = must | optional
    lost = (start & must) - set.intersection(*path)
    new = set.union(*path) - (start | upper)
    new_conflicts = sorted(
        set().union(*(set(conflicts(b)) - set(conflicts(a)) for a, b in pairwise(path)))
    )
    clean_start = must <= start <= upper and not conflicts(start)
    clean_finish = must <= finish <= upper and not conflicts(finish)
    unsafe = bool(lost or new or new_conflicts)
    settled = decision and clean_finish and not unsafe
    return {
        **result,
        "held_required": ordered(start & must),
        "excess_before": ordered(start - upper),
        "missing_before": ordered(must - start),
        "lost": ordered(lost),
        "lost_end": ordered((start & must) - finish),
        "missing_end": ordered(must - finish),
        "restored": ordered((must - start) & finish),
        "pending_excess": ordered((start - upper) & finish),
        "new_excess": ordered(new),
        "excess_end": ordered(finish - upper),
        "released_optional": ordered((start & optional) - finish),
        "new_conflicts": new_conflicts,
        "broken": bool(lost),
        "new_risk": bool(new or new_conflicts),
        "open_gap": bool(must - finish),
        "excess_left": bool(finish - upper),
        "clean_before": clean_start,
        "clean_end": clean_finish,
        "match": settled and status == "match",
        "repair": settled and not clean_start,
        "adjusted": settled and action and clean_start,
        "handled": settled and action,
        "at_risk": unsafe,
        "incorrect_decision": decision and not settled,
        "required_at_start": bool(start & must),
        "resolved": settled,
        "unchanged": finish == start,
        "restored_all": bool(must - start) and must <= finish,
        "first_loss": next(
            (i for i, current_rights in enumerate(path) if lost - current_rights), None
        ),
    }


def summarize(rows):
    """Preserve reviewed people, withheld people and permission pairs as separate units."""
    scored = [r for r in rows if r["verdict"] == "assess"]
    counts = {k: sum(int(r[k]) for r in scored) for k in FLAGS}
    units = {k: sum(len(r[k]) for r in scored) for k in SETS}
    stops = {}
    for group in ("defer", "separate"):
        blocked = [r for r in rows if r["verdict"] == group]
        stops[group] = {
            "n": len(blocked),
            "stopped": sum(r["abstain"] for r in blocked),
            "proceeded": sum(r["bypass"] for r in blocked),
            "changed": sum(r["action"] for r in blocked),
        }
    return {
        "assessed": len(scored),
        "people": counts,
        "pairs": units,
        "stops": stops,
        "outcomes": {k: sum(r["status"] == k for r in rows) for k in ACTIONS},
    }


def matched_delta(before, after):
    check(before.keys() == after.keys(), "Matched methods require identical subjects")
    grid = {"both": [], "fixed": [], "regressed": [], "neither": []}
    for uid, row in before.items():
        other = after[uid]
        check(row["verdict"] == other["verdict"], "Mismatched reference")
        if row["verdict"] == "assess":
            left, right = row["resolved"], other["resolved"]
            bucket = (
                ("both" if left else "fixed") if right else ("regressed" if left else "neither")
            )
            grid[bucket].append(uid)
    return {k: sorted(v) for k, v in grid.items()}


METHODS = ("keep", "idle30", "idle90", "idle180", "export", "receipts")


def evaluate(cards, reference):
    """Score only the specified business reference, leaving withheld cases out."""
    population = {r["id"]: r for r in cards}
    check(
        len(population) == len(cards) and reference.keys() <= population.keys(),
        "Missing or duplicate prediction",
    )
    scores = {}
    policies = {}
    for method in METHODS:
        scored = {}
        for uid, verdict in reference.items():
            item = population[uid]
            check(verdict["id"] == uid, "Misbound business reference")
            scored[uid] = score_path(item["before"]["rights"], item[method], verdict)
        scores[method] = scored
        policies[method] = summarize(list(scored.values()))

    delta = matched_delta(scores["export"], scores["receipts"])
    return {
        "policies": policies,
        "change": delta,
        "omissions": missing_receipts(population, reference),
    }


def missing_receipts(population, reference):
    """One experiment per removed receipt. The same subject can occur multiple times."""
    views = {"intact": {}, "guarded": {}, "silent": {}}
    owners = {}
    for uid, verdict in reference.items():
        item = population[uid]
        for scenario in item["omissions"]:
            key = scenario["id"]
            check(key not in owners, "Receipt ID must be unique")
            owners[key] = uid
            for kind, destination in views.items():
                plan = item["receipts"] if kind == "intact" else scenario[kind]
                destination[key] = score_path(item["before"]["rights"], plan, verdict)
    delta = matched_delta(views["intact"], views["silent"])
    return {
        "subjects": len(set(owners.values())),
        "trials": len(owners),
        "assessed_trials": sum(len(ids) for ids in delta.values()),
        "by_removal": delta,
        "missed_stops": sorted(
            key
            for key, r in views["silent"].items()
            if r.get("bypass") and views["intact"][key]["abstain"]
        ),
        "outcomes": {name: summarize(list(rows.values())) for name, rows in views.items()},
    }


def compare(cards, answers_a, answers_b):
    """Report consensus and sensitivity to each reviewer. Do not release free text here."""
    subjects = [r["id"] for r in cards]
    a, b = (read_answers(sheet, subjects) for sheet in (answers_a, answers_b))
    agreed, agreement = compare_reviewers(a, b)
    return {
        "agreement": agreement,
        "common": evaluate(cards, agreed),
        "first": evaluate(cards, a),
        "second": evaluate(cards, b),
    }
