"""Score a simulated second signature against the prior blinded panel and measured states."""

from accessrisk.business_panel import read_answers, same_choice, score_path
from accessrisk.term_review import check, keys, sequence
from research.blind_review.design import load_design
from research.blind_review.panel import original
from research.blind_review.signoff.packets import ARMS, PAIRS, SEATS

DECISIONS = ("sign", "return", "hold")


def votes(desk, submitted):
    """Accept exactly one structured decision and a printable reason per card in packet order."""
    result = {}
    count = len(desk)
    for item, row in zip(desk, sequence(submitted, count, count), strict=True):
        keys(row, "ref decision reason")
        check(row["ref"] == item["ref"], "Wrong seat, missing card or reordered decision")
        check(row["decision"] in DECISIONS, "Unrecognized decision")
        reason = row["reason"]
        check(
            type(reason) is str
            and reason.strip() == reason
            and 0 < len(reason) <= 500
            and reason.isprintable(),
            "Provide one short, printable reason",
        )
        check(item["id"] not in result, "Duplicate card")
        result[item["id"]] = {**row, "arm": item["arm"]}
    return result


def baseline(cases):
    rows, _ = load_design()
    a, b = [read_answers(s, [r["id"] for r in rows]) for s in original(rows)]
    result = {}
    for uid, (row, card) in cases.items():
        check(same_choice(a[uid], b[uid]), "The original panel disagreed")
        path = score_path(card["before"]["rights"], card["export"], a[uid])
        if path["verdict"] != "assess":
            target = "hold"
        elif path["resolved"]:
            target = "sign"
        else:
            target = "return"
        result[uid] = {
            "reference": target,
            "receipts": len(row["receipts"]),
            "changed": path["action"],
            "loss": path.get("lost", []),
            "worked": path.get("resolved", False),
            "missed_stop": bool(path.get("bypass") and not path["action"]),
        }
    return result


def outcome(reference, decisions):
    check(reference.keys() == decisions.keys(), "Unpaired decision")
    unsafe = [k for k, v in reference.items() if v["reference"] != "sign"]
    good = [k for k in reference if k not in unsafe]
    approved = {k for k, v in decisions.items() if v == "sign"}
    return {
        "total": len(reference),
        "eligible": len(good),
        "delayed": [k for k in good if k not in approved],
        "unsafe": len(unsafe),
        "signed_unsafe": [k for k in unsafe if k in approved],
        "interrupted": [k for k in reference if reference[k]["loss"] and k in approved],
        "missed_stop": [k for k in reference if reference[k]["missed_stop"] and k in approved],
    }


def metrics(reference, matched):
    results = {}
    for arm in ARMS:
        group = {k: matched[k][arm] for k in reference}
        results[arm] = {
            **outcome(reference, group),
            "exact": sum(reference[k]["reference"] == v for k, v in group.items()),
            "matrix": {
                x: {
                    y: sum(r["reference"] == x and group[k] == y for k, r in reference.items())
                    for y in DECISIONS
                }
                for x in DECISIONS
            },
        }
    a, b = [results[k] for k in ARMS]

    def newly(before, after, key):
        return [k for k in after[key] if k not in before[key]]

    return {
        **results,
        "intercepted": newly(b, a, "signed_unsafe"),
        "newly_signed": newly(a, b, "signed_unsafe"),
        "newly_delayed": newly(a, b, "delayed"),
        "released": newly(b, a, "delayed"),
    }


def measure(reference, by_seat):
    pairings = {}
    reports = {}
    for pair in PAIRS:
        pairs = {}
        for uid in reference:
            choices = {by_seat[s][uid]["arm"]: by_seat[s][uid]["decision"] for s in pair}
            check(set(choices) == set(ARMS), "Unbalanced proposal")
            pairs[uid] = choices
        pairings[pair] = pairs
        reports[pair] = {
            section: metrics({k: r for k, r in reference.items() if keep(r)}, pairs)
            for section, keep in (
                ("all", lambda r: True),
                ("informative", lambda r: r["receipts"] > 0),
                ("control", lambda r: r["receipts"] == 0),
            )
        }
    disputed = {}
    dual = {}
    for arm in ARMS:
        votes_by_id = {k: {p[k][arm] for p in pairings.values()} for k in reference}
        disputed[arm] = [k for k, v in votes_by_id.items() if len(v) > 1]
        joint = {k: "sign" if values == {"sign"} else "stop" for k, values in votes_by_id.items()}
        dual[arm] = outcome(reference, joint)
    return {"replications": reports, "disagreements": disputed, "two_required": dual}


def score(cases, desks, submissions):
    check(set(submissions) == set(SEATS), "Four complete ballots required")
    by_seat = {s: votes(desks[s], submissions[s]) for s in SEATS}
    reference = baseline(cases)
    return {
        "schema": "accessrisk.signoff.v1",
        "study": "Additional simulated reviewers from the same model family on existing proposals",
        **measure(reference, by_seat),
        "cases": {
            uid: {**item, "votes": {s: by_seat[s][uid] for s in SEATS}}
            for uid, item in reference.items()
        },
    }
