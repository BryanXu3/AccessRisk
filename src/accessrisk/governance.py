"""Evidence-first review of synthetic entitlement changes. This module never provisions access."""

from __future__ import annotations

from .enterprise_catalog import build_catalog, trace_field
from .enterprise_fixture import CONFLICTS, DUTIES, REGIONS, day, defaults
from .enterprise_iam import Atoms, approved, areas, atoms, digest, directory, peers, permission_rows
from .grant_schedule import conflicts as _conflicts
from .grant_schedule import schedule
from .least_privilege import solve
from .projection_contracts import revision as policy_revision

SCHEMA = "governance-lab/2"
PARAMS = ("mode", "subject", "roles", "scope", "days", "remove")
SCOPES = ("home", "all", *REGIONS)
DECISIONS = {
    "departed": (
        "核查离职残留",
        "stop",
        "停止新授权。由人事确认离职生效时间，逐系统核销残留，复查组与会话。",
    ),
    "unknown": (
        "补齐数据证据",
        "stop",
        "有字段尚未定级或保护措施未通过核验。由数据负责人确认实际投影后重算。",
    ),
    "protection": (
        "字段保护条件已变化",
        "stop",
        "功能或字段的来源、处理方式或保护等级偏离了已确认的要求。先核实实际输出并修复或重审政策，再复算授权。",
    ),
    "sod": (
        "职责冲突",
        "stop",
        "同一地区的付款发起与复核不能由一人兼任。先安排独立复核人，再评估任务。",
    ),
    "existing": (
        "先处理存量超配",
        "stop",
        "现有授权已超出当前职责。先核对旧组和原岗位，再审新增部分。",
    ),
    "no_fit": (
        "需要拆分角色",
        "stop",
        "当前目录没有合规组合能完成任务。请系统负责人拆分功能或提供受控的单次操作。",
    ),
    "narrow": (
        "建议缩小申请",
        "warn",
        "可用更小的授权满足工作。退回原申请，按下方范围与到期日重新提交。",
    ),
    "realign": (
        "申请范围与任务不符",
        "warn",
        "申请范围越界或期限过长，且部分必需权限缺失或会提前到期。请退回原申请，按任务重选角色、区域和期限，不要直接叠加权限。",
    ),
    "missing": ("申请未覆盖任务", "warn", "部分必需的操作、字段、区域或有效期有缺口。补足后重审。"),
    "substitute": (
        "换角色后再审",
        "warn",
        "保留申请再补足必需权限会让同一人兼任付款发起与复核。退回原单，按任务改选角色，不能在原申请上叠加。",
    ),
    "mixed_gap": (
        "保留必要路径并补查原缺口",
        "warn",
        "原有授权未覆盖完整任务，试撤还会缩短部分必需权限的可用期。先保留必要来源，核对先前缺口与替代方案。",
    ),
    "check_term": (
        "核对任务结束后的授权",
        "warn",
        "任务期内已有路径覆盖，部分相同权限会延续到任务结束后。先核对其他工单、例外和独立批准期限，再决定保留哪条来源。",
    ),
    "covered": ("现有权限已足够", "ok", "现有路径覆盖整个任务期。记录已有来源，暂不增加其他权限。"),
    "excess": (
        "拒绝扩大权限",
        "stop",
        "现有授权已能完成整个任务。拒绝附带的越界权限或超期申请，保留必要的原有路径。",
    ),
    "sensitive": (
        "需独立加审",
        "warn",
        "范围符合当前任务，但涉及高敏原文或下载。主管与数据负责人须分别确认用途和期限。",
    ),
    "ready": ("可提交复核", "ok", "在已登记的角色中未发现更小的可行授权。仍需按审批链独立复核。"),
    "stage": (
        "建议分期开通",
        "warn",
        "现有来源能覆盖部分区域或时段。按各自的缺口分开申请，到生效时重新核对岗位与授权。",
    ),
    "handover": (
        "交接时不可兼任",
        "stop",
        "先加后撤会让同一人短暂兼任互斥职责。安排独立人员接手，核实旧权限失效后再补新角色。",
    ),
    "renew": (
        "建议到期衔接",
        "warn",
        "当前可用，任务结束前将出现空档。按建议生效日衔接，避免重复开放。",
    ),
    "redundant": (
        "可合并重复路径",
        "ok",
        "移除所选来源后，其他路径仍覆盖任务。确认路径有效期与组影响后再处理。",
    ),
    "move": (
        "核对旧岗权限",
        "stop",
        "调岗后仍有权限超出新职责。先确认人事变更单，逐项复查部门、岗位和区域并保留新岗必需项。",
    ),
    "partial": (
        "仍有超配路径",
        "stop",
        "仅处理选中来源不能消除越界能力。检查剩余的组、角色和区域。",
    ),
    "investigate": (
        "先核对操作时的职责",
        "stop",
        "近期操作超出当前职责范围。请按当时的岗位、工单与例外批准核对，保留审计记录。",
    ),
    "logs": (
        "需要补采日志",
        "warn",
        "观察窗缺失，不能按闲置判定。可以独立审查超配，补齐证据后再决定。",
    ),
    "prior_gap": (
        "原有任务缺口",
        "warn",
        "撤后没有新增或提前的必需权限缺口。请单独补齐原有任务缺口，再核实选中来源的必要性。",
    ),
    "replace": (
        "先替换再收窄",
        "warn",
        "当前角色同时带有必需和多余权限。先验证更小的替代方案，再复核旧路径。",
    ),
    "remove": (
        "可提请移除超配",
        "warn",
        "模拟移除后仍满足工作。核对其他依赖和审批记录，再执行变更并复查。",
    ),
    "seasonal": (
        "保留周期性复核",
        "ok",
        "排班与业务周期支持低频使用。核实下次值守时间和替补人，到期前再复查。",
    ),
    "dormant": (
        "提请闲置复核",
        "warn",
        "观察窗内未见成功使用，但岗位仍需要。主管应确认改为临时申请还是继续保留。",
    ),
    "optional": (
        "可精简非必需权限",
        "ok",
        "选定来源含政策允许但本次任务不要求的权限，移除后没有缺口。请主管确认是否另有用途。",
    ),
    "keep": (
        "保留必要能力",
        "ok",
        "直接撤掉当前来源会影响业务。先确认任务或替代路径，不能只看上次登录日期。",
    ),
    "limit": ("转人工分析", "warn", "输入超过精确求解范围，不输出最优结论。"),
}


