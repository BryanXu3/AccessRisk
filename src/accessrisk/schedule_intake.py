"""Bounded, code-only calendar intake. Read two local tables and preview each employee."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import stat
from collections import defaultdict
from datetime import date, timedelta
from itertools import islice
from pathlib import Path

from .compact_withdrawal import MAX_SOURCES, MAX_SPANS, MAX_STATES, CompactLimit
from .enterprise_fixture import CONFLICTS, DUTIES, REGIONS, ROLES
from .frontier_withdrawal import solve
from .joint_withdrawal import Ineligible
from .withdrawal_calendar import WithdrawalCalendar

SCHEMA = "schedule-review/1"
DEFAULT_STATES = 1024
MAX_BYTES = 32 * 1024
MAX_PEOPLE = 16
MAX_DAYS = 366
MAX_WORK = 4_194_304
MAX_REPORT = 1024 * 1024
TABLES = {
    "duties": ("subject status duty region start until_exclusive", 128),
    "grants": ("subject source via role scope start until_exclusive mode", 256),
}


class ScheduleError(ValueError):
    """Fixed code and optional table position, without any supplied cell or path."""

    def __init__(self, code, table=None, line=None):
        self.code, self.table, self.line = code, table, line
        super().__init__(" ".join(str(x) for x in (code, table, line) if x is not None))


def _read_file(directory, table):
    name = table + ".csv"
    info = os.stat(name, dir_fd=directory, follow_symlinks=False)
    if not stat.S_ISREG(info.st_mode):
        raise ScheduleError("regular_file_required", table)
    if not 0 < info.st_size <= MAX_BYTES:
        raise ScheduleError("table_size", table)
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    with os.fdopen(os.open(name, flags, dir_fd=directory), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not os.path.samestat(info, opened) or not stat.S_ISREG(opened.st_mode):
            raise ScheduleError("changed_file", table)
        data = stream.read(MAX_BYTES + 1)
        after = os.fstat(stream.fileno())
    if len(data) != info.st_size or info.st_mtime_ns != after.st_mtime_ns:
        raise ScheduleError("changed_file", table)
    return data


def _tables(path):
    # Pin the final directory while inspecting and reading both regular files.
    if not isinstance(path, (str, Path)) or not str(path) or "\0" in str(path):
        raise ScheduleError("directory_required")
    if os.name != "posix" or os.scandir not in os.supports_fd:
        raise ScheduleError("unsupported_filesystem")
    try:
        root = Path(path)
        info = root.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise ScheduleError("directory_required")
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            if not os.path.samestat(info, os.fstat(directory)):
                raise ScheduleError("changed_directory")
            with os.scandir(directory) as entries:
                names = {entry.name for entry in islice(entries, len(TABLES) + 1)}
            if names != {key + ".csv" for key in TABLES}:
                raise ScheduleError("expected_two_tables")
            return {table: _read_file(directory, table) for table in TABLES}
        finally:
            os.close(directory)
    except (OSError, UnicodeError):
        raise ScheduleError("unreadable_input") from None


def _rows(table, data):
    columns, limit = TABLES[table]
    names = columns.split()
    try:
        lines = data.decode("utf-8-sig").split("\n")
    except UnicodeDecodeError:
        raise ScheduleError("encoding", table) from None
    if lines[-1] == "":
        lines.pop()
    if not lines or len(lines) > limit + 1:
        raise ScheduleError("row_count", table)
    for line, raw in enumerate(lines, 1):
        raw = raw.removesuffix("\r")
        if not raw or len(raw) > 160 or not raw.isascii() or not raw.isprintable():
            raise ScheduleError("single_ascii_line", table, line)
        try:
            cells = next(csv.reader([raw], strict=True))
        except csv.Error:
            raise ScheduleError("csv_syntax", table, line) from None
        if line == 1:
            if cells != names:
                raise ScheduleError("header", table, line)
        elif len(cells) != len(names):
            raise ScheduleError("column_count", table, line)
        else:
            yield line, dict(zip(names, cells, strict=True))


def _day(value, table=None, line=None):
    if type(value) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise ScheduleError("iso_date", table, line)


def _window(row, anchor, table, line):
    start = (_day(row["start"], table, line) - anchor).days
    end = (_day(row["until_exclusive"], table, line) - anchor).days
    if start >= end or end > MAX_DAYS:
        raise ScheduleError("window", table, line)
    return start, end


def _parse(data, anchor):
    people = {}
    for line, row in _rows("duties", data["duties"]):
        key, status = row["subject"], row["status"]
        if not re.fullmatch(r"P[0-9]{3}", key) or key == "P000":
            raise ScheduleError("subject", "duties", line)
        if (
            status not in ("active", "moved", "left")
            or row["duty"] not in DUTIES
            or row["region"] not in REGIONS
            or (status == "left") != (row["duty"] == "ended")
        ):
            raise ScheduleError("duty_code", "duties", line)
        start, end = _window(row, anchor, "duties", line)
        person = people.setdefault(
            key,
            {
                "id": key,
                "status": status,
                "posts": [],
                "grants": [],
                "sources": {},
            },
        )
        if len(people) > MAX_PEOPLE:
            raise ScheduleError("employee_count")
        if person["status"] != status:
            raise ScheduleError("mixed_status", "duties", line)
        person["posts"].append(
            {"duty": row["duty"], "region": row["region"], "start": start, "end": end}
        )
    if not people:
        raise ScheduleError("no_employees")
    for line, row in _rows("grants", data["grants"]):
        person = people.get(row["subject"])
        if person is None:
            raise ScheduleError("unknown_subject", "grants", line)
        if not re.fullmatch(r"[1-9][0-9]{0,4}", row["source"]):
            raise ScheduleError("source_id", "grants", line)
        source = int(row["source"])
        via, role, area, mode = row["via"], row["role"], row["scope"], row["mode"]
        if (
            via not in ("direct", "group")
            or role not in ROLES
            or area not in (*REGIONS, "all")
            or mode not in ("candidate", "fixed")
        ):
            raise ScheduleError("grant_code", "grants", line)
        signature = via, role, area, mode
        if person["sources"].setdefault(source, signature) != signature:
            raise ScheduleError("mixed_source", "grants", line)
        start, end = _window(row, anchor, "grants", line)
        person["grants"].append(
            {
                "source": source,
                "via": via,
                "role": role,
                "scope": area,
                "start": start,
                "end": end,
            }
        )
    return [people[k] for k in sorted(people)]


def _iso(anchor, offset):
    return (anchor + timedelta(days=offset)).isoformat()


def _prepare(calendar, person, anchor):
    posts = [p for p in person["posts"] if p["end"] > 0 and person["status"] != "left"]
    horizon = max((p["end"] for p in posts), default=0)
    grants = [g for g in person["grants"] if horizon and g["end"] > 0 and g["start"] < horizon]
    active = {g["source"] for g in grants}
    fixed = {i for i in active if person["sources"][i][-1] == "fixed"}
    # A single withdrawal cancels every window of that ID. Protect the source
    # if even one later assignment falls outside the declared duty horizon.
    future = {g["source"] for g in person["grants"] if g["end"] > horizon}
    held = (active & future) - fixed
    fixed |= held
    row = {
        "id": person["id"],
        "until_exclusive": _iso(anchor, horizon) if horizon else None,
        "candidates": sorted(active - fixed),
        "fixed": sorted(fixed),
        "excluded": sorted(set(person["sources"]) - active),
        "held_for_future": sorted(held),
        "clipped": {
            "duties": sum(p["start"] < 0 for p in posts),
            "grants": sum(g["start"] < 0 for g in grants),
        },
    }
    for window in posts + grants:
        window["start"] = max(0, window["start"])
    try:
        review = calendar.prepare(person | {"posts": posts, "grants": grants})
    except Ineligible as error:
        if str(error) not in ("unknown", "left", "no_task", "no_grant"):
            raise
        return row | {"status": "unavailable", "reason": str(error)}, None
    return row, review


def _windows(windows, policy, anchor):
    return [
        {
            "from": _iso(anchor, part["start"]),
            "until_exclusive": _iso(anchor, part["end"]),
            "atoms": [list(policy[i]) for i in part["items"]],
        }
        for part in windows
    ]


def _conflicts(review, removed, anchor, expected):
    intervals = defaultdict(list)
    for span in review._calendar:
        actions = {
            (review._policy[i][0], review._policy[i][2])
            for source, rights in span.paths
            if source not in removed
            for i in rights
        }
        for area in REGIONS:
            if any((a, area) in actions and (b, area) in actions for a, b in CONFLICTS):
                periods = intervals[area]
                if periods and periods[-1][1] == span.start:
                    periods[-1][1] = span.end
                else:
                    periods.append([span.start, span.end])
    if sum(b - a for periods in intervals.values() for a, b in periods) != expected:
        raise RuntimeError("Conflict evidence disagrees with calendar")
    return [
        {"region": area, "from": _iso(anchor, start), "until_exclusive": _iso(anchor, end)}
        for area, periods in sorted(intervals.items())
        for start, end in periods
    ]


def _decision(row, review, anchor, policy):
    if review is None:
        return row
    before = review.baseline()
    row.update({k: v for k, v in before.items() if k not in ("id", "horizon", "prior")})
    row["prior"] = _windows(before["prior"], review._policy, anchor)
    row["conflicts"] = _conflicts(review, set(), anchor, before["conflict_region_days"])
    try:
        plan = solve(review, row["id"], row["candidates"], **policy)
    except CompactLimit as error:
        return row | {
            "status": "limit",
            "reason": error.reason,
            "limit": error.limit,
            "observed": error.observed,
        }
    trial = plan["recommended"]
    removed = set(trial["remove"])
    trial["keep"] = sorted(set(review.sources) - removed)
    for key in ("impact", "outside_removed", "optional_lost"):
        trial[key] = _windows(trial[key], review._policy, anchor)
    trial["remaining_conflicts"] = _conflicts(
        review, removed, anchor, trial["remaining_conflict_region_days"]
    )
    return row | {
        "status": "exact",
        "recommended": trial,
        "remove_count": plan["remove_count"],
        "feasible_count": str(plan["feasible_count"]),
        "optimal_count": str(plan["optimal_count"]),
        "stats": plan["stats"],
    }


def encode(report: dict) -> bytes:
    data = (
        json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()
    if len(data) > MAX_REPORT:
        raise ScheduleError("report_size")
    return data


def build_report(
    path: Path,
    *,
    as_of: str,
    order: str = "min_open",
    preserve_optional: bool = True,
    conflicts_first: bool = False,
    max_states: int = DEFAULT_STATES,
) -> dict:
    """Read a complete batch and return dated, employee-local withdrawal previews."""
    anchor = _day(as_of)
    if (
        type(order) is not str
        or order not in ("source", "min_open")
        or type(preserve_optional) is not bool
        or type(conflicts_first) is not bool
        or type(max_states) is not int
        or not 1 <= max_states <= MAX_STATES
    ):
        raise ScheduleError("policy")
    policy = {
        "order": order,
        "preserve_optional": preserve_optional,
        "conflicts_first": conflicts_first,
        "max_states": max_states,
    }
    data = _tables(path)
    people = _parse(data, anchor)
    digest = hashlib.sha256()
    for table, payload in data.items():
        digest.update(table.encode() + b"\0" + len(payload).to_bytes(4, "big") + payload)

    calendar = WithdrawalCalendar()
    prepared = [_prepare(calendar, person, anchor) for person in people]
    # Each candidate group attempts at most two branches per state. Each
    # interval settles once per surviving branch at its last supplier.
    work = 0
    for row, review in prepared:
        if review and len(review.sources) <= MAX_SOURCES and len(review._calendar) <= MAX_SPANS:
            n = len(row["candidates"])
            work += 2 * min(max_states, 1 << n) * (n + len(review._calendar))
    if work > MAX_WORK:
        raise ScheduleError("batch_budget")

    employees = [_decision(row, review, anchor, policy) for row, review in prepared]
    totals = {
        s: sum(p["status"] == s for p in employees) for s in ("exact", "unavailable", "limit")
    }
    report = {
        "schema": SCHEMA,
        "read_only": True,
        "as_of": as_of,
        "input_sha256": digest.hexdigest(),
        "policy": policy,
        "totals": {"employees": len(employees), **totals},
        "employees": employees,
    }
    encode(report)
    return report
