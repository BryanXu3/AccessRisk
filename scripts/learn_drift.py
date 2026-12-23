"""Replay the archived finance read through V3 and compare teaching counterfactuals."""

import argparse
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

from accessrisk.review_evidence import verified_inputs
from accessrisk.v3_alignment import build_report

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "results/pilot-v3"
CASE_ID = "finance-drift"

SCENARIOS = {
    "native": ("原始记录", "按原样重放 PostgreSQL 与 IAM 归档，比较两次研判。"),
    "before-revoke": ("读取在撤权之前", "将撤权移到读取之后，保留原有查询、恢复授权和窗口。"),
    "coverage-gap": ("IAM 覆盖不足", "移除恢复后的成员关系覆盖水位，保留已归档的撤权事件。"),
    "no-receipt": ("缺少应用回执", "移除本次请求的应用回执，保留数据库审计和独立权限探针。"),
    "alternate-path": ("仍有替代授权", "增加用户到原角色的直接授予，资产许可沿用原始目录关系。"),
    "clock-uncertain": ("时钟先后不明", "将时钟不确定性扩大到足以覆盖读取与撤权之间的间隔。"),
}
EVIDENCE = {
    "authorization_path": "候选授权边",
    "withdrawal": "撤权记录",
    "coverage": "覆盖水位",
    "audit": "数据库审计",
    "request_receipt": "应用回执",
    "privilege_probe": "权限探针",
}


def teaching_inputs(postgres, iam, scenario):
    postgres, iam = deepcopy((postgres, iam))
    case = next(row for row in postgres["cases"] if row["id"] == CASE_ID)
    read = case["occurred_ms"]
    grant, withdrawal, restore = sorted(
        (row for row in iam["edges"] if row["source"] == "membership"),
        key=lambda row: row["event_ms"],
    )
    if scenario == "before-revoke":
        withdrawal["event_ms"] = read + (restore["event_ms"] - read) // 2
        iam["native_refs"] = [
            row for row in iam["native_refs"] if row["edge_id"] != withdrawal["id"]
        ]
    elif scenario == "coverage-gap":
        iam["coverage"] = [
            row
            for row in iam["coverage"]
            if row["source"] != "membership" or row["seen_ms"] <= iam["initial_known_ms"]
        ]
    elif scenario == "no-receipt":
        case["receipt_ref"] = None
        case["details"]["receipt_finished_ms"] = None
        case["details"]["receipt_sqlstate"] = None
    elif scenario == "alternate-path":
        assigned = next(row for row in iam["edges"] if row["source"] == "assigned")
        iam["edges"].append(assigned | {"id": "teaching-direct-role", "src": grant["src"]})
    elif scenario == "clock-uncertain":
        iam["clock_uncertainty_ms"] = abs(read - withdrawal["event_ms"])

    timeline = {
        "grant_ms": grant["event_ms"] - read,
        "withdrawal_ms": withdrawal["event_ms"] - read,
        "restore_ms": restore["event_ms"] - read,
        "read_ms": 0,
        "clock_uncertainty_ms": iam["clock_uncertainty_ms"],
    }
    return postgres, iam, timeline


def project_revision(revision, read):
    refs = revision["refs"]
    membership = next(
        (
            ref["event_ms"] - read
            for ref in refs
            if ref["kind"] == "coverage" and ref["detail"] == "membership"
        ),
        None,
    )
    return {
        **{
            field: revision[field]
            for field in (
                "revision",
                "classification",
                "iam_authorization",
                "db_outcome",
                "db_permission",
                "reason",
            )
        },
        "known_ms": revision["known_ms"] - read,
        "membership_through_ms": membership,
        "evidence": dict(Counter(ref["kind"] for ref in refs)),
    }


OFFSETS = (-507, -151, -150, 0, 150, 151, 507)
BANDS = (0, 149, 150, 151, 506, 507)


def sensitivity_grid(postgres, iam, labels):
    """Replay one request while crossing the clock boundary and the receipt condition."""
    scoring = {key: value for key, value in labels.items() if key != CASE_ID}
    grid = []
    for receipt in (True, False):
        pg, auth, _ = teaching_inputs(postgres, iam, "native" if receipt else "no-receipt")
        read = next(row["occurred_ms"] for row in pg["cases"] if row["id"] == CASE_ID)
        withdrawal = sorted(
            (row for row in auth["edges"] if row["source"] == "membership"),
            key=lambda row: row["event_ms"],
        )[1]
        auth["native_refs"] = [
            row for row in auth["native_refs"] if row["edge_id"] != withdrawal["id"]
        ]
        for offset in OFFSETS:
            withdrawal["event_ms"] = read + offset
            for band in BANDS:
                auth["clock_uncertainty_ms"] = band
                report = build_report(pg, auth, scoring)
                case = next(row for row in report["cases"] if row["id"] == CASE_ID)
                first, final = case["revisions"]
                grid.append(
                    {
                        "receipt": receipt,
                        "offset_ms": offset,
                        "band_ms": band,
                        "first": first["classification"],
                        "final": final["classification"],
                        "reason": final["reason"],
                        "iam": final["iam_authorization"],
                        "outcome": final["db_outcome"],
                    }
                )
    return grid


