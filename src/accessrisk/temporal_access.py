"""Reconstruct access-time authorization from evidence visible at a replay cutoff."""

from bisect import bisect_left
from collections import defaultdict, deque
from collections.abc import Iterable
from heapq import nlargest
from typing import Any

Record = dict[str, Any]

_SOURCES = {
    "membership": ({"user", "group"}, "group"),
    "assigned": ({"user", "group"}, "role"),
    "permits": ({"role"}, "asset"),
}
_FIELDS = {
    "edge": {"id", "tenant", "source", "src", "dst", "operation", "event_ms", "seen_ms"},
    "access": {"id", "tenant", "subject", "asset", "event_ms", "seen_ms", "outcome", "sensitive"},
    "coverage": {"id", "tenant", "source", "through_ms", "seen_ms"},
}
_WITHDRAWN_LIMIT = 16
_BASELINE_REF_LIMIT = 8
_WINDOW_DAYS = 7
_WINDOW_MS = _WINDOW_DAYS * 86_400_000


def _identifier(value: Any) -> bool:
    return isinstance(value, str) and bool(value) and not any(map(str.isspace, value))


def _node_kind(value: Any) -> str:
    if not _identifier(value):
        return ""
    kind, separator, name = value.partition(":")
    return kind if separator and name and ":" not in name else ""


def _timestamp(value: Any) -> bool:
    return type(value) is int and value >= 0


def _validate(kind: str, record: Record) -> None:
    if not isinstance(record, dict) or record.keys() != _FIELDS[kind]:
        raise ValueError(f"invalid {kind} fields")
    if not all(_identifier(record[key]) for key in ("id", "tenant")):
        raise ValueError(f"invalid {kind} identity")
    time_key = "through_ms" if kind == "coverage" else "event_ms"
    if not all(_timestamp(record[key]) for key in (time_key, "seen_ms")):
        raise ValueError(f"invalid {kind} timestamp")
    if kind in ("edge", "coverage"):
        source = record["source"]
        if not isinstance(source, str) or source not in _SOURCES:
            raise ValueError(f"invalid {kind} source")
    if kind == "edge":
        src_kinds, dst_kind = _SOURCES[source]
        if _node_kind(record["src"]) not in src_kinds or _node_kind(record["dst"]) != dst_kind:
            raise ValueError("invalid edge endpoints")
        if record["operation"] not in ("add", "remove"):
            raise ValueError("invalid edge operation")
    if kind == "access":
        if _node_kind(record["subject"]) != "user" or _node_kind(record["asset"]) != "asset":
            raise ValueError("invalid access endpoints")
        if record["outcome"] not in ("read", "denied") or type(record["sensitive"]) is not bool:
            raise ValueError("invalid access outcome or sensitivity")


def _latest(
    records: list[Record], time_key: str, known_ms: int, event_ms: int | None = None
) -> list[Record]:
    """Return all records tied at the latest eligible timestamp."""
    latest = -1
    tied = []
    for row in records:
        stamp = row[time_key]
        if row["seen_ms"] > known_ms or (event_ms is not None and stamp > event_ms):
            continue
        if stamp > latest:
            latest, tied = stamp, []
        if stamp == latest:
            tied.append(row)
    return tied


def _classification(access: Record, authorization: str, behavior: str) -> tuple[str, int]:
    if access["outcome"] == "denied":
        return "blocked", 0
    if not access["sensitive"]:
        return "out_of_scope", 0
    if authorization == "unknown":
        return "coverage_gap", 60
    if authorization == "no_path":
        return "unexplained_access", 100
    if behavior == "novel":
        return "novel_authorized", 40
    if behavior == "familiar":
        return "expected", 0
    return "insufficient_history", 20


