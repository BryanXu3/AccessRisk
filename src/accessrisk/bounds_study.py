"""Redacted replay of a fixed set of one-read interventions against sealed V3 inputs."""

from copy import deepcopy
from pathlib import Path

from .authorization_bounds import alignment_bounds
from .review_evidence import verified_inputs
from .v3_alignment import build_report

CASE_ID = "finance-drift"
SCENARIOS = {
    "native": (
        "原始退组",
        "读取前 507 ms 退组，读取后 720 ms 再次入组。两条记录到补证时才可见。",
        "恢复发生在窗口之外。初看缺水位，补证后可以排除全部授权路径。",
    ),
    "other-user": (
        "旁人入组",
        "另一名员工在读取前 60 ms 加入同一组。",
        "租户级规则遇到变更就暂缓。沿读取者的候选路径筛选，已经可以排除这次变更。",
    ),
    "dormant": (
        "失效的组关系",
        "维持原始退组，再于读取前 60 ms 撤销该组的角色。",
        "历史图仍记得入组关系。整个窗口内员工都已离组，角色是否撤销不再影响这次读取。",
    ),
    "alternate": (
        "有效直授仍在",
        "将退组移至读取前 60 ms，同时保留读取前 1 秒生效的直授角色。",
        "退组能改变组路径。员工通过直授角色仍能稳定到达资产。",
    ),
    "redundant": (
        "反复授予同一角色",
        "在读取前 1 秒直接授予角色，读取同刻再次授予同一角色。",
        "同一关系重复写入生效状态，先后顺序不会改变已有授权。",
    ),
    "boundary": (
        "撤权恰在窗口端点",
        "把原始退组移到读取前 150 ms，正好在窗口左端点。",
        "读取与退组可以同刻。两个先后顺序都成立，无法确定读取时能否经组访问。",
    ),
    "nested": (
        "嵌套组临时获权",
        "另加两层组关系，最内层组在读取前 60 ms 取得角色。",
        "上界图能经两层组到达资产，读取也可能早于授予，仍须保留未知。",
    ),
    "tie": (
        "同刻增删冲突",
        "读取前 200 ms 同时记录直接授予和撤销同一角色。",
        "冲突早于窗口，最后一次写入仍有两种可能。证据编号无法证明先后。",
    ),
    "handoff": (
        "两条路径交接",
        "读取前 60 ms 开始直授，读取后 60 ms 才退组。",
        "没有一条路径贯穿全窗。若两次变更共用时钟，直授一定先接上，每种先后都有授权。",
    ),
    "disjoint": (
        "前后错开的两段",
        "在原始退组后，组角色于读取前 60 ms 撤销，员工于读取后 60 ms 重新入组。",
        "把两段边合起来看似连通。若两次变更共用时钟，没有一个时刻能同时走通两段。",
    ),
    "catalog": (
        "目录许可已撤销",
        "读取前 60 ms 直接授予角色，受信任的目录在读取前 20 ms 已撤销该角色对资产的许可。",
        "目录沿用数据库时间。即使员工已获角色，读取时角色也没有这项资产许可。",
    ),
    "coverage": (
        "覆盖差一毫秒",
        "只把补证后的成员关系水位降至读取后 149 ms，未加入其他变更。",
        "V3 没看到临近变更时只要求覆盖读取。新方法始终要求覆盖完整窗口，不能排除缺失的最后 1 ms。",
    ),
    "receipt": (
        "缺少应用回执",
        "只移除这次读取的应用回执，保留数据库审计、权限探针与 IAM 记录。",
        "即使可以确定没有 IAM 路径，缺少一致的读取结果也不能确认权限漂移。",
    ),
}


def _observation(postgres):
    return next(case for case in postgres["cases"] if case["id"] == CASE_ID)


def _variant(postgres, iam, name):
    pg, auth = deepcopy((postgres, iam))
    case = _observation(pg)
    read, user = case["occurred_ms"], case["subject"]
    edges = auth["edges"]
    role_edge = next(row for row in edges if row["source"] == "assigned")
    group, role = role_edge["src"], role_edge["dst"]

    def put(source, src, dst, offset, operation="add"):
        edges.append(
            {
                "id": f"study-{len(edges)}",
                "tenant": auth["tenant"],
                "source": source,
                "src": src,
                "dst": dst,
                "operation": operation,
                "event_ms": read + offset,
                "seen_ms": max(
                    item["seen_ms"] for item in auth["coverage"] if item["source"] == source
                ),
            }
        )

    if name in {"alternate", "boundary", "handoff"}:
        withdraw = next(row for row in edges if row["operation"] == "remove")
        withdraw["event_ms"] = read + {"alternate": -60, "boundary": -150, "handoff": 60}[name]
        auth["native_refs"] = [
            row for row in auth["native_refs"] if row["edge_id"] != withdraw["id"]
        ]
    if name == "other-user":
        put("membership", "user:other", group, -60)
    elif name == "dormant":
        put("assigned", group, role, -60, "remove")
    elif name in {"alternate", "redundant"}:
        put("assigned", user, role, -1000)
        if name == "redundant":
            put("assigned", user, role, 0)
    elif name == "nested":
        put("membership", user, "group:outer", -1200)
        put("membership", "group:outer", "group:inner", -1100)
        put("assigned", "group:inner", role, -60)
    elif name == "tie":
        put("assigned", user, role, -200)
        put("assigned", user, role, -200, "remove")
    elif name == "handoff":
        put("assigned", user, role, -60)
    elif name == "disjoint":
        put("assigned", group, role, -60, "remove")
        put("membership", user, group, 60)
    elif name == "catalog":
        put("assigned", user, role, -60)
        put("permits", role, case["asset"], -20, "remove")
    elif name == "coverage":
        for row in auth["coverage"]:
            if row["source"] == "membership" and row["seen_ms"] > auth["initial_known_ms"]:
                row["through_ms"] = read + auth["clock_uncertainty_ms"] - 1
    elif name == "receipt":
        case["receipt_ref"] = None
        case["details"].update(receipt_finished_ms=None, receipt_sqlstate=None)
    elif name not in {"boundary", "native"}:
        raise ValueError("Unknown study variant.")
    return pg, auth


