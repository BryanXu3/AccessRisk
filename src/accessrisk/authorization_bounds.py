"""Access-time reachability bounds over visible V3 evidence. No labels or I/O."""

from collections import defaultdict, deque

from .temporal_access import _identifier, _node_kind, _timestamp, _validate
from .v3_alignment import _bound_outcome, _decision, _validate_observation, stamp

_SOURCES = ("membership", "assigned", "permits")
_ADD = frozenset({"add"})
_REMOVE = frozenset({"remove"})
_NAMES = {"user": "员工", "group": "组", "role": "角色", "asset": "资产"}
_REASONS = {
    "coverage_gap": "三类关系的可见水位尚未全部覆盖窗口右端点。",
    "coverage_conflict": "同一来源在最近的知晓时刻给出冲突水位，无法确认覆盖。",
    "invalid_watermark": "水位超出了采集时刻，无法确认覆盖。",
    "incomplete_history": "缺少可信初始状态，无法根据部分变更还原授权。",
    "untrusted_catalog": "角色到资产的许可目录未经核实，无法解释授权路径。",
    "stable_path": "必然存在的边已经连通员工与资产，整个窗口都有一条稳定路径。",
    "disconnected": "把所有可能存在的边放在一起，员工仍无法到达资产。",
    "uncertain_path": "只有可能边构成的上界图连通，单凭上下界无法确定授权。",
}


def _visible(rows, kind, tenant, known_ms, ids):
    """Ignore other tenants and evidence that had not arrived, including future corrections."""
    for row in rows:
        if row["tenant"] != tenant or row["seen_ms"] > known_ms:
            continue
        _validate(kind, row)
        key = row["id"]
        if key in ids:
            if ids[key] != row:
                raise ValueError("Conflicting visible evidence ID.")
            continue
        ids[key] = row
        yield row


def _watermarks(rows, event_ms, upper):
    newest = {}
    for row in rows:
        source, seen = row["source"], row["seen_ms"]
        if source not in newest or seen > newest[source][0]:
            newest[source] = (seen, set())
        if seen == newest[source][0]:
            newest[source][1].add(row["through_ms"])
    missing, offsets, reason = [], {}, None
    for source in _SOURCES:
        seen, values = newest.get(source, (-1, set()))
        through = next(iter(values)) if len(values) == 1 else None
        offsets[source] = None if through is None else through - event_ms
        if through is None or through < upper or through > seen:
            missing.append(source)
            if len(values) > 1:
                reason = "coverage_conflict"
            elif through is not None and through > seen:
                reason = "invalid_watermark"
    return offsets, missing, (reason or "coverage_gap") if missing else None


def _histories(rows, event_ms, lower, upper):
    """Keep the last pre-band value per edge and all possible writes inside the band."""
    latest, initial = {}, {}
    batches = defaultdict(dict)
    for row in rows:
        time, source = row["event_ms"], row["source"]
        catalog = source == "permits"
        if time > (event_ms if catalog else upper):
            continue
        key = row["src"], row["dst"], source
        operation = _ADD if row["operation"] == "add" else _REMOVE
        if not catalog and time >= lower:
            batch = batches[time]
            batch[key] = batch.get(key, frozenset()) | operation
        elif time > latest.get(key, -1):
            latest[key], initial[key] = time, operation
        elif time == latest[key]:
            initial[key] |= operation
    return initial, batches


def _union(states, batch):
    for edge, updates in batch.items():
        # Without a prior grant, this link is absent before its first update.
        states[edge] = states.get(edge, _REMOVE) | updates


def _aliases(states, subject, asset):
    names = {subject: "员工", asset: "资产"}
    counts = defaultdict(int, user=1, asset=1)
    for node in sorted({node for src, dst, _ in states for node in (src, dst)} - names.keys()):
        kind = _node_kind(node)
        counts[kind] += 1
        names[node] = f"{_NAMES[kind]} {counts[kind]}"
    return names


def _path(adjacency, names, subject, asset):
    queue, previous = deque([subject]), {subject: None}
    while queue:
        node = queue.popleft()
        if node == asset:
            path = []
            while node is not None:
                path.append(names[node])
                node = previous[node]
            return path[::-1]
        for target in adjacency.get(node, ()):
            if target not in previous:
                previous[target] = node
                queue.append(target)
    return []


def _paths(states, order, names, subject, asset):
    must, may = defaultdict(list), defaultdict(list)
    for key in order:
        operations = states.get(key, _REMOVE)
        src, dst, _ = key
        if operations == _ADD:
            must[src].append(dst)
        if "add" in operations:
            may[src].append(dst)
    lower = _path(must, names, subject, asset)
    upper = _path(may, names, subject, asset)
    verdict = "allowed" if lower else ("unknown" if upper else "no_path")
    return {"iam": verdict, "must_path": lower, "may_path": upper}


def _shared_clock(initial, batches, event_ms, order, names, subject, asset):
    """Check every possible read cut, including arbitrary prefixes within a timestamp."""
    state, slices = initial.copy(), []
    for time in sorted(batches) or [None]:
        batch = batches.get(time, {})
        # At one timestamp each edge can independently keep its prior state or take
        # any one write. Both the before and after snapshots are included.
        _union(state, batch)
        proof = _paths(state, order, names, subject, asset)
        slices.append({"offset_ms": None if time is None else time - event_ms, **proof})
        state.update(batch)
    verdicts = {entry["iam"] for entry in slices}
    return {
        "exact_iam": verdicts.pop() if len(verdicts) == 1 else "unknown",
        "slices": slices,
    }