class TemporalAccess:
    """Index normalized evidence by tenant, outgoing edge and access subject."""

    def __init__(
        self,
        edges: Iterable[Record],
        accesses: Iterable[Record],
        coverage: Iterable[Record],
    ) -> None:
        self._accesses: dict[str, Record] = {}
        self._adjacency: dict[tuple[str, str], dict[tuple[str, str], list[Record]]] = defaultdict(
            lambda: defaultdict(list)
        )
        self._coverage: dict[tuple[str, str], list[Record]] = defaultdict(list)
        self._reads: dict[tuple[str, str], list[tuple[int, str]]] = defaultdict(list)
        ids: dict[str, tuple[str, Record]] = {}
        for kind, records in (("edge", edges), ("access", accesses), ("coverage", coverage)):
            for row in records:
                _validate(kind, row)
                record = row.copy()
                record_id = record["id"]
                existing = ids.get(record_id)
                if existing is not None:
                    if existing != (kind, record):
                        raise ValueError(f"conflicting duplicate evidence ID: {record_id}")
                    continue
                ids[record_id] = (kind, record)
                tenant = record["tenant"]
                if kind == "edge":
                    adjacency = self._adjacency[tenant, record["src"]]
                    adjacency[record["source"], record["dst"]].append(record)
                elif kind == "coverage":
                    self._coverage[tenant, record["source"]].append(record)
                else:
                    self._accesses[record_id] = record
                    if record["outcome"] == "read":
                        self._reads[tenant, record["subject"]].append(
                            (record["event_ms"], record_id)
                        )
        for read_index in self._reads.values():
            read_index.sort()

    def _coverage_gaps(
        self, tenant: str, event_ms: int, known_ms: int
    ) -> tuple[list[str], set[str], dict[str, list[Record]]]:
        missing = []
        conflicts = set()
        refs = {}
        for source in sorted(_SOURCES):
            tied = _latest(self._coverage.get((tenant, source), []), "seen_ms", known_ms)
            refs[source] = [row.copy() for row in sorted(tied, key=lambda row: row["id"])]
            through = {row["through_ms"] for row in tied}
            if len(through) > 1:
                conflicts.update(row["id"] for row in tied)
            if len(through) != 1 or min(through) < event_ms:
                missing.append(source)
        return missing, conflicts, refs

    def _find_path(
        self, access: Record, known_ms: int
    ) -> tuple[list[Record], set[str], list[Record]]:
        tenant, subject, asset = access["tenant"], access["subject"], access["asset"]
        queue = deque([subject])
        previous: dict[str, Record | None] = {subject: None}
        conflicts = set()
        withdrawn = []
        while queue:
            src = queue.popleft()
            adjacency = self._adjacency.get((tenant, src), {})
            for (_, dst), history in sorted(adjacency.items()):
                tied = _latest(history, "event_ms", known_ms, access["event_ms"])
                operations = {row["operation"] for row in tied}
                if len(operations) > 1:
                    conflicts.update(row["id"] for row in tied)
                if operations == {"remove"}:
                    withdrawn.append(min(tied, key=lambda row: row["id"]))
                if operations != {"add"} or dst in previous:
                    continue
                previous[dst] = min(tied, key=lambda row: row["id"])
                queue.append(dst)
        path = []
        node = asset
        while (edge := previous.get(node)) is not None:
            path.append(edge.copy())
            node = edge["src"]
        newest_withdrawn = nlargest(
            _WITHDRAWN_LIMIT, withdrawn, key=lambda row: (row["event_ms"], row["id"])
        )
        return path[::-1], conflicts, [row.copy() for row in newest_withdrawn]

    def _baseline(self, access: Record, known_ms: int) -> tuple[int, int, list[str]]:
        read_index = self._reads.get((access["tenant"], access["subject"]), [])
        event_ms = access["event_ms"]
        start = bisect_left(read_index, (event_ms - _WINDOW_MS, ""))
        end = bisect_left(read_index, (event_ms, ""))
        subject_reads = pair_reads = 0
        pair_refs: list[str] = []
        other_refs: list[str] = []
        for index in range(end - 1, start - 1, -1):
            _, record_id = read_index[index]
            prior = self._accesses[record_id]
            if prior["seen_ms"] > known_ms:
                continue
            subject_reads += 1
            same_pair = prior["asset"] == access["asset"]
            pair_reads += same_pair
            refs = pair_refs if same_pair else other_refs
            if len(refs) < _BASELINE_REF_LIMIT:
                refs.append(record_id)
        return subject_reads, pair_reads, (pair_refs + other_refs)[:_BASELINE_REF_LIMIT]

    def evaluate(self, access_id: str, known_ms: int) -> Record:
        """Return the evidence and classification for a visible access record."""
        if not _timestamp(known_ms):
            raise ValueError("invalid replay cutoff")
        access = self._accesses[access_id]
        if access["seen_ms"] > known_ms:
            raise KeyError(access_id)
        missing, coverage_conflicts, coverage_refs = self._coverage_gaps(
            access["tenant"], access["event_ms"], known_ms
        )
        path, edge_conflicts, withdrawn_edges = self._find_path(access, known_ms)
        conflicts = coverage_conflicts | edge_conflicts
        if missing or (not path and conflicts):
            authorization = "unknown"
        else:
            authorization = "allowed" if path else "no_path"
        subject_reads, pair_reads, baseline_refs = self._baseline(access, known_ms)
        if subject_reads < 3:
            behavior = "insufficient_history"
        else:
            behavior = "familiar" if pair_reads else "novel"
        classification, priority = _classification(access, authorization, behavior)
        return {
            **{key: value for key, value in access.items() if key != "seen_ms"},
            "known_ms": known_ms,
            "authorization": authorization,
            "behavior": behavior,
            "classification": classification,
            "priority": priority,
            "path": path,
            "withdrawn_edges": withdrawn_edges,
            "coverage_refs": coverage_refs,
            "missing_sources": missing,
            "conflict_refs": sorted(conflicts),
            "baseline_refs": baseline_refs,
            "baseline": {
                "subject_reads": subject_reads,
                "pair_reads": pair_reads,
                "window_days": _WINDOW_DAYS,
            },
        }