def validate(company: dict, args: dict) -> dict:
    if type(args) is not dict or args.keys() != set(PARAMS):
        raise ValueError("Expected a complete simulation selection")
    if (
        type(args["subject"]) is not str
        or args["subject"] not in company["people"]
        or args["mode"] not in ("request", "inventory")
        or args["scope"] not in SCOPES
        or type(args["days"]) is not int
    ):
        raise ValueError("Unknown subject or simulation type")
    employee = company["people"][args["subject"]]
    active = {g["id"] for g in employee["grants"] if g["active"]}
    for key, known in (("roles", company["roles"]), ("remove", active)):
        selected = args[key]
        if (
            type(selected) is not list
            or len(selected) > 4
            or any(type(key) is not str or key not in known for key in selected)
            or len(set(selected)) != len(selected)
        ):
            raise ValueError("Choose up to four distinct roles or current grant sources")
    if args["mode"] == "request":
        if not args["roles"] or args["remove"] or not 1 <= args["days"] <= 365:
            raise ValueError("A role and a duration between 1 and 365 days are required")
    elif args["days"] != 0 or args["roles"] or args["scope"] != "home" or not args["remove"]:
        raise ValueError("Choose existing sources only")
    return {**args, "roles": sorted(args["roles"]), "remove": sorted(args["remove"])}


def _source_rights(person: dict, company: dict) -> dict:
    return {
        g["id"]: atoms(company["actions"], company["roles"][g["role"]]["effective"], g["areas"])
        for g in person["grants"]
        if g["active"]
    }


def _rights_at(sources: dict, employee: dict, until: int, excluded: set) -> Atoms:
    return set().union(
        *(
            sources[g["id"]]
            for g in employee["grants"]
            if g["active"] and g["end"] >= until and g["id"] not in excluded
        )
    )


def _candidate(company: dict, roles: list, scope: list) -> Atoms:
    return set().union(
        *(atoms(company["actions"], company["roles"][role]["effective"], scope) for role in roles)
    )


