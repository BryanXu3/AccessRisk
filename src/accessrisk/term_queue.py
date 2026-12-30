"""A dated, read-only list of current duties and outstanding approval handoffs.

Validate whole snapshots before looking at any one person. An unknown case is never a
zero. A new plan and the next action covered by an old approval are separate outputs.
"""

from collections import Counter

from .cross_review import CATALOG, NAMES, SOURCES, ordered, sources
from .term_guard import Decision, read_observation, recheck
from .term_review import RosterError, check, config, forecast, sequence

QUEUE = "accessrisk.queue.v1"
STATES = ("resume", "renew", "submit", "manual", "hold", "match", "closed")
ORDINARY = {"plan": "submit", "match": "match", "blocked": "manual", "hold": "hold"}
GUARDED = {
    "ready": "resume",
    "partial": "resume",
    "stale": "renew",
    "complete": "closed",
    "hold": "hold",
}
NOTES = {
    "submit": "有新的整改建议。先核准业务范围和变更顺序，再由负责人送审。",
    "match": "本次清单中的实际授权符合有效任务。下一次任务变化时再复核。",
    "manual": "当前授权目录内没有可行方案。需人工拆分任务或调整角色设计。",
    "hold": "资料不足，保留原状。核对在期职责、身份和授权来源。",
}


def changes(prior, active, proof, model, point, fallback):
    """Contrast approved intent with today's duties. Do not simulate an unapproved write."""
    was, now = prior["people"][0], active["people"][0]
    old = {t["id"]: t for t in was["tickets"]}
    duties = {t["id"]: t for t in now["tickets"]}
    facts = []
    if active["as_of"] != prior["as_of"]:
        facts.append("已跨过审批日")
    if (was["department"], was["job"]) != (now["department"], now["job"]):
        facts.append("归属部门或岗位变化")
    if was["revision"] != now["revision"]:
        facts.append(f"清单由第 {was['revision']} 版变为第 {now['revision']} 版")
    for kind, items in (
        ("新增工单", duties.keys() - old.keys()),
        ("移除工单", old.keys() - duties.keys()),
        ("内容变更", {k for k in old.keys() & duties.keys() if old[k] != duties[k]}),
    ):
        if items:
            facts.append(kind + " " + "、".join(sorted(items)))
    n = proof["current"]["step"]
    route = proof["approval"]["route"]
    target = tuple(route[-1])
    if n < len(route):
        expected = set(sources(route[n][-1]))
        actual = set(now["grafana"])
        labels = dict(zip(SOURCES, NAMES, strict=True))
        for verb, diff in (("已无", expected - actual), ("另有", actual - expected)):
            if diff:
                facts.append(verb + "、".join(labels[s] for s in sorted(diff)))
        if list(now["odoo"]) != route[n][:3]:
            facts.append("Odoo 配置与先前步骤不符")
    if not facts:
        return fallback
    detail = "，".join(facts) + "。"
    missing = ordered(set(point["required"]) - model[target])
    if missing and point["status"] != "hold":
        detail += "按旧单的目标配置将缺少" + "、".join(CATALOG[k] for k in missing) + "。"
    return detail + "旧审批失效，请按当前任务和授权来源重审。"


def compare(prior, active, proof, model, point):
    """A stale approval is not evidence of the current grants. Require a fresh readback."""
    if proof is None:
        return Decision("hold", "在原审批清单中，但缺少本次交接记录。先补齐回执。")
    decision = recheck(prior, active, proof, model)
    if decision.status != "stale":
        return decision
    worker = active["people"][0]
    try:
        history = sequence(proof["history"], len(proof["approval"]["route"]) - 1, 0)
        observed = read_observation(proof["current"], worker, active["as_of"], model)
        check(
            proof["current"]["step"] == len(history) and observed == config(worker, model),
            "Different current state",
        )
    except RosterError:
        return Decision("hold", "旧审批已失效，当前回读也不完整。先确认账号和权限，再申请。")
    return Decision("stale", changes(prior, active, proof, model, point, decision.reason))