def _baselines(postgres, iam, labels, scope):
    # V3 requires a scoring set. The unchanged first read is the only entry in it.
    report = build_report(postgres, iam, {"baseline-1": labels["baseline-1"]}, clock_scope=scope)
    return _observation(report)["revisions"]


def _study_case(postgres, iam, labels, name, uncertainty_ms):
    title, change, lesson = SCENARIOS[name]
    pg, auth = _variant(postgres, iam, name)
    auth["clock_uncertainty_ms"] = uncertainty_ms
    tenant, path = (_baselines(pg, auth, labels, scope) for scope in ("tenant", "path"))
    row = {
        "id": name,
        "origin": "原生归档" if name == "native" else "受控改写",
        "title": title,
        "change": change,
        "lesson": lesson,
        "band_ms": uncertainty_ms,
    }
    for stage, base, candidate in zip(("early", "late"), tenant, path, strict=True):
        result = alignment_bounds(
            _observation(pg), auth, known_ms=base["known_ms"], shared_clock=True
        )
        scope = candidate["clock_scope"]
        result["iam"] = result.pop("authorization")
        row[stage] = {
            "tenant": base["classification"],
            "path": candidate["classification"],
            "nearby": scope["nearby"],
            "relevant": scope["relevant"],
            **result,
        }
    if uncertainty_ms != iam["clock_uncertainty_ms"]:
        if name == "native":
            row["origin"] = "容差改写"
        elif name == "boundary":
            row.update(title="读取前 150 ms 退组", change="把原始退组移到读取前 150 ms。")
        elif name == "coverage":
            row["title"] = "成员水位到 +149 ms"
        final = row["late"]
        row["lesson"] = final["explanation"]
        if final["bounds"] != final["exact"]:
            row["lesson"] += (
                "在共同时钟下，每个切点都有路径，路径本身可以不同。"
                if final["exact_iam"] == "allowed"
                else "在共同时钟下，没有一个切点能同时走通这些边。"
            )
    return row


def finance_study(postgres, iam, labels):
    return [
        _study_case(postgres, iam, labels, name, iam["clock_uncertainty_ms"]) for name in SCENARIOS
    ]


def coverage_study(postgres, iam, labels):
    """Intervene on one latest watermark at a time, holding the read and other sources fixed."""
    read = _observation(postgres)["occurred_ms"]
    band = iam["clock_uncertainty_ms"]
    sources = ("membership", "assigned", "permits")
    rows = []
    for name in ("native", "other-user"):
        for level in (-1, 0, band - 1, band, "conflict"):
            counts = dict.fromkeys(("tenant", "path", "bounds", "exact"), 0)
            for source in sources:
                auth = deepcopy(iam)
                latest = max(
                    (row for row in auth["coverage"] if row["source"] == source),
                    key=lambda row: row["seen_ms"],
                )
                if level == "conflict":
                    auth["coverage"].append(latest | {"id": "tie", "through_ms": read + band - 1})
                else:
                    latest["through_ms"] = read + level
                late = _study_case(postgres, auth, labels, name, band)["late"]
                for key in counts:
                    counts[key] += int(late[key] != "alignment_unknown")
            rows.append({"id": name, "level": level, **counts})
    return {"sources": list(sources), "conditions": len(rows) * len(sources), "rows": rows}


def snapshot_case(case_id: str, *, root: Path, uncertainty_ms: int = 150) -> dict:
    """The caller selects a fixed project root. No evidence or paths come from the request."""
    if not isinstance(case_id, str) or case_id not in SCENARIOS:
        raise ValueError("Unknown study variant.")
    if type(uncertainty_ms) is not int or not 0 <= uncertainty_ms <= 1000:
        raise ValueError("Choose an integer uncertainty from 0 to 1000 ms.")
    postgres, iam, labels, _ = verified_inputs(root)
    return _study_case(postgres, iam, labels, case_id, uncertainty_ms)