def _removal(required: Atoms, sources: dict, employee: dict, remove: set, horizon: int) -> dict:
    """All effective paths have already started. Compare their last covered day per atom."""
    before = {right: 0 for right in required}
    after = before.copy()
    for grant in employee["grants"]:
        if not grant["active"]:
            continue
        key = grant["id"]
        end = min(horizon, grant["end"])
        for right in required.intersection(sources[key]):
            before[right] = max(before[right], end)
            if key not in remove:
                after[right] = max(after[right], end)
    groups = {}
    for right in required:
        if before[right] > after[right]:
            action, field, area = right
            key = (action, area, before[right], after[right])
            groups.setdefault(key, []).append(field)
    usage = {(row["action"], row["region"]): row["usage"] for row in employee["effective"]}
    return {
        "prior_missing": sum(end < horizon for end in before.values()),
        "shortened": sum(len(fields) for fields in groups.values()),
        "all_idle": bool(groups) and all(usage.get(k[:2]) == "dormant" for k in groups),
        "intervals": [
            {"action": a, "region": r, "fields": sorted(fields), "before": b, "after": e}
            for (a, r, b, e), fields in sorted(groups.items())
        ],
    }


def _term(selected: Atoms, sources: dict, employee: dict, remove: set, horizon: int) -> dict:
    """Count existing coverage beyond this task, retaining all paths but charging each day once."""

    def coverage(exclude: set) -> dict:
        latest = {}
        paths = []
        for grant in employee["grants"]:
            key = grant["id"]
            if not grant["active"] or key in exclude or grant["end"] <= horizon:
                continue
            overlap = sources[key] & selected
            if not overlap:
                continue
            extra = grant["end"] - horizon
            paths.append({"grant": key, "items": len(overlap), "extra_days": extra})
            for atom in overlap:
                latest[atom] = max(latest.get(atom, 0), extra)
        return {
            "items": len(latest),
            "item_days": sum(latest.values()),
            "extra_days": max(latest.values(), default=0),
            "paths": sorted(paths, key=lambda p: p["grant"]),
        }

    return {"before": coverage(set()), "retained": coverage(remove)}


def _proposal(
    person: dict,
    company: dict,
    carry: Atoms,
    current: Atoms,
    required: Atoms,
    allowed: Atoms,
    removed: set,
) -> dict:
    duty = DUTIES[person["duty"]]
    region = "all" if duty["nationwide"] else "home"
    gaps = {area for _, _, area in required - carry}
    if duty["nationwide"] and len(gaps) == 1:
        region = next(iter(gaps))
    scope = areas(person, region)
    options = {
        key: _candidate(company, [key], scope)
        for key, role in company["roles"].items()
        if role["complete"] and not any(company["protection"][code] for code in role["effective"])
    }
    # Exclude single candidates that would collide with any existing short-lived right,
    # even when that right will have expired by the end of the proposed term.
    options = {key: rights for key, rights in options.items() if not _conflicts(current | rights)}
    result = solve(
        required=required, allowed=allowed, held=carry, candidates=options, conflicts=CONFLICTS
    )
    # Candidate legality must also hold during the overlap with short-lived assignments.
    # Every current assignment starts on/before today; later snapshots are strict subsets.
    if current - allowed or _conflicts(current) or _conflicts(current | required):
        result = {
            **result,
            "status": "existing_violation",
            "reason": "overlap_violation",
            "plans": [],
        }
    if result["status"] == "optimal":
        remaining = [g for g in person["grants"] if g["active"] and g["id"] not in removed]
        sources = _source_rights(person, company)
        earliest = {
            right: max((g["end"] for g in remaining if right in sources[g["id"]]), default=0)
            for right in required - carry
        }
        for plan in result["plans"]:
            additions = _candidate(company, plan["roles"], scope)
            # Restrict the joint award to the first missing day. Partial staggered starts
            # per role are listed separately. These are proposals, never scheduled jobs.
            if _conflicts(current | additions) or (current | additions) - allowed:
                raise ValueError("An overlap requires an explicit human review")
            starts = {}
            for role in plan["roles"]:
                right = options[role] & (required - carry)
                starts[role] = min((earliest[k] for k in right), default=0)
            first = min(starts.values(), default=0)
            plan.update(
                scope=region,
                areas=scope,
                start=day(first),
                until=day(duty["days"]),
                days=duty["days"] - first,
                delayed=first,
                starts={k: day(n) for k, n in starts.items()},
                permissions=permission_rows(additions),
            )
    return result


def _assess_request(facts: dict) -> str:
    if facts["left"]:
        return "departed"
    if facts["unknown"]:
        return "unknown"
    if facts["protection_breaches"]:
        return "protection"
    if facts["conflicts"] or facts["goal_conflict"]:
        return "sod"
    if facts["outside_before"]:
        return "existing"
    if facts["solution"]["status"] == "limit":
        return "limit"
    if not facts["solution"]["plans"]:
        return "no_fit"
    plan = facts["solution"]["plans"][0]
    if not plan["roles"]:
        if facts["outside_after"] or facts["too_long"]:
            return "excess"
        return "check_term" if facts["term"]["retained"]["items"] else "covered"
    if facts["outside_after"] or facts["too_long"]:
        return "realign" if facts["missing"] else "narrow"
    if facts["missing"]:
        return "substitute" if facts["fill_conflict"] else "missing"
    if facts["dominated"] or facts["redundant_grants"]:
        return "narrow"
    if facts["schedule"] and facts["schedule"]["split"]:
        return "stage"
    if plan["delayed"] and not facts["added"]:
        return "renew"
    return "sensitive" if facts["sensitive"] else "ready"


