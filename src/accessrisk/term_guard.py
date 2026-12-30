"""Compare an approved recommendation with a fresh inventory and a bounded handoff log.

No actions are dispatched. The host owns approval authenticity, serialisation and the
integrity of the inventory. Even a passing comparison is a point-in-time observation.
"""

from dataclasses import dataclass

from .cross_review import CATALOG
from .term_review import (
    RosterError,
    check,
    config,
    day,
    forecast,
    identifier,
    keys,
    names,
    sequence,
)


@dataclass(frozen=True)
class Decision:
    status: str
    reason: str
    done: int = 0
    next_step: str | None = None
    subject: dict | None = None
    target: dict | None = None


def person(roster, worker):
    result = [p for p in roster["people"] if p["id"] == worker]
    check(len(result) == 1, "No unique worker")
    return result[0]


def policy(roster, member):
    job = next(
        j
        for j in roster["jobs"]
        if (j["department"], j["job"]) == (member["department"], member["job"])
    )
    tasks = {
        t["code"]: (t["label"], frozenset(t["rights"]), frozenset(t["optional"]))
        for t in roster["tasks"]
        if t["code"] in job["eligible"]
    }
    return member["department"], member["job"], frozenset(job["ceiling"]), tasks


def read_observation(row, worker, on, model):
    keys(row, "id erp board on revision step complete odoo grafana rights")
    check(
        (row["id"], row["erp"], row["board"]) == (worker["id"], worker["erp"], worker["board"]),
        "Subject mismatch",
    )
    check(
        type(row["revision"]) is int and row["revision"] == worker["revision"] and row["on"] == on,
        "Wrong date or revision",
    )
    check(row["complete"] is True and type(row["step"]) is int, "Incomplete history")
    state = config(row, model)
    check(names(row["rights"], CATALOG, allow_empty=True) == model[state], "Effective access drift")
    return state


def _compare(prior, fresh, proof, model):
    keys(proof, "schema approval history current")
    check(proof["schema"] == "accessrisk.handoff.v1", "Wrong schema")
    approval = proof["approval"]
    keys(approval, "id erp board department job confirmed revision on route tickets")
    check(approval["confirmed"] is True and type(approval["revision"]) is int, "Unconfirmed plan")
    key = identifier(approval["id"])
    old_report = forecast(prior, model)
    new_report = forecast(fresh, model)
    worker = person(prior, key)
    now = person(fresh, key)
    old = person({"people": old_report["cases"]}, key)["points"][0]
    current = person({"people": new_report["cases"]}, key)["points"][0]
    check(
        old["status"] == "plan"
        and approval["revision"] == worker["revision"]
        and approval["on"] == prior["as_of"],
        "No approved recommendation",
    )
    check(
        all(approval[k] == worker[k] for k in ("erp", "board", "department", "job")),
        "Different approval subject",
    )
    attested = sequence(approval["tickets"], 16)
    # The host still authenticates both documents. Bind every active or future
    # purpose explicitly so an approval cannot be joined on a route alone.
    for row in attested:
        keys(row, "id owner task start end approved")
        check(row["approved"] is True, "Unapproved ticket")
        identifier(row["id"])
    check(
        sorted(attested, key=lambda t: t["id"]) == sorted(worker["tickets"], key=lambda t: t["id"]),
        "Different approval purpose",
    )
    route = [old["before"], *old["steps"]]
    # Acknowledging the task alone does not acknowledge a different sequence of grants.
    cfg = sequence(approval["route"], len(route), len(route))
    for signed, point in zip(cfg, route, strict=True):
        sequence(signed, 4, 4)
        check(type(signed[-1]) is int and signed == point["state"], "Unapproved route")
    if (worker["erp"], worker["board"]) != (now["erp"], now["board"]):
        return Decision("hold", "账号归属已变化，先重新确认两套身份。")
    if day(fresh["as_of"]) != day(prior["as_of"]):
        return Decision("stale", "已跨过审批日。按新的有效工单重新生成方案。")
    if not now["complete"] or now["confirmed_on"] != fresh["as_of"]:
        return Decision("hold", "当前工单或权限证据不完整，不能续用旧安排。")
    if (
        now["revision"] != worker["revision"]
        or {t["id"]: t for t in worker["tickets"]} != {t["id"]: t for t in now["tickets"]}
        or policy(prior, worker) != policy(fresh, now)
    ):
        return Decision("stale", "岗位、工单或清单版本已变化。废止旧步骤，按最新任务重新送审。")
    history = sequence(proof["history"], len(route) - 1, 0)
    done = len(history)
    for index, past in enumerate(history, 1):
        state = read_observation(past, worker, prior["as_of"], model)
        check(
            past["step"] == index and list(state) == route[index]["state"],
            "Skipped or mismatched acknowledgement",
        )
    observed = read_observation(proof["current"], now, fresh["as_of"], model)
    check(
        proof["current"]["step"] == done and observed == config(now, model),
        "Readback differs from the roster",
    )
    expected = tuple(route[done]["state"])
    if observed != expected:
        if model[observed] == model[expected]:
            return Decision("stale", "能做的事相同，授权来源却已改变。按新的来源重新送审。")
        return Decision("stale", "现场配置与最后确认的步骤不符。重新采集权限并核对已执行项。")
    subject = {
        **{k: now[k] for k in ("id", "erp", "board", "revision", "department", "job")},
        "on": fresh["as_of"],
    }
    if done == len(route) - 1:
        check(current["status"] == "match", "Target no longer meets the ticket")
        return Decision(
            "complete", "所有步骤和最终权限均已核对，勿重复提交。", done, subject=subject
        )
    if [s["state"] for s in current["steps"]] != [s["state"] for s in route[done + 1 :]]:
        return Decision("stale", "重算的剩余步骤与原审批不一致。重新送审。")
    following = current["steps"][0]
    target = {k: following[k] for k in ("system", "state", "config", "rights")}
    if done:
        return Decision(
            "partial",
            f"已核对前 {done} 步，保留已确认的结果。只复核剩余步骤。",
            done,
            following["change"],
            subject,
            target,
        )
    return Decision(
        "ready",
        "本次核对与原审批一致。实际提交前仍须再次确认。",
        0,
        following["change"],
        subject,
        target,
    )


def recheck(prior, fresh, proof, model):
    """Return at most one suggested next action after validating every preceding receipt."""
    try:
        return _compare(prior, fresh, proof, model)
    except RosterError:
        return Decision("hold", "审批记录、身份或连续回读证据缺失或不一致，停止后续步骤。")
