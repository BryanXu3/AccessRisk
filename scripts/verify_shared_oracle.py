"""Check the frozen shared-role experiment with dated column sets and a cost histogram."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

from accessrisk import enterprise_fixture as source

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "web/shared-review-data.js"
ACTIONS = ("order_lookup", "order_summary", "order_export", "phone_plain")
CASES = ("base", "duty", "split", "expiry")
DAYS = range(1, 31)
BINDINGS = {
    "E103": "历史客服组",
    "E105": "直接授权",
    "E106": "华东老客服组",
    "E107": "直接授权",
    "E108": "旧岗权限组",
    "E109": "直接授权",
    "E110": "华东老客服组",
    "E111": "直接授权",
}
type Rights = frozenset[tuple[int, str, str, str]]
type Signature = tuple[tuple[int, int], ...]
type Histogram = dict[tuple[int, int], tuple[int, Signature]]


def _same(actual, expected, path: str) -> None:
    if type(actual) is not type(expected):
        raise ValueError(f"{path} expected {type(expected).__name__}, got {type(actual).__name__}")
    if isinstance(expected, dict):
        if actual.keys() != expected.keys():
            raise ValueError(f"{path} unexpected or missing keys {actual.keys() ^ expected.keys()}")
        for k, value in expected.items():
            _same(actual[k], value, f"{path}.{k}")
    elif isinstance(expected, (list, tuple)):
        if len(actual) != len(expected):
            raise ValueError(f"{path} expected {len(expected)} elements, got {len(actual)}")
        for i, value in enumerate(expected):
            _same(actual[i], value, f"{path}[{i}]")
    elif actual != expected:
        raise ValueError(f"{path} expected {expected!r}, got {actual!r}")


def read_snapshot(path: Path = SNAPSHOT) -> dict:
    prefix = "window.SHARED_REVIEW="
    text = path.read_bytes().decode("utf-8")
    if not text.startswith(prefix) or not text.endswith(";\n"):
        raise ValueError("Unexpected shared snapshot wrapper")
    data = json.loads(text[len(prefix) : -2])
    body = json.dumps(
        data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    if text != prefix + body + ";\n":
        raise ValueError("Noncanonical shared snapshot")
    return data


def _powerset(values):
    for size in range(len(values) + 1):
        yield from combinations(values, size)


def _code(actions) -> int:
    return sum(1 << ACTIONS.index(a) for a in set(actions))


def _columns() -> dict[str, set[str]]:
    _same(source.AS_OF.isoformat(), "2026-12-13", "fixture.date")
    for key, direct, inherited in (
        ("order_admin", ["order_export", "phone_plain"], ["orders", "board"]),
        ("orders", ["order_lookup"], []),
        ("board", ["order_summary"], []),
    ):
        _same(sorted(source.ROLES[key]["actions"]), direct, f"{key}.actions")
        _same(sorted(source.ROLES[key]["includes"]), sorted(inherited), f"{key}.includes")

    catalog = json.loads((ROOT / "src/accessrisk/enterprise_catalog.json").read_bytes())
    assets = {r["id"]: r["fields"] for r in catalog["assets"]}
    actions = {r["id"]: r for r in catalog["actions"]}
    columns = {}
    for action, size in zip(ACTIONS, (6, 3, 4, 2), strict=True):
        asset, names = source.PERMITTED_FIELDS[action].split(":")
        rule = actions[action]
        _same(rule["asset"], asset, action)
        projected = assets[asset] if rule["columns"] == "*" else rule["columns"]
        _same(sorted(projected), sorted(names.split()), action)
        columns[action] = {f"{asset}.{name}" for name in projected if name in assets[asset]}
        _same(len(columns[action]), size, action)
    return columns


@dataclass
class Policy:
    person: dict
    required: Rights
    allowed: Rights
    fixed: Rights


def _dated(columns, actions, area, days=DAYS) -> Rights:
    return frozenset((d, area, a, f) for d in days for a in actions for f in columns[a])


def _policies(columns: dict) -> list[Policy]:
    bindings = []
    fixed = []
    for pid, employee in sorted(source.PEOPLE.items()):
        for grant in employee["grants"]:
            days = [d for d in DAYS if grant["start"] <= d - 1 < grant["end"]]
            if not days:
                continue
            area = employee["region"] if grant["scope"] == "home" else grant["scope"]
            if grant["role"] == "order_admin":
                _same((area, days), ("east", list(DAYS)), f"{pid}.shared")
                bindings.append((pid, grant["path"]))
            elif pid in BINDINGS:
                _same(
                    (pid, area, grant["role"], grant["path"]),
                    ("E108", "south", "orders", "华南派单组"),
                    "fixed",
                )
                fixed.append(
                    (pid, _dated(columns, source.ROLES[grant["role"]]["actions"], area, days))
                )
    _same(bindings, list(BINDINGS.items()), "bindings")
    _same(fixed, [("E108", _dated(columns, ["order_lookup"], "south"))], "fixed")
    other_grants = dict(fixed)

    result = []
    for pid, _ in bindings:
        employee = source.PEOPLE[pid]
        region = employee["region"]
        kind = {"active": "service", "moved": "moved", "left": "left"}[employee["status"]]
        expected_kind = {"E108": "moved", "E109": "left"}.get(pid, "service")
        _same(kind, expected_kind, f"{pid}.kind")
        _same(region, "south" if kind == "moved" else "east", f"{pid}.home")
        duty = source.DUTIES[employee["duty"]]
        _same(duty["nationwide"], False, f"{pid}.scope")
        _same(duty["days"], 0 if kind == "left" else 30, f"{pid}.days")
        _same(duty["needs"], [] if kind == "left" else ["order_lookup"], f"{pid}.needs")
        _same(duty["optional"], [] if kind == "left" else ["order_summary"], f"{pid}.optional")
        need = _dated(columns, duty["needs"], region)
        cap = need | _dated(columns, duty["optional"], region)
        required = _code(a for _, area, a, _ in need if area == "east")
        allowed = _code(a for _, area, a, _ in cap if area == "east")
        _same((required, allowed), (1, 3) if kind == "service" else (0, 0), pid)
        person = {"id": pid, "kind": kind, "required": required, "allowed": allowed, "backup": 0}
        result.append(Policy(person, need, cap, other_grants.get(pid, frozenset())))
    return result


def _measure(policy: Policy, rights: Rights) -> dict:
    actual = policy.fixed | rights
    gaps = policy.required - actual

    def snapshot(day):
        return _code(a for d, area, a, _ in actual if d == day and area == "east")

    return {
        "start": snapshot(1),
        "end": snapshot(30),
        "outside": len(actual - policy.allowed),
        "missing": len(gaps),
        "optional": len((actual & policy.allowed) - policy.required),
        "first": min((day for day, *_ in gaps), default=None),
    }


def _extend(states: Histogram, candidates: dict) -> Histogram:
    # Future choices depend only on the shared template. Count all prefixes within
    # a cost bucket, retaining its smallest signature for deterministic reconstruction.
    updated = {}
    for (drop, add), row in candidates.items():
        if row["outside"] or row["missing"]:
            continue
        for (edits, optional), (count, signature) in states.items():
            key = edits + drop + add.bit_count(), optional + row["optional"]
            current = signature + ((drop, add),)
            n, best = updated.get(key, (0, current))
            updated[key] = (n + count, min(best, current))
    return updated


def _plan(mask: int, rows: list) -> dict:
    first = min((r["first"] for r in rows if r["first"] is not None), default=None)
    edits = 4 - mask.bit_count() + sum((not r["keep"]) + r["add"].bit_count() for r in rows)
    totals = {k: sum(r[k] for r in rows) for k in ("outside", "missing", "optional")}
    return dict(mask=mask, rows=rows, edits=edits, first=first, **totals)


def _best(states: Histogram, mask: int, candidates: list, *, least: bool):
    if not states:
        return None
    score = min(states, key=lambda k: k[::-1] if least else k)
    _, signature = states[score]
    rows = [table[choice] for table, choice in zip(candidates, signature, strict=True)]
    return _plan(mask, rows)


def _winner(templates: list, name: str) -> dict:
    # Signatures are already minimal within each mask. Distinct masks break the remaining ties.
    order = ("edits", "optional", "mask") if name == "cheap" else ("optional", "edits", "mask")
    return min((t[name] for t in templates if t[name]), key=lambda p: tuple(p[k] for k in order))


def _case(key: str, policies: list[Policy], east: dict, base: dict | None, stats: dict) -> dict:
    if key != "base":
        backup = 3 if key == "expiry" else 0
        dispatch = {
            "id": "E901",
            "kind": "dispatcher",
            "required": 5,
            "allowed": 7,
            "backup": backup,
        }
        temporary = frozenset(item for item in east["order_export"] if item[0] <= backup)
        need = east["order_lookup"] | east["order_export"]
        policies = [*policies, Policy(dispatch, need, need | east["order_summary"], temporary)]

    # Measure each distinct effective field set once, even when several grants reach it.
    profiles = [
        {
            frozenset(s): _measure(policy, frozenset().union(*(east[a] for a in s)))
            for s in _powerset(ACTIONS)
        }
        for policy in policies
    ]
    narrow = ACTIONS[:3] if key == "split" else ACTIONS[:2]
    templates = []
    for shared in sorted(_powerset(ACTIONS), key=_code):
        if not shared:
            continue
        mask = _code(shared)
        tables = [{} for _ in policies]
        for grants in _powerset(("order_admin", *narrow)):
            keep = "order_admin" in grants
            added = set(grants) - {"order_admin"}
            effective = frozenset(shared if keep else ()) | added
            add = _code(added)
            for table, profile, policy in zip(tables, profiles, policies, strict=True):
                row = dict(id=policy.person["id"], keep=keep, add=add, **profile[effective])
                table[(int(not keep), add)] = row
                stats["binding_candidates"] += 1

        states = {(len(ACTIONS) - len(shared), 0): (1, ())}
        for table in tables:
            states = _extend(states, table)
        stats["feasible_assignments"] += sum(n for n, _ in states.values())
        stats["feasible_templates"] += bool(states)
        templates.append(
            {
                "mask": mask,
                "raw": _plan(mask, [t[0, 0] for t in tables]),
                "cheap": _best(states, mask, tables, least=False),
                "least": _best(states, mask, tables, least=True),
            }
        )
        if mask == 15:
            off = _plan(mask, [t[1, 0] for t in tables])
        if base and mask == base["mask"]:
            choices = {r["id"]: (int(not r["keep"]), r["add"]) for r in base["rows"]}
            reused = _plan(
                mask,
                [
                    t[choices.get(p.person["id"], (0, 0))]
                    for t, p in zip(tables, policies, strict=True)
                ],
            )

    least = _winner(templates, "least")
    plans = {
        "original": templates[-1]["raw"],
        "local": templates[-1]["cheap"],
        "cheap": _winner(templates, "cheap"),
        "least": least,
        "reused": reused if base else least,
        "off": off,
    }
    return {
        "key": key,
        "people": [p.person for p in policies],
        "templates": templates,
        "plans": plans,
    }


def verify(study: dict) -> dict:
    columns = _columns()
    east = {a: _dated(columns, [a], "east") for a in ACTIONS}
    policies = _policies(columns)
    stats = {"binding_candidates": 0, "feasible_assignments": 0, "feasible_templates": 0}
    if type(study) is not dict or type(study.get("cases")) is not list:
        raise ValueError("Expected a study with a cases array")
    _same(len(study["cases"]), len(CASES), "cases.length")
    expected = []
    for key, received in zip(CASES, study["cases"], strict=True):
        fp = received.get("fingerprint") if isinstance(received, dict) else None
        if not isinstance(fp, str) or not re.fullmatch("[0-9a-f]{64}", fp):
            raise ValueError(f"{key}.fingerprint expected 64 lowercase hexadecimal characters")
        base = expected[0]["plans"]["least"] if expected else None
        expected.append(dict(fingerprint=fp, **_case(key, policies, east, base, stats)))
    _same(
        study,
        {
            "schema": "shared-role/1",
            "synthetic": True,
            "as_of": "2026-12-13",
            "horizon": 30,
            "cases": expected,
        },
        "study",
    )
    slots = [plan for c in expected for plan in c["plans"].values()]
    slots.extend(t[k] for c in expected for t in c["templates"] for k in ("raw", "cheap", "least"))
    return dict(
        cases=len(expected),
        templates=sum(len(c["templates"]) for c in expected),
        **stats,
        plans=sum(p is not None for p in slots),
        nulls=slots.count(None),
        rows=sum(len(p["rows"]) for p in slots if p),
    )


if __name__ == "__main__":
    print(json.dumps(verify(read_snapshot()), sort_keys=True))
