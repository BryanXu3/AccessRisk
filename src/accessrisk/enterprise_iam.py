"""Resolve role inheritance, effective row/field scopes and dated audit evidence."""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from .enterprise_fixture import (
    AS_OF,
    DUTIES,
    PEOPLE,
    PERMITTED_FIELDS,
    REGIONS,
    ROLES,
    day,
)
from .projection_contracts import check_actions, revision

Atom = tuple[str, str, str]
Atoms = set[Atom]
_OBSERVED = json.loads(Path(__file__).with_name("operation_projections_v1.json").read_text())


def expand_roles(roles: dict, actions: dict) -> dict:
    """List every path, keeping duplicates as evidence, not additional capabilities."""

    def visit(key: str, path: tuple[str, ...]) -> list:
        if key not in roles or key in path:
            raise ValueError("Missing or cyclic role definition")
        role = roles[key]
        if not set(role["actions"]).issubset(actions):
            raise ValueError("Unmapped permission")
        chain = (*path, key)
        paths = [{"action": code, "via": list(chain)} for code in role["actions"]]
        for parent in role["includes"]:
            paths.extend(visit(parent, chain))
        return paths

    expanded = {}
    for key, role in roles.items():
        paths = visit(key, ())
        if not paths:
            raise ValueError("Role has no rights")
        expanded[key] = {
            **role,
            "paths": paths,
            "effective": sorted({p["action"] for p in paths}),
            "complete": all(
                actions[p["action"]]["complete"] and actions[p["action"]]["fields"] for p in paths
            ),
        }
    return expanded


def areas(employee: dict, scope: str) -> list[str]:
    if scope == "all":
        return list(REGIONS)
    if scope == "home":
        scope = employee["region"]
    if scope not in REGIONS:
        raise ValueError("Invalid data scope")
    return [scope]


def atoms(actions: dict, codes: list, regions: list) -> Atoms:
    return {
        (code, field, region)
        for code in codes
        for field in actions[code]["fields"]
        for region in regions
    }


def permission_rows(rights: Atoms) -> list:
    rows = {}
    for action, field, region in sorted(rights):
        rows.setdefault((action, region), []).append(field)
    return [{"action": k[0], "region": k[1], "fields": fields} for k, fields in rows.items()]


def approved(employee: dict) -> tuple[Atoms, Atoms]:
    duty = DUTIES[employee["duty"]]
    regions = areas(employee, "all" if duty["nationwide"] else "home")

    def bound(codes: list) -> Atoms:
        rights = set()
        for code in codes:
            asset, names = PERMITTED_FIELDS[code].split(":")
            rights.update(
                (code, f"{asset}.{name}", area) for name in names.split() for area in regions
            )
        return rights

    required = bound(duty["needs"])
    return required, required | bound(duty["optional"])


def _grant(employee: dict, i: int, key: str, item: dict) -> dict:
    if item["start"] >= item["end"] or item["start"] > 0:
        raise ValueError("Only historical and active assignments are supported")
    return {
        **item,
        "id": f"{key}-G{i}",
        "areas": areas(employee, item["scope"]),
        "since": day(item["start"]),
        "until": day(item["end"]),
        "active": item["start"] <= 0 < item["end"],
    }


def _coverage(employee: dict, system: str) -> int:
    if "coverage" in employee:
        covered = employee["coverage"].get(system, 0)
        if type(covered) is not int or not 0 <= covered <= 400:
            raise ValueError("Coverage must be an integer from 0 to 400 days")
    else:
        covered = 20 if employee["gap"] == system else 400
    return min(employee["tenure"], covered)


def _audit(subject: dict) -> list:
    rows = []
    for index, entry in enumerate(subject["uses"], 1):
        action, age = entry[:2]
        result = "success" if len(entry) < 3 else entry[2]
        region = subject["region"] if len(entry) < 4 else entry[3]
        # A catalog migration today cannot rewrite yesterday's observations.
        source = _OBSERVED[action]
        if age < 0 or region not in REGIONS or result not in ("success", "denied"):
            raise ValueError("Inconsistent operation record")
        if age >= _coverage(subject, source["system"]):
            continue
        rows.append(
            {
                "id": f"{subject['id']}-A{index}",
                "date": day(-age),
                "age": age,
                "action": action,
                "region": region,
                "system": source["system"],
                "result": result,
                # These fixtures record returned projection names, never the row contents.
                "fields": list(source["fields"]) if result == "success" else [],
            }
        )
    return rows


