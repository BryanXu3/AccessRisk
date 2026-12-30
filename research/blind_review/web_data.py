"""Non-interactive build step. Only the archived synthetic material can enter the site."""

import json

from accessrisk.cross_review import CATALOG
from research.blind_review.assessment import matrix
from research.blind_review.design import ARMS, ROOT, work_order
from research.blind_review.panel import original
from research.blind_review.signoff.run import verified as verified_signatures

WEB = ROOT / "web/blind-data.js"


def compact(state):
    return {
        k: state[k] for k in ("config", "rights", "conflicts", "system", "change") if k in state
    }


def route(plan):
    return {
        **{k: plan[k] for k in ("status", "reason", "active", "required", "allowed") if k in plan},
        "steps": [compact(s) for s in plan["steps"]],
    }


def effects(score):
    return {
        k: v
        for k, v in score.items()
        if k
        in {
            "status",
            "resolved",
            "repair",
            "match",
            "adjusted",
            "abstain",
            "verdict",
            "bypass",
            "lost",
            "missing_end",
            "pending_excess",
            "new_excess",
            "new_conflicts",
            "excess_end",
            "restored",
            "first_loss",
        }
    }


def build(rows, cards, captures, report, post):
    answers = original(rows)
    sheets = [{r["id"]: r for r in sheet} for sheet in answers]
    outcomes = matrix(rows, cards, answers)
    extra = {r["id"]: r for r in post["pending"]}

    def per_case(row, card, result):
        uid = card["id"]
        receipts = [
            {
                "id": event["id"],
                "silent": route(drop["silent"]),
                "guarded": route(drop["guarded"]),
                "impact": effects(score["silent"]),
            }
            for event, drop, score in zip(
                row["receipts"], card["omissions"], result["omissions"], strict=True
            )
        ]
        return {
            **work_order(row),
            "last": row["last"],
            "verdict": result["verdict"],
            "judgments": [sheet[uid] for sheet in sheets],
            "before": compact(card["before"]),
            "plans": {m: route(card[m]) for m in result["outcomes"]},
            "outcomes": {k: effects(v) for k, v in result["outcomes"].items()},
            "deletions": receipts,
            "observed": {
                arm: [
                    [item for item in capture["observed"] if item["case"] == prefix + uid]
                    for capture in captures
                ]
                for arm, prefix in zip(ARMS, ("E", "R"), strict=True)
            },
            "pending": extra.get(uid),
        }

    data = {
        "schema": "accessrisk.blind-view.v1",
        "day": report["as_of"],
        "catalog": CATALOG,
        "agreement": report["agreement"],
        "review": report["common"],
        "traces": report["measurements"],
        "extra": post["options"],
        "signoff": verified_signatures(),
        "source": report["source"],
        "cases": [per_case(*triple) for triple in zip(rows, cards, outcomes, strict=True)],
    }
    js = (
        json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        .replace("<", r"\u003c")
        .replace("\u2028", r"\u2028")
        .replace("\u2029", r"\u2029")
    )
    return ("window.BLIND_REVIEW = " + js + ";\n").encode("utf-8")
