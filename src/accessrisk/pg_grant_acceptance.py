"""Compare a fixed, synthetic approval with measured PostgreSQL SELECT outcomes."""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass

COLUMNS = ("order_id", "region", "phone", "state", "case_status", "service", "control_only")
REGIONS = ("east", "south", "west", "north")
APPROVED = frozenset(("east", c) for c in COLUMNS[:-1])


@dataclass(frozen=True)
class Scenario:
    key: str
    title: str
    expected: str = "approved"


SCENARIOS = (
    Scenario("matched", "华东六列按需开放"),
    Scenario("missing_column", "少开服务类型"),
    Scenario("wide_rows", "行策略放宽到四区"),
    Scenario("table_grant", "整表授权带出控制列"),
    Scenario("inherited", "继承组带出更多列与区域"),
    Scenario("residual", "撤掉直授后组路径仍在", "none"),
    Scenario("no_policy", "启用行安全但未配置策略"),
    Scenario("bad_mask", "同名掩码列返回错误尾码"),
    Scenario("repaired", "修复掩码后复核"),
    Scenario("revoked", "撤销后无可达路径", "none"),
)


def check_approval():
    """Bind the fixed downstream contract to the current dry-run, without taking SQL input."""
    from .enterprise_fixture import PERMITTED_FIELDS, defaults
    from .enterprise_fixture import REGIONS as POLICY_REGIONS
    from .governance import dataset, review
    from .governance_flow import simulate

    _, company = dataset()
    original = review(company, defaults()["wide"]["input"])
    plan = original["facts"]["solution"]["plans"][0]
    selection = {
        "mode": "request",
        "subject": "E101",
        "roles": ["orders"],
        "scope": "home",
        "days": 30,
        "remove": [],
    }
    result = review(company, selection)
    fields = sorted(f"order_masked.{name}" for name in COLUMNS[:-1])
    required = [{"action": "order_lookup", "region": "east", "fields": fields}]
    if not (
        set(POLICY_REGIONS) == set(REGIONS)
        and PERMITTED_FIELDS["order_lookup"] == "order_masked:" + " ".join(COLUMNS[:-1])
        and original["decision"]["code"] == "narrow"
        and original["input"]["subject"] == "E101"
        and plan["roles"] == ["orders"]
        and plan["days"] == 30
        and plan["areas"] == ["east"]
        and result["decision"]["code"] == "ready"
        and result["sets"]["required"] == result["sets"]["added"] == required
    ):
        raise ValueError("The approval contract has changed")
    flow = simulate(company, selection, result["evidence"], "normal")
    if not flow["dry_run"] or flow["receipts"] != 1:
        raise ValueError("Expected one simulated receipt")


def _status(code: str, rows: str, token: str | None, phone: bool):
    if code == "42501" and rows == "0" and token is None:
        return "denied"
    if code == "00000" and rows == "0" and token is None:
        return "filtered"
    allowed = ("verified", "mismatch") if phone else ("seen",)
    if code == "00000" and rows == "1" and token in allowed:
        return "visible"
    raise ValueError("Unexpected PostgreSQL probe result")


def decode(raw: str) -> dict:
    """Accept only fixed status lines. None of the cell queries returns the underlying value."""
    lines = iter(raw.splitlines())
    header = next(lines, "").split("|")
    if (
        len(header) != 5 + len(COLUMNS)
        or header[0:2] != ["reader", "t"]
        or any(v not in ("t", "f") for v in header[2:])
    ):
        raise ValueError("Missing or invalid reader and ACL checks")
    table, direct, group, *columns = [v == "t" for v in header[2:]]
    if (table and not all(columns)) or (any(columns) and not columns[COLUMNS.index("region")]):
        raise ValueError("The region selector must be readable whenever a column is readable")
    cells, masks = [], []
    for i, _ in enumerate(REGIONS):
        row, mask = [], "unobserved"
        for j, column in enumerate(COLUMNS):
            line = next(lines, "")
            token = None
            if line in ("seen", "verified", "mismatch"):
                token = line
                line = next(lines, "")
            meta = line.split()
            if len(meta) != 5 or meta[:3] != ["cell", str(i), str(j)]:
                raise ValueError("Missing or reordered cell observation")
            status = _status(meta[3], meta[4], token, column == "phone")
            if (status != "denied") != columns[j]:
                raise ValueError("Effective SELECT privilege disagrees with statement status")
            row.append(status)
            if column == "phone" and status == "visible":
                mask = token
        if "visible" in row and "filtered" in row:
            raise ValueError("Inconsistent visibility within one fixture row")
        cells.append(row)
        masks.append(mask)
    if next(lines, "") != "finished" or next(lines, None) is not None:
        raise ValueError("Unfinished or unexpected probe output")
    return {
        "table_select": table,
        "direct_path": direct,
        "group_path": group,
        "column_select": columns,
        "cells": cells,
        "mask": masks,
    }


def assess(scenario: Scenario, raw: str) -> dict:
    measured = decode(raw)
    expected = APPROVED if scenario.expected == "approved" else frozenset()
    visible = set()
    states = Counter()
    for region, row in zip(REGIONS, measured["cells"], strict=True):
        for column, state in zip(COLUMNS, row, strict=True):
            states[state] += 1
            if state == "visible":
                visible.add((region, column))
    counts = {
        "expected": len(expected),
        "visible": len(visible),
        "extra": len(visible - expected),
        "missing": len(expected - visible),
        "denied": states["denied"],
        "filtered": states["filtered"],
        "bad_mask": measured["mask"].count("mismatch"),
    }
    clean = scenario.expected != "none" or not (
        measured["direct_path"] or measured["group_path"] or any(measured["column_select"])
    )
    return {
        "id": scenario.key,
        "title": scenario.title,
        "expected": scenario.expected,
        **measured,
        "counts": counts,
        "passed": visible == expected and not counts["bad_mask"] and clean,
    }


def summarize(postgres: str, observations: dict[str, str]) -> dict:
    if not re.fullmatch(r"17\.[0-9]{1,4}", postgres) or set(observations) != {
        s.key for s in SCENARIOS
    }:
        raise ValueError("Expected PostgreSQL 17 and the complete scenario set")
    cases = [assess(s, observations[s.key]) for s in SCENARIOS]
    return {
        "schema": "grant-acceptance/1",
        "synthetic": True,
        "postgres": postgres,
        "subject": "E101",
        "action": "order_lookup",
        "role": "orders",
        "asset": "order_masked",
        "days": 30,
        "home": "east",
        "columns": list(COLUMNS),
        "regions": list(REGIONS),
        "cases": cases,
        "totals": {
            "scenarios": len(cases),
            "passed": sum(row["passed"] for row in cases),
            "cells": len(cases) * len(COLUMNS) * len(REGIONS),
            **{
                key: sum(row["counts"][key] for row in cases)
                for key in ("denied", "filtered", "visible", "extra", "missing", "bad_mask")
            },
        },
    }


def encode(data: dict) -> bytes:
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return ("window.GRANT_ACCEPTANCE = " + payload + ";\n").encode()