def _resolve(employee: dict, roles: dict, actions: dict) -> list:
    paths = {}
    history = {}
    for item in employee["grants"]:
        for path in roles[item["role"]]["paths"]:
            for region in item["areas"]:
                key = path["action"], region
                history.setdefault(key, set()).add((item["start"], item["end"]))
                if not item["active"]:
                    continue
                paths.setdefault(key, []).append(
                    {
                        "grant": item["id"],
                        "path": item["path"],
                        "via": path["via"],
                        "start": item["start"],
                        "end": item["end"],
                    }
                )
    rows = []
    duty = DUTIES[employee["duty"]]
    for (code, region), sources in sorted(paths.items()):
        action = actions[code]
        system = action["system"]
        evidence = [
            event
            for event in employee["audit"]
            if event["action"] == code and event["region"] == region
        ]
        annual = (
            employee["duty"] == "close"
            and region == employee["region"]
            and code in {"cash_reconcile", "pay_approve"}
        )
        threshold = duty["cycle"] if annual else 90
        covered = _coverage(employee, system)
        # Count uninterrupted days of access, not the age of the employee's oldest role.
        start = 0
        for begin, end in sorted(history[(code, region)], key=lambda x: -x[1]):
            if end < start:
                break
            start = min(begin, start)
        successful = [e for e in evidence if e["result"] == "success" and e["age"] <= -start]
        last = min((e["age"] for e in successful), default=None)
        if last is not None and last < threshold:
            state = "used"
        elif covered < threshold:
            state = "incomplete"
        elif -start < threshold:
            state = "new"
        else:
            state = "dormant"
        rows.append(
            {
                "action": code,
                "region": region,
                "fields": action["fields"],
                "sources": sources,
                "last_success_days": last,
                "continuous_since": day(start),
                "recent_fields": sorted(
                    {f for event in successful if event["age"] < threshold for f in event["fields"]}
                ),
                "last_login_days": employee["login"].get(system),
                "last_success": None if last is None else day(-last),
                "denied": sum(
                    1 for e in evidence if e["result"] == "denied" and e["age"] <= -start
                ),
                "coverage_days": covered,
                "threshold": threshold,
                "usage": state,
                "ends_in": max(p["end"] for p in sources),
            }
        )
    return rows


def digest(payload: object) -> str:
    value = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(value.encode()).hexdigest()


def directory(catalog: dict, *, roster: dict | None = None) -> dict:
    actions = {r["id"]: r for r in catalog["actions"]}
    roles = expand_roles(ROLES, actions)
    people = {}
    for key, record in (PEOPLE if roster is None else roster).items():
        subject = {
            "id": key,
            **record,
            "grants": [_grant(record, i, key, item) for i, item in enumerate(record["grants"], 1)],
        }
        subject["audit"] = _audit(subject)
        subject.pop("uses")
        subject["effective"] = _resolve(subject, roles, actions)
        people[key] = subject
    return {
        "as_of": AS_OF.isoformat(),
        "policy_revision": revision(),
        "protection": check_actions(catalog),
        "regions": REGIONS,
        "people": people,
        "roles": roles,
        "duties": DUTIES,
        "actions": actions,
        "catalog_sha256": digest(catalog),
    }


def peers(company: dict, employee: dict, selected: Atoms | None = None) -> dict:
    """Count today's effective access, without projecting it over the requested term."""
    cohort = [
        p
        for p in company["people"].values()
        if p["id"] != employee["id"]
        and p["status"] != "left"
        and all(p[k] == employee[k] for k in ("department", "job", "region"))
    ]
    holders = defaultdict(set)
    for person in cohort:
        for row in person["effective"]:
            holders[row["action"], row["region"]].add(person["id"])
    counts = []
    for action in company["actions"]:
        n = len(holders[action, employee["region"]])
        if n:
            counts.append({"action": action, "holders": n})

    targets = defaultdict(set)
    for action, _, region in selected or ():
        targets[action].add(region)
    coverage = []
    for action in sorted(targets):
        regions = [r for r in REGIONS if r in targets[action]]
        groups = {r: holders[action, r] for r in regions}
        coverage.append(
            {
                "action": action,
                "regions": regions,
                "holders": len(set.intersection(*groups.values())),
                "by_region": {r: len(ids) for r, ids in groups.items()},
            }
        )
    return {
        "size": len(cohort),
        "actions": counts,
        "coverage": coverage,
        "small": len(cohort) < 5,
        "criterion": "同部门、同岗位、同区域的其他在职员工，按本区持有能力去重计数",
    }