def authorization_bounds(
    edges,
    coverage,
    *,
    tenant,
    subject,
    asset,
    event_ms,
    known_ms,
    uncertainty_ms,
    initial_complete=True,
    catalog_trusted=True,
    shared_clock=False,
):
    """Bound IAM authorization for one query. All returned times are relative to the query.

    Inputs use TemporalAccess's edge and coverage records. Watermarks attest complete history
    from a known initial state. If that premise fails, pass initial_complete=False. Each IAM
    link preserves strict timestamp order, with arbitrary order within a tie. Only request
    exact_iam when every IAM mutation shares a single clock relative to the database.
    """
    if not _identifier(tenant) or _node_kind(subject) != "user" or _node_kind(asset) != "asset":
        raise ValueError("Invalid query scope.")
    if not all(_timestamp(t) for t in (event_ms, known_ms, uncertainty_ms)) or known_ms < event_ms:
        raise ValueError("Invalid query or cutoff clock.")
    if any(type(flag) is not bool for flag in (initial_complete, catalog_trusted, shared_clock)):
        raise ValueError("Invalid evidence assumptions.")
    lower, upper = event_ms - uncertainty_ms, event_ms + uncertainty_ms
    ids = {}
    through, missing, reason = _watermarks(
        _visible(coverage, "coverage", tenant, known_ms, ids), event_ms, upper
    )
    if not initial_complete:
        reason = "incomplete_history"
    if not catalog_trusted:
        reason = "untrusted_catalog"
    common = {
        "covered": reason is None,
        "missing_sources": missing,
        "through_ms": through,
        "known_ms": known_ms - event_ms,
    }
    if reason:
        return {
            **common,
            "authorization": "unknown",
            "reason": reason,
            "explanation": _REASONS[reason],
            "frontier": [],
            "must_edges": 0,
            "may_edges": 0,
            "uncertain_edges": 0,
            "must_path": [],
            "may_path": [],
            **({"exact_iam": "unknown", "slices": []} if shared_clock else {}),
        }

    initial, batches = _histories(
        _visible(edges, "edge", tenant, known_ms, ids), event_ms, lower, upper
    )
    states = initial.copy()
    for batch in batches.values():
        _union(states, batch)
    order = sorted(states)
    names = _aliases(states, subject, asset)
    proof = _paths(states, order, names, subject, asset)
    authorization = proof.pop("iam")
    reason = {
        "allowed": "stable_path",
        "no_path": "disconnected",
        "unknown": "uncertain_path",
    }[authorization]
    frontier = []
    for src, dst, source in order:
        operations = states[src, dst, source]
        kind = "must" if operations == _ADD else ("may" if "add" in operations else "absent")
        frontier.append({"src": names[src], "dst": names[dst], "source": source, "state": kind})
    must = sum(item["state"] == "must" for item in frontier)
    uncertain = sum(item["state"] == "may" for item in frontier)
    result = {
        **common,
        **proof,
        "authorization": authorization,
        "reason": reason,
        "explanation": _REASONS[reason],
        "frontier": frontier,
        "must_edges": must,
        "may_edges": must + uncertain,
        "uncertain_edges": uncertain,
    }
    if shared_clock:
        result.update(_shared_clock(initial, batches, event_ms, order, names, subject, asset))
    return result


def alignment_bounds(
    case, iam, *, known_ms, initial_complete=True, catalog_trusted=True, shared_clock=False
):
    """Apply the V3 database gate to one already scoped, normalized observation."""
    if stamp(case["seen_ms"]) > stamp(known_ms):
        raise KeyError("Observation not visible at cutoff.")
    _validate_observation(case)
    if case["asset"] not in iam["bindings"].get(case["subject"], ()):
        raise ValueError("Observation outside the bound tenant and asset scope.")
    uncertainty = stamp(iam.get("clock_uncertainty_ms", 0))
    if uncertainty > 5_000:
        raise ValueError("Invalid V3 clock uncertainty.")
    outcome = _bound_outcome(case)
    db = case | {"db_outcome": outcome}
    details = case.get("details", {})
    for key, value in (
        ("receipt_finished_ms", "db_outcome"),
        ("privilege_observed_ms", "db_permission"),
    ):
        if key in details and (details[key] is None or stamp(details[key]) > case["seen_ms"]):
            db[value] = "unknown"
    observed = details.get("privilege_observed_ms")
    finished = details.get("receipt_finished_ms")
    if not db["privilege_ref"] or (
        observed is not None and finished is not None and observed > finished
    ):
        db["db_permission"] = "unknown"
    result = authorization_bounds(
        iam["edges"],
        iam["coverage"],
        tenant=iam["tenant"],
        subject=case["subject"],
        asset=case["asset"],
        event_ms=case["occurred_ms"],
        known_ms=known_ms,
        uncertainty_ms=uncertainty,
        initial_complete=initial_complete,
        catalog_trusted=catalog_trusted,
        shared_clock=shared_clock,
    )
    classification, _, explanation = _decision(
        db, {"authorization": result["authorization"]}, False
    )
    if classification == "blocked_access":
        result.update(reason="blocked", explanation=explanation)
    elif _decision(db, {"authorization": "allowed"}, False)[0] == "alignment_unknown":
        result.update(reason="database_gap", explanation=explanation)
    if shared_clock:
        result["exact"] = _decision(db, {"authorization": result["exact_iam"]}, False)[0]
    return result | {
        "bounds": classification,
        "db_outcome": db["db_outcome"],
        "db_permission": db["db_permission"],
    }
