"""Check shared-role plans with fresh logins in one disposable PostgreSQL 17 instance."""

from __future__ import annotations

import argparse
import hashlib
import json
import signal
import tempfile
from collections import Counter
from pathlib import Path

if __package__:
    from .verify_pg_grant_acceptance import isolated
else:
    from verify_pg_grant_acceptance import isolated


CASES = ("base", "duty", "split", "expiry")
PLANS = ("original", "local", "cheap", "least", "reused", "off")
DAYS = (1, 3, 4, 30)
BASE = ("E103", "E105", "E106", "E107", "E108", "E109", "E110", "E111")
GROUP = {"E103": "history", "E106": "legacy", "E108": "moved", "E110": "legacy"}
NARROW = {1: "orders", 2: "board", 4: "export_only"}
CONTROLS = {"q_only": 1, "b_only": 2}

# Separate relations prevent the same column name in two actions from sharing a grant.
Q = ("order_id", "region", "phone", "state", "case_status", "service")
PROJECTIONS = {
    1: ("east_order_masked", Q),
    2: ("east_order_summary_board", ("region", "order_count", "gross_minor")),
    4: ("east_order_export_file", ("order_id", "region", "phone", "amount_minor")),
    8: ("east_customer", ("customer_id", "phone")),
    16: ("south_order_masked", Q),
}
CELLS = [
    (bit, relation, field) for bit, (relation, fields) in PROJECTIONS.items() for field in fields
]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate(study):
    require(
        study["schema"] == "shared-role/1"
        and study["synthetic"] is True
        and study["as_of"] == "2026-12-13"
        and study["horizon"] == 30
        and tuple(case["key"] for case in study["cases"]) == CASES,
        "Expected the fixed synthetic shared-role study",
    )
    for case in study["cases"]:
        key = case["key"]
        ids = BASE if key == "base" else (*BASE, "E901")
        require(tuple(p["id"] for p in case["people"]) == ids, "Unexpected cohort")
        for p in case["people"]:
            bounds = (0, 0) if p["id"] in ("E108", "E109") else (1, 3)
            if p["id"] == "E901":
                bounds = (5, 7)
            backup = 3 if key == "expiry" and p["id"] == "E901" else 0
            require(
                (p["required"], p["allowed"], p["backup"]) == (*bounds, backup),
                "Unexpected approval or expiry",
            )
        require(set(case["plans"]) == set(PLANS), "Incomplete plan set")
        for name, plan in case["plans"].items():
            absent = name == "local" and key in ("duty", "expiry")
            require((plan is None) == absent, "Unexpected plan availability")
            if absent:
                continue
            require(tuple(r["id"] for r in plan["rows"]) == ids, "Incomplete plan roster")
            require(type(plan["mask"]) is int and 1 <= plan["mask"] <= 15, "Unknown template")
            for r in plan["rows"]:
                require(
                    type(r["keep"]) is bool
                    and type(r["add"]) is int
                    and 0 <= r["add"] <= (7 if key == "split" else 3)
                    and all(type(r[k]) is int and 0 <= r[k] <= 15 for k in ("start", "end")),
                    "Unexpected role or endpoint",
                )


def inventory():
    sql, checks = [], []
    for relation, fields in PROJECTIONS.values():
        columns = ", ".join(f"{f} text NOT NULL" for f in fields)
        values = ", ".join(f"'{relation}.{f}'" for f in fields)
        sql += [
            f"CREATE TABLE public.{relation} ({columns});",
            f"INSERT INTO public.{relation} VALUES ({values});",
        ]
        matches = " AND ".join(f"{f}='{relation}.{f}'" for f in fields)
        checks.append(f"(SELECT count(*)=1 AND bool_and({matches}) FROM public.{relation})")
    sql.append("SELECT current_setting('server_version_num'), " + " AND ".join(checks) + ";")
    return "\n".join(sql)


