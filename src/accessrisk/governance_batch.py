"""Synthetic current-state inventory, human review queue and source-removal simulation."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from .enterprise_catalog import build_catalog
from .enterprise_fixture import AS_OF, CONFLICTS, PERMITTED_FIELDS, REGIONS, ROLES
from .enterprise_iam import approved, atoms, expand_roles
from .governance_intake import (
    DEPARTMENTS,
    JOBS,
    SEED,
    SIZE,
    export_sample,
    load_sample,
)
from .projection_contracts import check_actions

FLAGS = {
    "left": "离职残留",
    "sod": "同区职责冲突",
    "observed": "越界能力近期有成功操作",
    "outside": "超出批准范围",
    "unknown": "元数据不全",
    "missing": "当前任务缺口",
    "expiring": "授权提前到期",
    "overhang": "代班结束后仍可访问",
    "gap": "操作日志缺口",
    "idle": "长期未使用",
    "duplicate": "授权来源有重叠",
}
PRIORITIES = {"P0": "优先核实", "P1": "核对边界", "P2": "常规复核", "none": "未触发"}
SCHEMA = "governance-batch/1"


def _union(groups):
    return set().union(*groups)


def _baseline_inputs(records):
    """No duty, event, policy, department history or reference label enters either heuristic."""
    for employee in records:
        primary = employee["posts"][0]
        yield {
            "cohort": (primary["dept"], primary["job"]),
            "employed": employee["status"] != "left",
            "roles": {g["role"] for g in employee["grants"] if g["start"] <= 0 < g["end"]},
            "last_login": min((e["age"] for e in employee["logins"]), default=None),
        }


def _baselines(inputs):
    cohorts = defaultdict(Counter)
    sizes = Counter()
    for item in inputs:
        if item["employed"] and item["roles"]:
            cohorts[item["cohort"]].update(item["roles"])
            sizes[item["cohort"]] += 1
    for item in inputs:
        key = item["cohort"]
        votes = cohorts[key].copy()
        exclude = item["employed"] and bool(item["roles"])
        if exclude:
            votes.subtract(item["roles"])
        role = min((r for r in votes if votes[r]), key=lambda r: (-votes[r], r), default=None)
        yield {
            "login_days": item["last_login"],
            "peer_role": role,
            "peer_votes": votes[role],
            "peer_n": sizes[key] - exclude,
        }


def _since(intervals):
    start = 0
    for begin, end in sorted(intervals, key=lambda v: -v[1]):
        if end < start:
            break
        start = min(start, begin)
    return start


def _system_login(grants, logins, coverage, role_systems):
    windows = {w["system"]: w["login_days"] for w in coverage}
    records = []
    systems = sorted(
        {s for g in grants if g["start"] <= 0 < g["end"] for s in role_systems[g["role"]]}
    )
    for system in systems:
        intervals = [(g["start"], g["end"]) for g in grants if system in role_systems[g["role"]]]
        days = -_since(intervals)
        last = min(
            (e["age"] for e in logins if e["system"] == system and e["age"] <= days), default=None
        )
        if last is not None and last < 90:
            state = "recent"
        elif windows[system] < 90:
            state = "gap"
        elif days < 90:
            state = "new"
        else:
            state = "stale"
        records.append(
            {
                "system": system,
                "age": last,
                "coverage": windows[system],
                "days": days,
                "state": state,
            }
        )
    states = {s["state"] for s in records}
    status = "recent" if states else "none"
    if "stale" in states:
        status = "stale"
    elif states & {"new", "gap"}:
        status = "unknown"
    return {"login_systems": records, "system_login": status}


def _usage(events, coverage, grants, rights, actions, seasonal_regions):
    """Check use by action and area without access to required or permitted fields."""
    coverage = {e["system"]: e["days"] for e in coverage}
    today = {(a, r) for a, _, r in rights}
    history = defaultdict(list)
    for g, cells in grants:
        for pair in {(a, r) for a, _, r in cells}:
            history[pair].append((g["start"], g["end"]))
    latest = {}
    gaps = set()
    idle = None
    pending = False
    for a, r in sorted(today):
        since = _since(history[a, r])
        age = min(
            (
                e["age"]
                for e in events
                if e["action"] == a
                and e["region"] == r
                and e["result"] == "success"
                and e["age"] <= -since
            ),
            default=None,
        )
        latest[a, r] = age
        # Operating calendar for the year-end standby cohort, independent of grant policy.
        annual = r in seasonal_regions and a in {"cash_reconcile", "pay_approve"}
        threshold = 365 if annual else 90
        if age is not None and age < threshold:
            continue
        system = actions[a]["system"]
        if coverage[system] < threshold:
            gaps.add(system)
        elif -since < threshold:
            pending = True
        elif idle is None:
            idle = {"action": a, "region": r, "age": age, "threshold": threshold}

    detail = {"action_idle": "used" if today else "none"}
    if gaps or pending:
        detail["action_idle"] = "unknown"
    if gaps:
        detail["gaps"] = sorted(gaps)
    if idle:
        detail["action_idle"] = "idle"
        detail["idle"] = idle
    return detail, latest


def _evidence(person, extra, projections, latest):
    detail = {}
    if extra:
        # A use before the latest staffing transition cannot establish use in the new job.
        change = max(n for p in person["posts"] for n in (p["start"], p["end"]) if n <= 0)

        def eligible(cell):
            a, field, r = cell
            if field not in projections[a]["fields"]:
                return None
            n = latest[a, r]
            return n if n is not None and n < 90 and n <= -change else None

        a, f, r = cell = min(extra, key=lambda cell: (eligible(cell) is None, eligible(cell), cell))
        detail["evidence"] = {"action": a, "field": f, "region": r, "age": eligible(cell)}
    return detail


def _loss_windows(selected, active, deadlines, indexes):
    """For each required atom, compare the last covered day with and without one source."""
    grant, cells = selected
    windows = defaultdict(list)
    for cell in cells & deadlines.keys():
        # No future starts. Today's tasks and paths shrink monotonically until their ends.
        other_end = max(
            (
                other["end"]
                for other, rights in active
                if other["source"] != grant["source"] and cell in rights
            ),
            default=0,
        )
        end = min(grant["end"], deadlines[cell])
        if other_end < end:
            windows[other_end, end].append(indexes[cell])
    return [
        {"start": a, "end": b, "items": sorted(items)} for (a, b), items in sorted(windows.items())
    ]


def _conflict_regions(rights):
    pairs = {(a, r) for a, _, r in rights}
    return [r for r in REGIONS if any((a, r) in pairs and (b, r) in pairs for a, b in CONFLICTS)]


def _review(person, baseline, actions, roles, projections, indexes):
    if any(row["start"] > 0 for row in (*person["posts"], *person["grants"])):
        raise ValueError("Future starts require a separate schedule")
    primary = person["posts"][0]
    tasks = [(p["end"], *approved(p)) for p in person["posts"] if p["start"] <= 0 < p["end"]]
    needs = _union(n for _, n, _ in tasks)
    deadlines = {cell: max(end for end, n, _ in tasks if cell in n) for cell in needs}
    allowed = _union(t for _, _, t in tasks)
    history = [
        (
            g,
            atoms(
                actions,
                roles[g["role"]]["effective"],
                list(REGIONS) if g["scope"] == "all" else [g["scope"]],
            ),
        )
        for g in person["grants"]
    ]
    active = [(g, cells) for g, cells in history if g["start"] <= 0 < g["end"]]
    counts = Counter(cell for _, cells in active for cell in cells)
    held = set(counts)
    missing = needs - held
    extra = held - allowed
    unknown = any(not roles[g["role"]]["complete"] for g, _ in active)
    grants = []
    for g, cells in active:
        solo = {cell for cell in cells if counts[cell] == 1}
        grants.append(
            {k: g[k] for k in ("source", "via", "role", "scope", "start", "end")}
            | {
                "remaining": len(cells) - len(solo),
                "lost": len(solo & needs),
                "outside": len(cells & extra),
                "impact": None
                if unknown
                else _loss_windows((g, cells), active, deadlines, indexes),
            }
        )
    # Starts are on or before the snapshot. Only ends can change the bounds from now on.
    expiring, overhang = set(), set()
    ends = {g["end"] for g, _ in active} | {end for end, _, _ in tasks}
    for day in sorted(d for d in ends if d < primary["end"]):
        future = _union(cells for g, cells in active if day < g["end"])
        needed = _union(n for end, n, _ in tasks if day < end)
        ceiling = _union(t for end, _, t in tasks if day < end)
        expiring.update((needed & held) - future)
        overhang.update((future & allowed) - ceiling)
    seasonal_regions = {
        p["region"] for p in person["posts"] if p["job"] == "standby" and p["start"] <= 0 < p["end"]
    }
    details, latest = _usage(
        person["events"], person["coverage"], history, held, actions, seasonal_regions
    )
    details.update(_evidence(person, extra, projections, latest))
    conflicts = _conflict_regions(held)
    if conflicts:
        details["sod"] = conflicts
    # Hypothetical task completion and incompatible tasks are separate from actual holdings.
    if not unknown:
        goal = [r for r in _conflict_regions(held | needs) if r not in conflicts]
        if goal:
            details["goal_sod"] = goal
        if task_conflicts := _conflict_regions(needs):
            details["task_sod"] = task_conflicts
    tests = {
        "left": person["status"] == "left" and active,
        "sod": conflicts,
        "observed": details.get("evidence", {}).get("age") is not None,
        "outside": extra,
        "unknown": unknown,
        "missing": missing,
        "expiring": expiring,
        "overhang": overhang,
        "gap": "gaps" in details,
        "idle": "idle" in details,
        "duplicate": any(g["remaining"] for g in grants),
    }
    flags = [code for code in FLAGS if tests[code]]
    priority = "none"
    if flags:
        priority = (
            "P0"
            if flags[0] in {"left", "sod", "observed"}
            else "P2"
            if flags[0] in {"gap", "idle", "duplicate"}
            else "P1"
        )
    return {
        "id": person["id"],
        "status": person["status"],
        "dept": primary["dept"],
        "job": primary["job"],
        "region": primary["region"],
        "priority": priority,
        "flags": flags,
        "posts": person["posts"],
        "grants": grants,
        "outside": len(extra),
        "missing": len(missing),
        "expiring": len(expiring),
        "overhang": len(overhang),
        "denied": sum(e["result"] == "denied" for e in person["events"]),
        "login_30d": len({e["age"] for e in person["logins"] if e["age"] < 30}),
        "success_days": min(
            (e["age"] for e in person["events"] if e["result"] == "success"), default=None
        ),
        "evaluated": person["status"] != "left" and bool(active) and not unknown,
        **baseline,
        **details,
    }


def _examples(rows):
    found = {}
    for row in rows:
        roles = {g["role"] for g in row["grants"]}
        flags = row["flags"]
        eligible = row["evaluated"]
        tests = {
            "majority": eligible
            and row["outside"]
            and row["job"] == "agent"
            and len(row["grants"]) == 1
            and row["peer_votes"] * 2 > row["peer_n"]
            and roles == {row["peer_role"]},
            "frequent": eligible
            and row["outside"]
            and row["login_days"] is not None
            and row["login_days"] <= 2
            and row["login_30d"] >= 10
            and "observed" in flags
            and len(row["grants"]) == 1,
            "seasonal": eligible
            and row["job"] == "standby"
            and not flags
            and row["login_days"] is not None
            and row["login_days"] >= 90
            and row["success_days"] is not None
            and row["success_days"] >= 90,
            "multi": eligible
            and not row["outside"]
            and not row["missing"]
            and not row.get("sod")
            and len({p["dept"] for p in row["posts"] if p["end"] > 0}) > 1
            and len({p["region"] for p in row["posts"] if p["end"] > 0}) > 1,
            "moved": eligible
            and row["status"] == "moved"
            and any(
                g["start"] < row["posts"][0]["start"]
                and g["scope"] not in ("all", row["region"])
                and g["outside"]
                for g in row["grants"]
            ),
            "left": "left" in flags,
            "group": eligible
            and len(row["grants"]) == 2
            and not row["outside"]
            and not row["missing"]
            and any(
                g["via"] == "direct"
                and g["remaining"]
                and any(
                    h["via"] == "group" and h["scope"] == g["scope"] and h["role"] == g["role"]
                    for h in row["grants"]
                )
                for g in row["grants"]
            ),
            "duration": eligible
            and flags == ["duplicate"]
            and len(row["grants"]) == 2
            and any(not g["lost"] and g["impact"] for g in row["grants"]),
            "goal": eligible and flags == ["missing"] and row.get("goal_sod"),
        }
        for key, applies in tests.items():
            if applies and key not in found:
                found[key] = row["id"]
                break
    return found


def _inventory(records, seed):
    catalog = build_catalog()
    if any(check_actions(catalog).values()):
        raise ValueError("Review the changed field protection requirements before batch analysis")
    actions = {a["id"]: a for a in catalog["actions"]}
    roles = expand_roles(ROLES, actions)
    projections = json.loads(Path(__file__).with_name("operation_projections_v1.json").read_text())
    role_systems = {
        key: {actions[a]["system"] for a in role["effective"]} for key, role in roles.items()
    }
    baselines = _baselines(list(_baseline_inputs(records)))
    # Store each policy atom once. Impact windows contain indexes, never business values.
    policy = set()
    for code, spec in PERMITTED_FIELDS.items():
        asset, names = spec.split(":")
        policy.update((code, f"{asset}.{name}", r) for name in names.split() for r in REGIONS)
    indexes = {cell: i for i, cell in enumerate(sorted(policy))}
    rows = []
    for person, baseline in zip(records, baselines, strict=True):
        baseline.update(
            _system_login(person["grants"], person["logins"], person["coverage"], role_systems)
        )
        rows.append(_review(person, baseline, actions, roles, projections, indexes))
    counts = Counter(row["priority"] for row in rows)
    flags = Counter(flag for row in rows for flag in row["flags"])
    totals = {
        name: sum(len(e[name]) for e in records)
        for name in ("posts", "grants", "events", "logins", "coverage")
    }
    totals.update(
        people=len(rows),
        active_grants=sum(len(row["grants"]) for row in rows),
        queued=len(rows) - counts["none"],
        multi=sum(any(p["kind"] == "relief" for p in e["posts"]) for e in records),
        moved=sum(r["status"] == "moved" for r in rows),
        departed=sum(r["status"] == "left" for r in rows),
    )
    return {
        "schema": SCHEMA,
        "as_of": AS_OF.isoformat(),
        "seed": seed,
        "synthetic": True,
        "policy_atoms": [list(cell) for cell in indexes],
        "totals": totals,
        "labels": {
            "departments": DEPARTMENTS.copy(),
            "jobs": JOBS.copy(),
            "flags": FLAGS.copy(),
            "priorities": PRIORITIES.copy(),
        },
        "priorities": {k: counts[k] for k in PRIORITIES},
        "flags": {k: flags[k] for k in FLAGS},
        "examples": _examples(rows),
        "people": sorted(rows, key=lambda row: (row["priority"], row["id"])),
    }


def build_batch(*, size=SIZE, seed=SEED, directory: Path | None = None):
    """Return the complete synthetic roster and queue, without evaluation labels."""
    if directory is not None:
        return _inventory(load_sample(directory, size=size, seed=seed), seed)
    with TemporaryDirectory() as base:
        target = Path(base) / "sample"
        export_sample(target, size=size, seed=seed)
        return _inventory(load_sample(target, size=size, seed=seed), seed)
