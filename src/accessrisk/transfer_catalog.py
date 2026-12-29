"""An explicit contract between duty owners and a separate role inventory."""

from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy
from functools import cache

from .enterprise_catalog import build_catalog
from .enterprise_fixture import CONFLICTS, DUTIES, PERMITTED_FIELDS, REGIONS, ROLES
from .enterprise_iam import expand_roles
from .projection_contracts import check_actions

CATALOG_SCHEMA = "transition-catalog/1"
_CODE = r"[A-Za-z][A-Za-z0-9_-]{0,31}"
LIMITS = {"regions": 16, "systems": 32, "fields": 256, "actions": 64, "roles": 64, "duties": 64}


def _approved(code):
    table, columns = PERMITTED_FIELDS[code].split(":")
    return {"action": code, "fields": [f"{table}.{column}" for column in columns.split()]}


def default_catalog() -> dict:
    """Rebuild the retail example from independent approvals and observed projections."""
    raw = build_catalog()
    issues = check_actions(raw)
    return {
        "schema": CATALOG_SCHEMA,
        "revision": "retail-v1",
        "regions": dict(REGIONS),
        "systems": {row["id"]: row["title"] for row in raw["systems"]},
        "fields": {row["id"]: row["title"] for row in raw["fields"]},
        "actions": {
            row["id"]: {
                "title": row["title"],
                "system": row["system"],
                "complete": row["complete"] and not issues.get(row["id"]),
                "fields": row["fields"],
            }
            for row in raw["actions"]
        },
        "roles": deepcopy(ROLES),
        "duties": {
            code: {
                "title": row["title"],
                "purpose": row["purpose"],
                "nationwide": row["nationwide"],
                "max_days": row["days"],
                "needs": [_approved(key) for key in row["needs"]],
                "optional": [_approved(key) for key in row["optional"]],
            }
            for code, row in DUTIES.items()
            if row["needs"]
        },
        "conflicts": [list(pair) for pair in sorted(CONFLICTS)],
    }


def digest(obj: dict) -> str:
    encoded = json.dumps(
        obj, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def require(condition, code):
    if not condition:
        raise ValueError(code)


def record(data, columns):
    require(type(data) is dict and data.keys() == set(columns.split()), "record_keys")


def code(value):
    return type(value) is str and bool(re.fullmatch(_CODE, value))


def _label(value, limit=80):
    require(
        type(value) is str and 0 < len(value) <= limit and value.strip() and value.isprintable(),
        "catalog_label",
    )


def _references(values, registry, *, required=False):
    require(type(values) is list and int(required) <= len(values) <= 64, "catalog_list")
    require(all(type(key) is str and key in registry for key in values), "catalog_reference")
    require(len(set(values)) == len(values), "duplicate_reference")


def _rules(rules, catalog, *, required):
    require(type(rules) is list and int(required) <= len(rules) <= 64, "duty_items")
    items = set()
    for rule in rules:
        record(rule, "action fields")
        action = rule["action"]
        require(code(action) and action in catalog["actions"], "duty_action")
        # Owners may require fewer columns, or still require a recently removed column.
        _references(rule["fields"], catalog["fields"], required=True)
        for field in rule["fields"]:
            require((action, field) not in items, "duplicate_duty_item")
            items.add((action, field))
    return items


def _roles(catalog):
    roles = catalog["roles"]
    for role in roles.values():
        record(role, "title actions includes")
        _label(role["title"])
        _references(role["actions"], catalog["actions"])
        _references(role["includes"], roles)

    # Bound the number of inheritance paths before materializing any of them.
    active = set()

    @cache
    def count(key):
        require(key not in active, "role_cycle")
        active.add(key)
        role = roles[key]
        size = len(role["actions"]) + sum(count(k) for k in role["includes"])
        active.remove(key)
        require(0 < size <= 128, "role_paths")
        return size

    for key in roles:
        count(key)
    return expand_roles(roles, catalog["actions"])


def validate_catalog(catalog: dict) -> dict:
    """Return role expansion without modifying the caller's revision or its digest."""
    record(catalog, "schema revision regions systems fields actions roles duties conflicts")
    require(catalog["schema"] == CATALOG_SCHEMA and code(catalog["revision"]), "catalog_version")
    for table, maximum in LIMITS.items():
        mapping = catalog[table]
        require(type(mapping) is dict and 0 < len(mapping) <= maximum, "catalog_size")
        for key, value in mapping.items():
            if table == "fields":
                require(type(key) is str and re.fullmatch(rf"{_CODE}\.{_CODE}", key), "field_id")
            else:
                require(code(key), "catalog_id")
            if table in ("regions", "systems", "fields"):
                _label(value)
    require("all" not in catalog["regions"], "reserved_region")
    for action in catalog["actions"].values():
        record(action, "title system complete fields")
        _label(action["title"])
        require(code(action["system"]) and action["system"] in catalog["systems"], "action_system")
        require(type(action["complete"]) is bool, "action_evidence")
        _references(action["fields"], catalog["fields"], required=True)
    for duty in catalog["duties"].values():
        if type(duty) is dict and "max_days" in duty:
            record(duty, "title purpose nationwide needs optional max_days")
            require(type(duty["max_days"]) is int and 1 <= duty["max_days"] <= 36500, "duty_term")
        else:
            record(duty, "title purpose nationwide needs optional")
        _label(duty["title"])
        _label(duty["purpose"], 240)
        require(type(duty["nationwide"]) is bool, "duty_scope")
        needs = _rules(duty["needs"], catalog, required=True)
        optional = _rules(duty["optional"], catalog, required=False)
        require(not (needs & optional), "overlapping_duty_items")
    conflicts = catalog["conflicts"]
    require(type(conflicts) is list and len(conflicts) <= 64, "catalog_conflicts")
    seen = set()
    for pair in conflicts:
        require(type(pair) is list and len(pair) == 2, "conflict_pair")
        _references(pair, catalog["actions"])
        key = frozenset(pair)
        require(key not in seen, "duplicate_conflict")
        seen.add(key)
    return _roles(catalog)


def validate_request(request: dict, catalog: dict) -> None:
    record(request, "subject horizon verified posts sources template")
    require(code(request["subject"]), "subject")
    require(type(request["verified"]) is bool, "verification")
    require(type(request["horizon"]) is int and 1 <= request["horizon"] <= 366, "horizon")
    candidates = set()
    for table in ("posts", "sources"):
        rows = request[table]
        require(type(rows) is list and len(rows) <= 64, "record_count")
        seen = set()
        for row in rows:
            if table == "posts":
                record(row, "id duty region start end")
                require(code(row["duty"]) and row["duty"] in catalog["duties"], "duty")
                require(code(row["region"]) and row["region"] in catalog["regions"], "region")
            else:
                record(row, "id role scope via mode start end")
                require(code(row["role"]) and row["role"] in catalog["roles"], "role")
                require(
                    code(row["scope"]) and row["scope"] in (*catalog["regions"], "all"), "scope"
                )
                require(row["via"] in ("direct", "group"), "assignment_type")
                require(row["mode"] in ("fixed", "held", "candidate"), "assignment_mode")
            require(code(row["id"]) and row["id"] not in seen, "record_id")
            seen.add(row["id"])
            if row.get("mode") == "candidate":
                candidates.add(row["id"])
            start, end = row["start"], row["end"]
            require(
                type(start) is int and type(end) is int and -36500 <= start < end <= 36500, "window"
            )
            require(row.get("mode") != "held" or start <= 0, "future_held")
    _references(request["template"], candidates)