def configure(prefix, key, plan):
    """Build the original graph, then commit the proposed changes as one transaction."""
    rows = plan["rows"]
    roles = ["orders", "board", "order_admin", "history", "legacy", "moved", "south_team"]
    if key == "split":
        roles.append("export_only")
    if key == "expiry":
        roles.append("temporary")
    sql = ["BEGIN;"]
    sql += [f"CREATE ROLE {prefix}_{role} NOLOGIN;" for role in roles]
    for user in [*(r["id"].lower() for r in rows), *CONTROLS]:
        sql.append(
            f"CREATE ROLE {prefix}_{user} LOGIN INHERIT NOSUPERUSER "
            "NOCREATEDB NOCREATEROLE NOBYPASSRLS;"
        )

    def link(role, member, *, remove=False):
        if remove:
            sql.append(f"REVOKE {prefix}_{role} FROM {prefix}_{member};")
        else:
            sql.append(f"GRANT {prefix}_{role} TO {prefix}_{member} WITH INHERIT TRUE, SET FALSE;")

    def columns(bit, role, *, remove=False):
        relation, fields = PROJECTIONS[bit]
        cmd, prep = ("REVOKE", "FROM") if remove else ("GRANT", "TO")
        sql.append(
            f"{cmd} SELECT ({', '.join(fields)}) ON public.{relation} {prep} {prefix}_{role};"
        )

    for bit, role in ((1, "orders"), (2, "board"), (4, "order_admin"), (8, "order_admin")):
        columns(bit, role)
    link("orders", "order_admin")
    link("board", "order_admin")
    for group in sorted(set(GROUP.values())):
        link("order_admin", group)
    for r in rows:
        link(GROUP.get(r["id"], "order_admin"), r["id"].lower())
    columns(16, "south_team")
    link("south_team", "e108")
    link("orders", "q_only")
    link("board", "b_only")
    if key == "split":
        columns(4, "export_only")
    if key == "expiry":
        columns(4, "temporary")
        link("temporary", "e901")
    sql += ["COMMIT;", "BEGIN;"]
    for bit in (1, 2, 4, 8):
        if not plan["mask"] & bit:
            if bit in (1, 2):
                link(NARROW[bit], "order_admin", remove=True)
            else:
                columns(bit, "order_admin", remove=True)
    for r in rows:
        user = r["id"].lower()
        if not r["keep"]:
            link(GROUP.get(r["id"], "order_admin"), user, remove=True)
        for bit, role in NARROW.items():
            if r["add"] & bit:
                link(role, user)
    return "\n".join([*sql, "COMMIT;"])


def probes(prefix, user, expiry):
    """Each psql reconnect starts an ordinary session. No query returns a fixture value."""
    login = f"{prefix}_{user}"
    acl = ", ".join(
        f"has_column_privilege('public.{table}', '{column}', 'SELECT')::int"
        for _, table, column in CELLS
    )
    temporary = f"pg_has_role('{prefix}_temporary','USAGE')" if expiry else "false"
    sql = [
        rf"\connect - {login}",
        f"""SELECT current_user, session_user=current_user AND rolcanlogin AND rolinherit
            AND NOT (rolsuper OR rolcreatedb OR rolcreaterole OR rolbypassrls),
            pg_has_role('{prefix}_order_admin','USAGE'), {temporary}, concat({acl})
            FROM pg_roles WHERE rolname=current_user;""",
        r"\set ON_ERROR_STOP off",
    ]
    for _, table, column in CELLS:
        sql += [
            f"SELECT {column}='{table}.{column}' FROM public.{table};",
            rf"\echo cell {table}.{column} :SQLSTATE :ROW_COUNT",
        ]
    return "\n".join([*sql, r"\set ON_ERROR_STOP on"])


def batch(key, name, plan):
    prefix = f"sr_{key}_{name}"
    sql = [configure(prefix, key, plan)]
    if key == "base" and name == "original":
        sql += [
            "BEGIN;",
            f"REVOKE {prefix}_orders FROM {prefix}_order_admin;",
            (
                f"SELECT 'rollback', NOT has_column_privilege('{prefix}_e106', "
                "'public.east_order_masked', 'order_id', 'SELECT');"
            ),
            "ROLLBACK;",
        ]
    for day in DAYS:
        if key == "expiry" and day == 4:
            sql += [r"\connect - postgres", f"REVOKE {prefix}_temporary FROM {prefix}_e901;"]
        sql.append(rf"\echo day {day}")
        sql.extend(probes(prefix, r["id"].lower(), key == "expiry") for r in plan["rows"])
    sql.extend(probes(prefix, user, key == "expiry") for user in CONTROLS)
    return "\n".join([*sql, r"\echo finished", ""])


def fields(mask):
    return {cell for cell in CELLS if cell[0] & mask}


def read_login(lines, login, keep, temporary, mask):
    identity = next(lines, "").split("|")
    require(
        len(identity) == 5
        and identity[:4] == [login, "t", "t" if keep else "f", "t" if temporary else "f"]
        and len(identity[4]) == len(CELLS),
        f"Unexpected login or inherited membership for {login}",
    )
    visible = set()
    for cell, acl in zip(CELLS, identity[4], strict=True):
        _, table, column = cell
        line = next(lines, "")
        seen = line == "t"
        if seen:
            visible.add(cell)
            line = next(lines, "")
        status = "00000 1" if seen else "42501 0"
        require(
            line == f"cell {table}.{column} {status}" and acl == str(int(seen)),
            f"Invalid SELECT result for {login} on {table}.{column}",
        )
    require(visible == fields(mask), f"Observed field set differs for {login}")
    return visible


