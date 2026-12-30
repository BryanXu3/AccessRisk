"""Finite, offline plan search over reviewed capability catalogs. No provisioning client."""

from collections import Counter
from datetime import date
from heapq import heappop, heappush
from itertools import pairwise, product

SOURCES = ("east", "south", "east_edit", "south_edit", "direct")
REGIONS = {"A": "华东", "B": "华南"}
NAMES = ("华东查看团队", "华南查看团队", "华东编辑团队", "华南编辑团队", "华南个人直授")
SALES = {"none": "无销售组", "own": "个人销售", "all": "全部报价"}
FINANCE = {"none": "", "invoice": "开票", "readonly": "财务只读"}
COMPANY = {"A": "华东", "AB": "华东和华南"}
LABELS = {
    "self": "本人报价",
    "pool": "待分配报价",
    "peer": "同事报价",
    "view": "查看看板",
    "edit": "编辑看板",
}
CATALOG = {
    z + "." + k: v + " · " + label for z, v in REGIONS.items() for k, label in LABELS.items()
}


def ordered(items):
    return [k for k in CATALOG if k in items]


def sources(mask):
    return [s for i, s in enumerate(SOURCES) if mask & (1 << i)]


def conflicts(rights):
    return [
        name + "同事报价与看板编辑须由不同人承担"
        for z, name in REGIONS.items()
        if {z + ".peer", z + ".edit"} <= rights
    ]


def describe(state, rights):
    sales, finance, company, mask = state
    groups = "、".join(filter(None, [SALES[sales], FINANCE[finance]]))
    return {
        "state": list(state),
        "config": {
            "odoo": groups + " · " + COMPANY[company],
            "grafana": "、".join(NAMES[i] for i in range(5) if mask & (1 << i)) or "无看板授权",
        },
        "rights": ordered(rights),
        "conflicts": conflicts(rights),
        "verified": False,
    }


def action(prev, nxt):
    if prev[0] != nxt[0]:
        return "Odoo", "销售组改为" + SALES[nxt[0]]
    if prev[1] != nxt[1]:
        return "Odoo", "移除" + FINANCE[prev[1]] + "组"
    if prev[2] != nxt[2]:
        return "Odoo", "公司范围改为" + COMPANY[nxt[2]]
    delta = prev[3] ^ nxt[3]
    verb = "加入" if nxt[3] & delta else ("移除" if delta == 16 else "退出")
    return "Grafana", verb + NAMES[delta.bit_length() - 1]


def adjacent(state, release_finance):
    sales, finance, scope, mask = state
    for value in SALES:
        if value != sales:
            yield value, finance, scope, mask
    if release_finance and finance != "none":
        yield sales, "none", scope, mask
    yield sales, finance, ("A" if scope == "AB" else "AB"), mask
    for i in range(len(SOURCES)):
        if i < 4 or mask & 16:
            yield sales, finance, scope, mask ^ (1 << i)


def strength(state):
    s, f, c, m = state
    return int(s != "none") + int(f != "none") + int(c == "AB") + m.bit_count()


def search(model, start, required, allowed, release_finance=False, *, keep_company=False):
    """Keep every acquired requirement and shrink excess & conflicts monotonically."""
    scores = {start: (0, 0, 0, 0)}
    previous = {start: None}
    queue = [(scores[start], start)]
    best = None
    while queue:
        score, here = heappop(queue)
        if scores[here] != score:
            continue
        now = model[here]
        alerts = set(conflicts(now))
        if required <= now <= allowed and not alerts:
            candidate = (len(now - required), strength(here), score, here)
            if best is None or candidate < best:
                best = candidate
        for nxt in adjacent(here, release_finance):
            if keep_company and nxt[2] != start[2]:
                continue
            new = model[nxt]
            if not (required & now <= new and new - allowed <= now - allowed):
                continue
            risks = set(conflicts(new))
            if not risks <= alerts:
                continue
            cost = (
                score[0] + 1,
                score[1] + len(risks),
                score[2] + len(new - allowed),
                score[3] + len(required - new),
            )
            if nxt not in scores or cost < scores[nxt]:
                scores[nxt] = cost
                previous[nxt] = here
                heappush(queue, (cost, nxt))
    if best is None:
        return None
    route = []
    end = best[-1]
    while end is not None:
        route.append(end)
        end = previous[end]
    return route[::-1]


def build_model(orders, boards):
    if set(orders) != set(product(SALES, FINANCE, COMPANY)) or set(boards) != set(range(32)):
        raise ValueError("Incomplete catalog")
    for family, keys in ((orders, {"peer", "pool", "self"}), (boards, {"view", "edit"})):
        permitted = {k for k in CATALOG if k.split(".")[1] in keys}
        if any(not isinstance(r, (set, frozenset)) or not r <= permitted for r in family.values()):
            raise ValueError("Unknown capability")
    return {(*s, m): frozenset(o | b) for s, o in orders.items() for m, b in boards.items()}


def demand(condition, why):
    if not condition:
        raise ValueError(why)


def text(value):
    return isinstance(value, str) and bool(value.strip()) and value.strip() == value