def _assess_inventory(facts: dict) -> str:
    if facts["left"]:
        return "departed"
    if facts["unknown"]:
        return "unknown"
    if facts["protection_breaches"]:
        return "protection"
    if facts["conflicts"] or facts["goal_conflict"]:
        return "sod"
    if facts["moved"] and facts["outside_before"]:
        return "move"
    if facts["outside_after"]:
        return "partial"
    if facts["recent_extra"]:
        return "investigate"
    if facts["schedule"] and facts["schedule"]["overlap"]:
        return "handover"
    if facts["missing"] and not facts["removal"]["shortened"]:
        return "prior_gap"
    if (
        facts["removal"]["prior_missing"]
        and facts["removal"]["shortened"]
        and not facts["outside_before"]
    ):
        return "mixed_gap"
    if facts["incomplete"]:
        return "logs"
    if facts["solution"]["status"] == "limit":
        return "limit"
    if facts["outside_before"]:
        if not facts["missing"]:
            return "remove"
        return "replace" if facts["solution"]["plans"] else "no_fit"
    if not facts["lost"] and not facts["missing"]:
        return "check_term" if facts["term"]["retained"]["items"] else "redundant"
    if not facts["missing"]:
        return "optional"
    if facts["exception"]:
        return "seasonal"
    if facts["removal"]["all_idle"]:
        return "dormant"
    return "keep"


def review(company: dict, params: dict) -> dict:
    args = validate(company, params)
    if company.get("policy_revision") != policy_revision():
        raise ValueError("Rebuild the directory against the current data policy")
    employee = company["people"][args["subject"]]
    duty = DUTIES[employee["duty"]]
    required, allowed = approved(employee)
    horizon = duty["days"]
    inventory = args["mode"] == "inventory"
    remove = set(args["remove"])
    actions = company["actions"]
    scope = areas(employee, args["scope"])
    sources = _source_rights(employee, company)
    before = _rights_at(sources, employee, 1, set())
    retained = _rights_at(sources, employee, 1, remove)
    carry = _rights_at(sources, employee, horizon, remove)
    proposed = _candidate(company, args["roles"], scope)
    selected = set().union(*(sources[k] for k in remove)) if inventory else proposed
    after = retained | proposed
    through = carry if args["days"] < horizon else carry | proposed
    granted = {g["role"] for g in employee["grants"] if g["active"]} | set(args["roles"])
    affected = {code for role_id in granted for code in company["roles"][role_id]["effective"]}
    breaches = [row for k in sorted(affected) for row in company["protection"][k]]
    flags = {
        code for code in affected if not actions[code]["complete"] or not actions[code]["fields"]
    }
    solution = _proposal(employee, company, carry, retained, required, allowed, remove)
    conflicts = _conflicts(before | proposed)
    goal_conflict = _conflicts(retained | required)
    # A replacement can be safe even when extending the requested set would violate separation.
    fill_conflict = (
        []
        if inventory
        else [
            pair
            for pair in _conflicts(after | required)
            if pair not in conflicts and pair not in goal_conflict
        ]
    )
    if employee["status"] == "left" or flags or breaches or conflicts or goal_conflict:
        solution = {"status": "blocked", "reason": "precondition", "plans": []}
    removed_actions = {(a, r) for a, _, r in selected}
    extras = before - allowed
    relevant = [
        row for row in employee["effective"] if (row["action"], row["region"]) in removed_actions
    ]
    redundant = [
        key
        for key in args["roles"]
        if _candidate(company, [key], scope).issubset(
            carry | _candidate(company, [n for n in args["roles"] if n != key], scope)
        )
    ]
    comparison = solution["plans"][0] if solution["plans"] else None
    dominated = bool(
        not inventory
        and comparison
        and required <= through
        and (len(through - required), len(args["roles"]), len(proposed))
        > (
            comparison["extra"],
            comparison["role_count"],
            len(_candidate(company, comparison["roles"], comparison["areas"])),
        )
    )
    groups = {
        "required": required,
        "allowed": allowed,
        "before": before,
        "after": after,
        "requested": proposed,
        "selected": selected,
        "added": proposed - before,
        "outside_before": before - allowed,
        "outside_after": after - allowed,
        "outside_added": (proposed - before) - allowed,
        "lost": before - after,
        "residual": selected & retained,
        "missing": required - through,
        "missing_now": required - after,
        "expiring": (required & after) - through,
        "optional": after & (allowed - required),
    }
    facts = {
        "schedule": schedule(
            comparison,
            horizon=horizon,
            company=company,
            employee=employee,
            sources=sources,
            remove=remove,
            required=required,
            allowed=allowed,
        ),
        "removal": _removal(required, sources, employee, remove, horizon) if inventory else None,
        "left": employee["status"] == "left",
        "moved": employee["status"] == "moved",
        "conflicts": conflicts,
        "goal_conflict": goal_conflict,
        "fill_conflict": fill_conflict,
        "term": _term(selected, sources, employee, remove, horizon),
        "unknown": sorted(flags),
        "protection_breaches": breaches,
        "solution": solution,
        "too_long": args["days"] > horizon,
        "dominated": dominated,
        "sensitive": any(
            actions[c]["level"] >= 4 or actions[c]["external"] for c, _, _ in selected
        ),
        "exception": duty["exception"],
        "redundant_grants": redundant,
        "incomplete": any(r["usage"] == "incomplete" for r in relevant),
        "dormant": any(r["usage"] == "dormant" for r in relevant),
        "recent_extra": any(
            (r["action"], field, r["region"]) in extras
            for r in relevant
            for field in r["recent_fields"]
        ),
    }
    assess = _assess_inventory if inventory else _assess_request
    code = assess({**facts, **groups})
    title, tone, detail = DECISIONS[code]
    summary = {
        "schema": SCHEMA,
        "input": args,
        "decision": {"code": code, "title": title, "tone": tone, "detail": detail},
        "scope": _removed_areas(employee, remove) if inventory else scope,
        "until": day(args["days"]),
        "deadline": day(horizon),
        "facts": facts,
        "counts": {k: len(v) for k, v in groups.items()},
        "sets": {k: permission_rows(v) for k, v in groups.items()},
        "peers": peers(company, employee, selected),
    }
    summary["directory_revision"] = digest(company)
    summary["evidence"] = digest(summary)
    return summary