def period_metrics(people, plan, snapshots):
    """Weight the two stable intervals. Only the four boundary days were queried."""
    totals, gaps = Counter(), []
    for p, row in zip(people, plan["rows"], strict=True):
        required, allowed = fields(p["required"]), fields(p["allowed"])
        counts, first = Counter(), None
        for day, duration in ((1, 3), (4, 27)):
            visible = snapshots[day][p["id"]]
            counts["outside"] += len(visible - allowed) * duration
            counts["missing"] += len(required - visible) * duration
            counts["optional"] += len((visible & allowed) - required) * duration
            if required - visible and first is None:
                first = day
                gaps.append(day)
        require(
            row["first"] == first and all(row[k] == v for k, v in counts.items()),
            f"Projected item-days differ for {p['id']}",
        )
        totals.update(counts)
    metrics = {**totals, "first": min(gaps, default=None)}
    require(all(plan[k] == v for k, v in metrics.items()), "Projected plan totals differ")
    return metrics


def assess(case, name, raw):
    key, plan = case["key"], case["plans"][name]
    prefix = f"sr_{key}_{name}"
    lines = iter(raw.splitlines())
    if key == "base" and name == "original":
        require(next(lines, "") == "rollback|t", "Interrupted edit did not remove inherited Q")
    totals = Counter(plans=1)
    snapshots, days = {}, []
    for day in DAYS:
        require(next(lines, "") == f"day {day}", "Missing or reordered checkpoint")
        east, south = {}, 0
        for row in plan["rows"]:
            user = row["id"]
            backup = key == "expiry" and user == "E901" and day <= 3
            expected = row["start" if day <= 3 else "end"] | (16 if user == "E108" else 0)
            visible = read_login(lines, f"{prefix}_{user.lower()}", row["keep"], backup, expected)
            east[user] = visible & fields(15)
            south += len(visible & fields(16))
        snapshots[day] = east
        count = sum(map(len, east.values()))
        days.append(
            {
                "day": day,
                "east_visible": count,
                "south_visible": south,
                "dispatcher_export": len(east["E901"] & fields(4)) if "E901" in east else None,
            }
        )
        totals.update(
            person_days=len(east),
            east_cells=len(east) * len(fields(15)),
            east_visible=count,
            south_cells=len(east) * len(fields(16)),
            south_visible=south,
        )
    for user, mask in CONTROLS.items():
        seen = read_login(lines, f"{prefix}_{user}", False, False, mask)
        totals.update(control_logins=1, control_cells=len(CELLS), control_visible=len(seen))
    require(next(lines, "") == "finished" and next(lines, None) is None, "Incomplete probe batch")
    metrics = period_metrics(case["people"], plan, snapshots)
    return {"days": days, "projected": metrics}, totals


def verify(fixture, study):
    version, intact = fixture.sql(inventory()).split("|")
    require(int(version) // 10000 == 17 and intact == "t", "Unexpected PostgreSQL or fixture")
    totals, cases = Counter(), []
    for case in study["cases"]:
        plans = {}
        for name in PLANS:
            plan = case["plans"][name]
            if plan is None:
                plans[name] = None
                totals["infeasible_local"] += 1
                continue
            raw = fixture.sql(batch(case["key"], name, plan))
            plans[name], counts = assess(case, name, raw)
            totals.update(counts)
        cases.append({"key": case["key"], "fingerprint": case["fingerprint"], "plans": plans})
    totals["cases"] = len(cases)
    for scope in ("east", "south", "control"):
        totals[f"{scope}_denied"] = totals[f"{scope}_cells"] - totals[f"{scope}_visible"]
        totals["cells"] += totals[f"{scope}_cells"]
    payload = json.dumps(study, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return {
        "schema": "shared-pg/1",
        "synthetic": True,
        "postgres": f"17.{int(version) % 10000}",
        "study_sha256": hashlib.sha256(payload.encode()).hexdigest(),
        "as_of": study["as_of"],
        "horizon": 30,
        "days": list(DAYS),
        "scope": [
            "只核验合成角色对华东四个独立投影和华南订单查询投影的列读取。每次用普通账号新建连接。",
            "第 4 天由脚本显式撤销临时导出角色。数据库没有按日自动撤权。",
            "实际读取覆盖四个检查日。项天按前 3 天和后 27 天两段不变的配置推算。",
            "单独持有查询和看板角色的对照账号各测一次。基础原方案另测一次事务回滚。",
            "结果仅表示实际字段与方案预测一致。未验证业务审批、生产数据、行策略或分布式执行。",
        ],
        "cases": cases,
        "totals": dict(totals),
    }


def run():
    from accessrisk.shared_review import build_study

    study = build_study()
    validate(study)
    with tempfile.TemporaryDirectory(prefix="shared-pg-") as work, isolated(Path(work)) as fixture:
        return verify(fixture, study)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.suffix != ".json" or args.output.exists() or args.output.is_symlink():
        parser.error("--output must be a new JSON file")

    def stop(signum, _):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, stop)
    report = run()
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(report, output, ensure_ascii=False, sort_keys=True, indent=2)
        output.write("\n")
    print(f"PostgreSQL {report['postgres']}", json.dumps(report["totals"], sort_keys=True))


if __name__ == "__main__":
    main()