def replay_lab():
    postgres, iam, labels, _ = verified_inputs(ROOT)
    scenarios = []
    for scenario, (title, change) in SCENARIOS.items():
        pg_copy, iam_copy, timeline = teaching_inputs(postgres, iam, scenario)
        # Labels only score the original benchmark. Keep counterfactuals outside its scoring set.
        scoring = (
            labels
            if scenario == "native"
            else {key: label for key, label in labels.items() if key != CASE_ID}
        )
        report = build_report(pg_copy, iam_copy, scoring)
        case = next(row for row in report["cases"] if row["id"] == CASE_ID)
        scenarios.append(
            {
                "id": scenario,
                "title": title,
                "change": change,
                "origin": "原生归档" if scenario == "native" else "教学改写",
                "timeline": timeline,
                "revisions": [
                    project_revision(row, case["occurred_ms"]) for row in case["revisions"]
                ],
            }
        )
    return {
        "format": "accessrisk-drift-lab/v1",
        "case": CASE_ID,
        "scenarios": scenarios,
        "sensitivity": sensitivity_grid(postgres, iam, labels),
        "scope_study": scope_study(postgres, iam, labels),
    }


SCOPE_CONDITIONS = {
    "other-user": (
        "另一位员工入组",
        "读取前 60 ms，另一名员工加入同一财务组。读取者与原授权记录保持不变。",
        "从读取者出发到不了这条新边的起点。排除它后仍须等成员水位补齐。",
    ),
    "other-asset": (
        "同一员工的其他资产",
        "读取前 60 ms，读取者得到一个只通往其他资产的角色。",
        "起点与员工匹配，终点却无法到达目标表。只按员工筛选仍会误留这条变更。",
    ),
    "direct": (
        "撤权恰在容差边界",
        "把原撤权从读取前 507 ms 移到前 150 ms。撤权仍在第二次取证前才到达。",
        "撤权位于可能的授权链上，且正好命中容差端点。即使撤销后路径已断，也要保留未知。",
    ),
    "nested": (
        "嵌套组取得角色",
        "读取者另有两层组关系。读取前 60 ms，内层组被授予可以访问财务表的角色。",
        "这条变更不直接写员工编号，但沿嵌套组能到达。只匹配变更的直接主体会漏掉它。",
    ),
    "late": (
        "无关变更晚到",
        "另一名员工在读取前 60 ms 入组，记录到补证截止时才可见。",
        "第一次两边都不能使用未来记录。第二次才会计入临近变更，再判断其与读取者的关系。",
    ),
    "missing-receipt": (
        "缺回执再加无关变更",
        "沿用另一位员工入组的改写，同时移除本次查询的应用回执。",
        "排除无关身份变化无法补出数据库读取证据。两种策略都不能确认结果。",
    ),
    "alternate": (
        "另有直授角色",
        "读取者另有持续有效的直授角色。读取前 60 ms，另一名员工入组。",
        "移除无关时钟干扰后，实际回放仍能找到有效直授路径，判定授权一致。",
    ),
    "band-gap": (
        "覆盖还差一毫秒",
        "另一位员工入组。将成员变更覆盖水位改为读取后 149 ms，时钟容差为 150 ms。",
        "已覆盖读取时点，但还缺窗口末尾 1 ms。后台保留原判，避免晚到的关联边改变判断。",
    ),
    "dormant": (
        "已断开的历史组路径",
        "员工在读取前 507 ms 已退组。读取前 60 ms，原组的角色授权被撤销。",
        "候选图保留已失效的历史连接。即便变化未必影响本次访问，仍可能保守弃答。",
    ),
}


def _scope_inputs(postgres, iam, name):
    variant = {"alternate": "alternate-path", "missing-receipt": "no-receipt"}.get(name)
    pg, auth, _ = teaching_inputs(postgres, iam, variant or "native")
    case = next(row for row in pg["cases"] if row["id"] == CASE_ID)
    read = case["occurred_ms"]
    user = case["subject"]
    edges = auth["edges"]
    assigned = next(r for r in edges if r["source"] == "assigned")
    group, role = assigned["src"], assigned["dst"]
    seen = auth["recovered_known_ms"] if name == "late" else read + 200

    def add(key, source, src, dst, at=-60, operation="add"):
        edges.append(
            {
                "id": "scope-" + key,
                "tenant": auth["tenant"],
                "source": source,
                "src": src,
                "dst": dst,
                "operation": operation,
                "event_ms": read + at,
                "seen_ms": seen,
            }
        )

    if name == "direct":
        withdrawal = next(r for r in edges if r["operation"] == "remove")
        withdrawal["event_ms"] = read - auth["clock_uncertainty_ms"]
        auth["native_refs"] = [r for r in auth["native_refs"] if r["edge_id"] != withdrawal["id"]]
    elif name == "nested":
        add("first", "membership", user, "group:outer", -1900)
        add("second", "membership", "group:outer", "group:inner", -1800)
        add("nested-role", "assigned", "group:inner", role)
    elif name == "other-asset":
        add("catalog", "permits", "role:other", "asset:other", -1900)
        add("unrelated", "assigned", user, "role:other")
    elif name == "dormant":
        add("expired", "assigned", group, role, operation="remove")
    else:
        add("other", "membership", "user:other", group)
    if name == "band-gap":
        for item in auth["coverage"]:
            if item["source"] == "membership" and item["seen_ms"] > auth["initial_known_ms"]:
                item["through_ms"] = read + auth["clock_uncertainty_ms"] - 1
    return pg, auth