def review(manifest, model):
    """HR and current grants must be a complete as-of snapshot. Ambiguous joins never plan."""
    as_of = date.fromisoformat(manifest["as_of"])
    rows = manifest["people"]
    demand(
        isinstance(rows, list) and rows and all(isinstance(r, dict) for r in rows), "Invalid roster"
    )
    unique = {
        k: Counter(r[k].strip().casefold() for r in rows if isinstance(r.get(k), str))
        for k in ("id", "erp", "board")
    }
    results = []
    for row in rows:
        item = {k: row.get(k) for k in ("id", "title", "department", "job", "erp", "board")}
        item.update(status="hold", tasks=[], required=[], allowed=[], before=None, steps=[])
        results.append(item)
        try:
            for k in unique:
                demand(
                    text(row.get(k)) and unique[k][row[k].casefold()] == 1,
                    "身份缺失或重复，请先核对员工与两个系统的唯一账号映射。",
                )
            demand(row.get("confirmed_on") == manifest["as_of"], "快照过期，需重新确认当前授权。")
            (policy,) = [
                j
                for j in manifest["jobs"]
                if j["department"] == row["department"] and j["job"] == row["job"]
            ]
            demand(
                text(row["department"])
                and text(row["job"])
                and isinstance(policy["eligible"], list)
                and isinstance(policy["ceiling"], list),
                "岗位数据不完整。",
            )
            ticket = row["ticket"]
            demand(
                ticket["owner"] == row["id"]
                and ticket["approved"] is True
                and date.fromisoformat(ticket["from"])
                <= as_of
                < date.fromisoformat(ticket["until"]),
                "业务单未批准、归属不符或超出有效期，先复核。",
            )
            tasks = ticket["tasks"]
            demand(
                isinstance(tasks, list)
                and tasks
                and ("职责交回" not in tasks or tasks == ["职责交回"])
                and len(tasks) == len(set(tasks))
                and all(text(t) and t in policy["eligible"] for t in tasks),
                "任务缺失、重复或超出岗位范围。",
            )
            required = set()
            for task in tasks:
                need = manifest["tasks"][task]
                demand(
                    isinstance(need, list)
                    and (bool(need) == (task != "职责交回"))
                    and set(need) <= CATALOG.keys(),
                    "任务清单不完整。",
                )
                required.update(need)
            allowed = set(policy["ceiling"])
            demand(required <= allowed <= CATALOG.keys(), "任务超出本岗位授权上限，需复核业务单。")
            given = row["grafana"]
            demand(
                isinstance(given, list)
                and len(given) == len(set(given))
                and set(given) <= set(SOURCES),
                "看板授权来源不完整。",
            )
            mask = sum(1 << SOURCES.index(g) for g in given)
            demand(
                isinstance(row["odoo"], list)
                and len(row["odoo"]) == 3
                and all(text(v) for v in row["odoo"]),
                "Odoo 配置格式错误。",
            )
            start = (*row["odoo"], mask)
            demand(start in model, "Odoo 配置未校准。")
            item.update(
                tasks=tasks,
                required=ordered(required),
                allowed=ordered(allowed),
                before=describe(start, model[start]),
            )
            finance = tasks == ["职责交回"] and policy.get("release_finance") is True
            route = search(model, start, required, allowed, finance)
            if not route:
                why = "当前角色无法满足任务且不越过岗位上限。请拆分角色或重新审批。"
                if conflicts(required):
                    why = "任务本身要求同时查看同区同事报价和编辑看板。请将两项职责分派给不同员工。"
                elif "A.self" in required and "A.pool" not in allowed:
                    why = (
                        "个人销售仍能读待分配报价。现有角色无法只保留本人报价，需要更细的记录规则。"
                    )
                item.update(status="blocked", reason=why)
                continue
            for prev, nxt in pairwise(route):
                system, change = action(prev, nxt)
                item["steps"].append(dict(describe(nxt, model[nxt]), system=system, change=change))
            if len(route) == 1:
                item.update(
                    status="match", reason="已满足任务，在当前可调整的授权中没有更小的可达方案。"
                )
            else:
                reason = "逐步保留已满足的任务，优先减少非必需权限，再减少授权来源与变更次数。"
                if model[start] == model[route[-1]]:
                    reason = "有效访问不变。清理重复的授权路径，避免以后只撤一条仍能访问。"
                elif finance and start[:2] == ("own", "invoice") and route[1][1] == "none":
                    reason = "先撤财务组。先撤个人销售会短暂放开同事报价。"
                elif (
                    "A.peer" in required
                    and "A.peer" not in model[start]
                    and {"A.view", "A.edit"} <= model[start]
                    and "A.view" in required
                ):
                    reason = (
                        "保留查看并撤下编辑后，再核对同事报价。先扩大报价范围会让两项职责重叠。"
                    )
                elif {"south", "direct"} <= set(given) and "B.view" not in allowed:
                    reason = "华南查看来自团队和个人直授。两条路径都撤完，旧看板才会消失。"
                item.update(status="plan", reason=reason)
        except (TypeError, KeyError, ValueError) as exc:
            msg = (
                str(exc)
                if isinstance(exc, ValueError) and str(exc).endswith("。")
                else "岗位、业务单或权限快照缺失或不唯一，无法生成方案。"
            )
            item.update(reason=msg, before=None, steps=[])
    return results