def _removed_areas(employee: dict, remove: set[str]) -> list[str]:
    """Inventory's input 'home' is a placeholder. Preserve the selected sources' actual areas."""
    covered = {
        region
        for grant in employee["grants"]
        if grant["active"] and grant["id"] in remove
        for region in grant["areas"]
    }
    return [region for region in REGIONS if region in covered]


def field_index(catalog: dict, company: dict) -> dict:
    """Separate possible exposure (grants), observed projection use and path uncertainty."""
    index = {}
    for field in catalog["fields"]:
        trace = trace_field(catalog, field["id"])
        related = set(trace["downstream"]) | {field["id"]}
        holders, events = [], []
        for employee in company["people"].values():
            capabilities = [
                {
                    "action": row["action"],
                    "region": row["region"],
                    "grants": sorted({path["grant"] for path in row["sources"]}),
                    "fields": sorted(related.intersection(row["fields"])),
                }
                for row in employee["effective"]
                if related.intersection(row["fields"])
            ]
            if capabilities:
                holders.append(
                    {
                        "subject": employee["id"],
                        "status": employee["status"],
                        "capabilities": capabilities,
                    }
                )
            for event in employee["audit"]:
                observed = related.intersection(event["fields"])
                if observed and event["result"] == "success":
                    events.append(
                        {
                            "subject": employee["id"],
                            "id": event["id"],
                            "action": event["action"],
                            "date": event["date"],
                            "region": event["region"],
                            "fields": sorted(observed),
                        }
                    )
        index[field["id"]] = {
            **trace,
            "holders": holders,
            "events": sorted(events, key=lambda x: x["date"], reverse=True),
        }
    return index


def dataset() -> tuple[dict, dict]:
    catalog = build_catalog()
    return catalog, directory(catalog)


def snapshot() -> dict:
    catalog, company = dataset()
    cases = {
        k: {"title": v["title"], "report": review(company, v["input"])}
        for k, v in defaults().items()
    }
    return {
        "schema": SCHEMA,
        "synthetic": True,
        "directory_revision": digest(company),
        "catalog": catalog,
        "company": company,
        "cases": cases,
        "fields": field_index(catalog, company),
    }