def scope_study(postgres, iam, labels):
    # V3 needs independently controlled labels. Score only the unchanged earliest observation.
    scoring = {"baseline-1": labels["baseline-1"]}
    rows = []
    for name, (title, change, lesson) in SCOPE_CONDITIONS.items():
        pg, auth = _scope_inputs(postgres, iam, name)
        paired = []
        for scope in ("tenant", "path"):
            report = build_report(pg, auth, scoring, clock_scope=scope)
            result = next(c for c in report["cases"] if c["id"] == CASE_ID)
            paired.append(result["revisions"])
        row = {"id": name, "title": title, "change": change, "lesson": lesson}
        for stage, baseline, candidate in zip(("early", "late"), *paired, strict=True):
            counts = candidate["clock_scope"]
            row[stage] = {
                "tenant": baseline["classification"],
                "path": candidate["classification"],
                "covered": counts["covered_through_band"],
                "nearby": counts["nearby"],
                "relevant": counts["relevant"],
            }
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="输出可比较的脱敏 JSON")
    output.add_argument("--write-web", action="store_true", help="重新生成离线网页数据")
    output.add_argument("--grid", action="store_true", help="显示时钟容差与回执组合的复算结果")
    output.add_argument("--scope", action="store_true", help="对照租户和候选路径两种时钟判断范围")
    args = parser.parse_args()
    report = replay_lab()
    payload = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    if args.scope:
        print("同一笔受控读取 · 仅作时钟范围对照 · 原 V3 → 候选路径")
        for row in report["scope_study"]:
            print(row["title"])
            for key, label in (("early", "初看"), ("late", "补证")):
                stage = row[key]
                coverage = "已覆盖" if stage["covered"] else "未覆盖"
                print(
                    f"  {label}  {stage['tenant']} → {stage['path']}  "
                    f"临近变更 {stage['nearby']} · 可能相关 {stage['relevant']} · 窗口{coverage}"
                )
    elif args.grid:
        for receipt in (True, False):
            rows = [row for row in report["sensitivity"] if row["receipt"] == receipt]
            names = {
                "permission_drift": "漂移",
                "aligned_access": "一致",
                "alignment_unknown": "未知",
            }
            counts = Counter(row["final"] for row in rows)
            print(
                "含应用回执" if receipt else "无应用回执",
                "· 补证后",
                " · ".join(f"{name} {counts[key]}" for key, name in names.items()),
            )
            print("偏移与容差均为 ms，负号表示先撤权。")
            print("    Δ", *(f"{band:>4}" for band in BANDS), sep="  ")
            for offset in OFFSETS:
                verdicts = [names[row["final"]] for row in rows if row["offset_ms"] == offset]
                print(f"{offset:+5}", *verdicts, sep="  ")
    elif args.json:
        print(payload)
    elif args.write_web:
        path = ROOT / "web/drift-lab-data.js"
        path.write_text(
            f"// 由 scripts/learn_drift.py --write-web 生成。\nwindow.DRIFT_LAB = {payload};\n",
            encoding="utf-8",
        )
        print("已生成 web/drift-lab-data.js")
    else:
        print(f"权限时点实验 · {CASE_ID}\n所有时间均相对查询发生时刻（0 ms）。")
        for row in report["scenarios"]:
            print(f"\n【{row['origin']}】{row['title']} · {row['id']}\n  {row['change']}")
            timeline = row["timeline"]
            print(
                f"  撤权 {timeline['withdrawal_ms']:+} ms · "
                f"恢复 {timeline['restore_ms']:+} ms · "
                f"时钟容差 ±{timeline['clock_uncertainty_ms']} ms"
            )
            for rev, stage in zip(row["revisions"], ("初看", "补证后"), strict=True):
                print(f"  {stage}  {rev['classification']}  {rev['reason']}")
                print(
                    f"    IAM {rev['iam_authorization']} · 数据库 {rev['db_outcome']} · "
                    f"数据库权限 {rev['db_permission']}"
                )
                print(
                    "    "
                    + " · ".join(
                        f"{name} {rev['evidence'].get(key, 0)}" for key, name in EVIDENCE.items()
                    )
                )


if __name__ == "__main__":
    main()