def make_row(case, employee, decision, old_steps):
    first, *later = case["points"]
    status = ORDINARY[first["status"]]
    reason = NOTES[status]
    if decision is not None:
        if decision.status == "hold" or status == "hold":
            status = "hold"
        elif status != "manual":
            status = GUARDED[decision.status]
        reason = decision.reason
    known = status != "hold"
    before = first["before"]
    if known:
        check(before is not None, "Missing starting state")
    observed = set(before["rights"]) if known else set()
    steps = [
        {k: step[k] for k in ("system", "change", "rights")}
        for step in first["steps"]
        if status in {"submit", "renew", "resume"}
    ]
    done = decision.done if decision and status in {"resume", "closed"} else 0
    next_step = decision.next_step if status == "resume" else None
    if status == "resume":
        check(steps and steps[0]["change"] == next_step, "Unexpected next proposal")
    return {
        **{k: employee[k] for k in ("id", "department", "job", "erp", "board", "revision")},
        "status": status,
        "reason": reason,
        "advice": first["reason"]
        if known or first["status"] == "hold"
        else "补证前不出具变更建议。",
        "proof": decision.status if decision else "none",
        "done": done,
        "next": next_step,
        "acknowledged": [s["change"] for s in old_steps[:done]],
        "steps": steps,
        "next_date": later[0]["date"] if known and later else None,
        "config": before["config"] if known else None,
        **{k: first[k] if known else None for k in ("active", "required", "allowed")},
        "current": ordered(observed) if known else None,
        "extra": ordered(observed - set(first["allowed"])) if known else None,
        "missing": ordered(set(first["required"]) - observed) if known else None,
    }


def totals(rows):
    known = [r for r in rows if r["status"] != "hold"]
    counts = Counter(r["status"] for r in rows)
    return {
        "people": len(rows),
        "known": len(known),
        "by_status": {name: counts[name] for name in STATES},
        "extra": sum(len(r["extra"]) for r in known),
        "missing": sum(len(r["missing"]) for r in known),
        "pending_extra": sum(len(r["extra"]) for r in known if r["status"] == "renew"),
    }


def build_queue(fresh, model, *, approved=None, proofs=None):
    """Approved is the independent roster of outstanding changes, not the entire workforce."""
    report = forecast(fresh, model)
    current = {p["id"]: p for p in fresh["people"]}
    old, history = {}, {}
    check((proofs is None) == (approved is None), "Supply both pending roster and handoffs")
    if approved is not None:
        earlier = forecast(approved, model)
        old = {p["id"]: p for p in approved["people"]}
        check(old.keys() <= current.keys(), "A pending employee is absent from the new inventory")
        check(
            type(proofs) is dict and proofs.keys() <= old.keys(),
            "Unexpected evidence outside the pending roster",
        )
        # No fallback to inventing a missing approval from today's suggested changes.
        for case in earlier["cases"]:
            p = case["points"][0]
            check(p["status"] == "plan", "The pending roster must identify original proposals")
            history[case["id"]] = p["steps"]
    rows = []
    for case in report["cases"]:
        worker = case["id"]
        decision = None
        if worker in old:
            # Scoping after complete validation prevents cross-person ambiguity and
            # avoids replaying the full organisation's future calendar for each receipt.
            decision = compare(
                {**approved, "people": [old[worker]]},
                {**fresh, "people": [current[worker]]},
                proofs.get(worker),
                model,
                case["points"][0],
            )
        rows.append(make_row(case, current[worker], decision, history.get(worker, [])))
    rows.sort(key=lambda r: r["id"])
    return {
        "schema": QUEUE,
        "demo": False,
        "as_of": fresh["as_of"],
        "through": fresh["through"],
        "catalog": dict(CATALOG),
        "rows": rows,
        "summary": totals(rows),
    }
