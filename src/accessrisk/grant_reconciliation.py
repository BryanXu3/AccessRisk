"""Compare one bound, point-in-time order projection with independent duty requirements."""

from __future__ import annotations

import re

from .enterprise_fixture import DUTIES
from .enterprise_iam import approved
from .pg_grant_acceptance import COLUMNS, REGIONS

ACTION = "order_lookup"
ASSET = "order_masked"
_BINDING = {"subject", "point", "paths"}
PROBE_FIELDS = frozenset(
    ("table_select", "direct_path", "group_path", "column_select", "cells", "mask")
)
_PHONE = COLUMNS.index("phone")


def _fields(obj, names):
    return type(obj) is dict and obj.keys() == names


def _vector(values, size):
    return type(values) is list and len(values) == size


def _bound(data):
    subject, point, paths = data["subject"], data["point"], data["paths"]
    if not (
        type(subject) is str
        and re.fullmatch("E101|P[0-9]{3}", subject)
        and subject != "P000"
        and type(point) is str
        and re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}", point)
        and _fields(paths, {"direct", "group"})
    ):
        return False
    ids = [i for i in paths.values() if i is not None]
    return all(type(i) is int and 1 <= i <= 99999 for i in ids) and len(ids) == len(set(ids))


def _requirements(duties):
    """Do not silently drop another required action or accept an empty scope."""
    if type(duties) is not list or not 1 <= len(duties) <= len(REGIONS):
        return None
    needs = set()
    for job in duties:
        if not (
            _fields(job, {"duty", "region"})
            and type(job["duty"]) is str
            and job["duty"] in DUTIES
            and type(job["region"]) is str
            and job["region"] in REGIONS
        ):
            return None
        required, _ = approved(job)
        if not required or needs & required:
            return None
        needs.update(required)
    cells = {
        (region, column)
        for region in REGIONS
        for column in COLUMNS[:-1]
        if (ACTION, f"{ASSET}.{column}", region) in needs
    }
    return cells if len(cells) == len(needs) else None


def _matrix(probe):
    """Validate the structured result of pg_grant_acceptance.decode, without using counts."""
    if not _fields(probe, PROBE_FIELDS):
        return None
    columns, rows, masks = probe["column_select"], probe["cells"], probe["mask"]
    if not (
        _vector(columns, len(COLUMNS))
        and _vector(rows, len(REGIONS))
        and _vector(masks, len(REGIONS))
        and all(type(c) is bool for c in columns)
        and type(probe["table_select"]) is bool
        and (not probe["table_select"] or all(columns))
        and (not any(columns) or columns[COLUMNS.index("region")])
    ):
        return None
    states = {}
    for region, row, mask in zip(REGIONS, rows, masks, strict=True):
        if not _vector(row, len(COLUMNS)) or ("visible" in row and "filtered" in row):
            return None
        expected = ("verified", "mismatch") if row[_PHONE] == "visible" else ("unobserved",)
        if mask not in expected:
            return None
        for name, state, readable in zip(COLUMNS, row, columns, strict=True):
            if state not in (("visible", "filtered") if readable else ("denied",)):
                return None
            states[region, name] = state
    return states


def reconcile(assignment: dict, observation: dict) -> dict:
    """Review a synthetic duty at one point. No access changes or cross-day inference.

    Both inputs independently identify subject, point and the active direct/group
    source IDs (None for absent paths). The assignment adds duties. The observation
    adds action, asset, region/column order and the decoded PostgreSQL probe.
    A match concerns required work on this projection only.
    """
    if not (
        _fields(assignment, _BINDING | {"duties"})
        and _fields(observation, _BINDING | {"action", "asset", "columns", "regions", "probe"})
        and _bound(assignment)
        and _bound(observation)
        and all(assignment[k] == observation[k] for k in _BINDING)
    ):
        return {"status": "unverified", "reason": "binding"}
    required = _requirements(assignment["duties"])
    if not required:
        return {"status": "unverified", "reason": "duty"}
    if not (
        observation["action"] == ACTION
        and observation["asset"] == ASSET
        and observation["columns"] == list(COLUMNS)
        and observation["regions"] == list(REGIONS)
    ):
        return {"status": "unverified", "reason": "projection"}
    probe = observation["probe"]
    states = _matrix(probe)
    if states is None:
        return {"status": "unverified", "reason": "probe"}
    paths = assignment["paths"]
    mismatched = any(probe[k + "_path"] is not (i is not None) for k, i in paths.items())
    unattributed = not any(paths.values()) and any(probe["column_select"])
    if mismatched or unattributed:
        return {"status": "unverified", "reason": "paths"}

    visible = {cell for cell, state in states.items() if state == "visible"}
    missing = required - visible
    extra = visible - required
    bad = {
        (r, "phone") for r, mask in zip(REGIONS, probe["mask"], strict=True) if mask == "mismatch"
    }
    return {
        "status": "mismatch" if missing or extra or bad else "match",
        "counts": {
            "required": len(required),
            "visible": len(visible),
            "missing": len(missing),
            "extra": len(extra),
            "bad_mask": len(bad),
            **{s: sum(v == s for v in states.values()) for s in ("denied", "filtered")},
            **{
                "missing_" + s: sum(states[cell] == s for cell in missing)
                for s in ("denied", "filtered")
            },
        },
        "missing": [list(cell) for cell in states if cell in missing],
        "extra": [list(cell) for cell in states if cell in extra],
        "bad_mask": [list(cell) for cell in states if cell in bad],
    }
