"""Read four bounded, code-only simulation tables and run the local review engine."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import stat
from collections import Counter
from pathlib import Path

from .enterprise_catalog import build_catalog
from .enterprise_fixture import DUTIES, REGIONS, ROLES, grant, person
from .enterprise_iam import areas, directory, expand_roles
from .governance import SCOPES, review

SCHEMA = "access-review/4"
MAX_TABLE = 128 * 1024
MAX_REPORT = 1024 * 1024
TABLES = {
    "people": ("subject department job region duty status tenure", 64),
    "grants": ("subject grant via role scope start end", 512),
    "activity": ("subject kind system action region days", 2048),
    "requests": ("case mode subject roles scope days remove", 32),
}
CODES = {
    "subject": ("P", 3),
    "case": ("R", 3),
    "grant": ("G", 3),
    "department": ("D", 2),
    "job": ("J", 2),
}
KINDS = ("coverage", "login", "success", "denied")


class IntakeError(ValueError):
    """A location and a fixed diagnostic, without source values or filesystem paths."""


class _Row(dict):
    def __init__(self, table, line, values):
        super().__init__(values)
        self.location = f"{table}.csv 第 {line} 行"

    def reject(self, field, message):
        raise IntakeError(f"{self.location}，{field} {message}")

    def code(self, field):
        prefix, size = CODES[field]
        value = self[field]
        if not re.fullmatch(prefix + rf"[0-9]{{{size}}}", value) or int(value[1:]) == 0:
            self.reject(field, f"必须使用 {prefix} 和 {size} 位非全零数字")
        return value

    def choice(self, field, choices):
        if self[field] not in choices:
            self.reject(field, "代码或引用无效")
        return self[field]

    def number(self, field, low, high):
        value = self[field]
        if not re.fullmatch(r"0|-?[1-9][0-9]{0,3}", value) or not low <= int(value) <= high:
            self.reject(field, f"必须是 {low} 至 {high} 的规范整数")
        return int(value)

    def selection(self, field, choices):
        selected = self[field].split("|") if self[field] else []
        if (
            len(selected) > 4
            or len(set(selected)) != len(selected)
            or not set(selected) <= set(choices)
        ):
            self.reject(field, "须为至多四个不重复的可用代码，用竖线分隔")
        return sorted(selected)


def _read(root, table, digest):
    path = root / f"{table}.csv"
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            raise IntakeError(f"{table}.csv 必须是普通文件")
        with path.open("rb") as stream:
            data = stream.read(MAX_TABLE + 1)
    except OSError:
        raise IntakeError(f"{table}.csv 缺失或无法读取") from None
    if len(data) > MAX_TABLE:
        raise IntakeError(f"{table}.csv 超过 128 KiB")
    digest.update(table.encode() + b"\0" + len(data).to_bytes(4, "big") + data)
    try:
        lines = data.decode("utf-8-sig").split("\n")
    except UnicodeDecodeError as exc:
        line = 1 + data[: exc.start].count(b"\n")
        raise IntakeError(f"{table}.csv 第 {line} 行，请使用 UTF-8") from None
    columns, limit = TABLES[table]
    names = columns.split()
    if lines[-1] == "":
        lines.pop()
    if not lines:
        raise IntakeError(f"{table}.csv 缺少表头")
    if len(lines) > limit + 1:
        raise IntakeError(f"{table}.csv 数据不得超过 {limit} 行")
    result = []
    for i, line in enumerate(lines, 1):
        line = line.removesuffix("\r")
        if len(line) > 512 or not line.isascii() or not line.isprintable():
            raise IntakeError(f"{table}.csv 第 {i} 行，只接受 512 字节内的单行 ASCII 代码")
        try:
            values = next(csv.reader([line], strict=True))
        except csv.Error:
            raise IntakeError(f"{table}.csv 第 {i} 行，CSV 引号或分隔符错误") from None
        if i == 1:
            if values != names:
                raise IntakeError(f"{table}.csv 第 1 行，预期表头为 {','.join(names)}")
        elif len(values) != len(names):
            raise IntakeError(f"{table}.csv 第 {i} 行，列数不正确")
        else:
            result.append(_Row(table, i, zip(names, values, strict=True)))
    if not result and table in ("people", "requests"):
        raise IntakeError(f"{table}.csv 至少需要一条数据")
    return result


def _staff(data):
    roster = {}
    for row in data["people"]:
        key = row.code("subject")
        if key in roster:
            row.reject("subject", "员工代码重复")
        duty = row.choice("duty", DUTIES)
        status = row.choice("status", ("active", "moved", "left"))
        if (status == "left") != (duty == "ended"):
            row.reject("duty", "离职状态与结束任务必须同时指定")
        record = person(
            key,
            row.code("department"),
            row.code("job"),
            row.choice("region", REGIONS),
            duty,
            [],
            status=status,
            tenure=row.number("tenure", 1, 3650),
        )
        record["coverage"] = {}
        record["uses"] = []
        roster[key] = record

    for row in data["grants"]:
        employee = roster[row.choice("subject", roster)]
        code = row.code("grant")
        sources = employee["grants"]
        if len(sources) >= 16 or any(g["alias"] == code for g in sources):
            row.reject("grant", "每名员工最多 16 个不同的来源编号")
        start = row.number("start", -employee["tenure"], 0)
        item = grant(
            row.choice("role", ROLES),
            row.choice("via", ("direct", "group")),
            scope=row.choice("scope", SCOPES),
            start=start,
            end=row.number("end", start + 1, 365),
        )
        sources.append({**item, "alias": code})
    for employee in roster.values():
        employee["grants"].sort(key=lambda g: g["alias"])
    return roster


def _activity(rows, roster, catalog):
    systems = {s["id"] for s in catalog["systems"]}
    actions = {a["id"]: a for a in catalog["actions"]}
    roles = expand_roles(ROLES, actions)
    seen = set()
    pending = []
    for row in rows:
        employee = roster[row.choice("subject", roster)]
        kind = row.choice("kind", KINDS)
        system = row.choice("system", systems)
        limit = min(employee["tenure"], 400)
        if kind in ("coverage", "login"):
            if row["action"] or row["region"]:
                row.reject("action/region", "登录或覆盖声明须留空，不能充当功能操作")
            if system in employee[kind]:
                row.reject("system", "同人同系统的覆盖或最近登录声明重复")
            employee[kind][system] = row.number(
                "days", 0, limit if kind == "coverage" else limit - 1
            )
            continue
        action = row.choice("action", actions)
        if actions[action]["system"] != system:
            row.reject("system", "与功能所属系统不符")
        region = row.choice("region", REGIONS)
        age = row.number("days", 0, limit - 1)
        event = (action, age, kind, region)
        identity = (row["subject"], event)
        if identity in seen:
            row.reject("kind", "同人同日同功能同区域的相同结果重复")
        seen.add(identity)
        pending.append((row, employee, event))

    # Read coverage independently of row order. Never silently discard out-of-window events.
    for row, employee, event in pending:
        action, age, kind, region = event
        if age >= employee["coverage"].get(row["system"], 0):
            row.reject("days", "操作缺少覆盖声明，或发生在已申报窗口之外")
        if kind == "success" and not any(
            g["start"] <= -age < g["end"]
            and action in roles[g["role"]]["effective"]
            and region in areas(employee, g["scope"])
            for g in employee["grants"]
        ):
            row.reject("action", "成功操作没有当日有效的来源，请补录历史授权")
        employee["uses"].append(event)


def _requests(rows, company):
    ids = set()
    for row in rows:
        code = row.code("case")
        if code in ids:
            row.reject("case", "单号重复")
        ids.add(code)
        subject = row.choice("subject", company["people"])
        employee = company["people"][subject]
        mode = row.choice("mode", ("inventory", "request"))
        active = {g["alias"]: g["id"] for g in employee["grants"] if g["active"]}
        roles = row.selection("roles", ROLES)
        removed = row.selection("remove", active)
        scope = row.choice("scope", SCOPES)
        if mode == "request":
            days = row.number("days", 1, 365)
            if not roles or removed:
                row.reject("roles/remove", "申请必须选角色，不能同时移除来源")
        else:
            days = row.number("days", 0, 0)
            if roles or not removed or scope != "home":
                row.reject("roles/scope/remove", "盘点时角色留空，范围填 home，选择本人有效来源")
        params = {
            "subject": subject,
            "mode": mode,
            "roles": roles,
            "scope": scope,
            "days": days,
            "remove": [active[key] for key in removed],
        }
        yield code, params, removed


def _unlinked(person):
    since = {(r["action"], r["region"]): r["continuous_since"] for r in person["effective"]}
    return sum(
        (e["action"], e["region"]) not in since or e["date"] < since[e["action"], e["region"]]
        for e in person["audit"]
    )


def _case(company, code, params, removed):
    employee = company["people"][params["subject"]]
    ids = {g["id"]: g["alias"] for g in employee["grants"]}
    report = review(company, params)
    facts = report["facts"]
    solution = facts["solution"]
    plans = [
        {
            k: plan[k]
            for k in ("roles", "extra", "scope", "areas", "days", "start", "until", "starts")
        }
        for plan in solution["plans"]
    ]
    flags = {
        k: facts[k]
        for k in (
            "removal",
            "schedule",
            "conflicts",
            "goal_conflict",
            "fill_conflict",
            "unknown",
            "incomplete",
            "dormant",
            "recent_extra",
            "too_long",
            "dominated",
            "sensitive",
        )
    }
    flags["term"] = {
        moment: {
            **summary,
            "paths": sorted(
                ({**row, "grant": ids[row["grant"]]} for row in summary["paths"]),
                key=lambda row: row["grant"],
            ),
        }
        for moment, summary in facts["term"].items()
    }
    grants = [
        {
            "id": g["alias"],
            "via": g["path"],
            **{k: g[k] for k in ("role", "scope", "start", "end", "active")},
        }
        for g in employee["grants"]
    ]
    activity = [
        {
            **{
                k: r[k]
                for k in (
                    "action",
                    "region",
                    "usage",
                    "last_success_days",
                    "last_login_days",
                    "coverage_days",
                    "threshold",
                    "denied",
                )
            },
            "sources": sorted({ids[p["grant"]] for p in r["sources"]}),
        }
        for r in employee["effective"]
    ]
    return {
        "id": code,
        **params,
        "selected_areas": report["scope"],
        "remove": removed,
        **{k: employee[k] for k in ("department", "job", "region", "duty", "status")},
        **{k: report[k] for k in ("decision", "counts", "sets")},
        "facts": {**flags, "solution": {"status": solution["status"], "plans": plans}},
        "grants": grants,
        "activity": activity,
        "unlinked": _unlinked(employee),
    }


def build_report(path: Path) -> dict:
    """Validate a local simulation in full before producing the read-only report."""
    path = Path(path)
    if path.is_symlink() or not path.is_dir():
        raise IntakeError("输入必须是本地普通目录")
    checksum = hashlib.sha256()
    data = {key: _read(path, key, checksum) for key in TABLES}
    catalog = build_catalog()
    roster = _staff(data)
    _activity(data["activity"], roster, catalog)
    company = directory(catalog, roster=roster)
    inputs = list(_requests(data["requests"], company))
    cases = [_case(company, *values) for values in sorted(inputs)]
    activities = Counter(row["kind"] for row in data["activity"])
    people = company["people"].values()
    if sum(len(p["audit"]) for p in people) != activities["success"] + activities["denied"]:
        raise IntakeError("activity.csv 操作记录与当前审计投影不一致")
    totals = {
        "people": len(people),
        "grants": len(data["grants"]),
        "active_grants": sum(g["active"] for p in people for g in p["grants"]),
        **{kind: activities[kind] for kind in KINDS},
        "unlinked": sum(_unlinked(p) for p in people),
        "cases": len(cases),
        **{mode: sum(c["mode"] == mode for c in cases) for mode in ("request", "inventory")},
    }
    return {
        "schema": SCHEMA,
        "synthetic": True,
        "read_only": True,
        **{k: company[k] for k in ("as_of", "catalog_sha256", "policy_revision")},
        "input_sha256": checksum.hexdigest(),
        "totals": totals,
        "decisions": dict(Counter(c["decision"]["code"] for c in cases)),
        "cases": cases,
    }


def encode(report: dict) -> bytes:
    payload = json.dumps(
        report, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    data = (payload + "\n").encode("utf-8")
    if len(data) >= MAX_REPORT:
        raise IntakeError("报告须小于 1 MiB，请拆分申请单后重新生成")
    return data
