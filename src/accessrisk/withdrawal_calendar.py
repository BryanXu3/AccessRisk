"""Employee-local withdrawals over explicitly scheduled duties and grant windows.

Day zero is the synthetic review date. Every interval includes its start and
excludes its end. Removing a source cancels all of its listed windows from
day zero. A new, independently controlled assignment needs its own source ID.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from itertools import pairwise

from .enterprise_catalog import build_catalog
from .enterprise_fixture import AS_OF, CONFLICTS, DUTIES, PERMITTED_FIELDS, REGIONS, ROLES, day
from .enterprise_iam import Atom, approved, atoms, expand_roles
from .joint_withdrawal import Ineligible, item_days
from .projection_contracts import check_actions
from .withdrawal_options import explain_options

_MIN_DAY = (date.min - AS_OF).days
_MAX_DAY = (date.max - AS_OF).days


def _rows(person, key):
    rows = person.get(key)
    if not isinstance(rows, (list, tuple)):
        raise TypeError("Expected a sequence of dated records")
    for row in rows:
        if not isinstance(row, dict):
            raise TypeError("Expected a dated record")
        start, end = row.get("start"), row.get("end")
        if (
            type(start) is not int
            or type(end) is not int
            or not _MIN_DAY <= start < end <= _MAX_DAY
        ):
            raise ValueError("Expected integer calendar offsets with start < end")
        if end > 0:
            yield max(0, start), end, row


@dataclass(frozen=True)
class _Span:
    start: int
    end: int
    required: frozenset[int]
    allowed: frozenset[int]
    paths: tuple[tuple[int, frozenset[int]], ...]
    held: frozenset[int]


def _spans(tasks, paths):
    """Expire individual rows, so overlapping renewals of one source still work."""
    events = defaultdict(list)
    events[0] = []
    jobs, grants = {}, {}
    for live, rows in ((jobs, tasks), (grants, paths)):
        for index, (start, end, entry) in enumerate(rows):
            events[start].append((live, index, entry))
            events[end].append((live, index, None))
    for start, end in pairwise(sorted(events)):
        for live, index, entry in events[start]:
            if entry is None:
                del live[index]
            else:
                live[index] = entry
        required = frozenset().union(*(need for need, _ in jobs.values()))
        allowed = frozenset().union(*(permit for _, permit in jobs.values()))
        # Repeated windows of a source were checked to have identical meaning.
        current = dict(grants.values())
        yield _Span(
            start,
            end,
            required,
            allowed,
            tuple(current.items()),
            frozenset().union(*current.values()),
        )


def _windows(changes):
    """Merge contiguous days per atom, then group atoms with identical intervals."""
    runs = defaultdict(list)
    for span, items in changes:
        for item in items:
            parts = runs[item]
            if parts and parts[-1][1] == span.start:
                parts[-1][1] = span.end
            else:
                parts.append([span.start, span.end])
    grouped = defaultdict(list)
    for item, parts in runs.items():
        for start, end in parts:
            grouped[start, end].append(item)
    return [
        {"start": start, "end": end, "items": sorted(items)}
        for (start, end), items in sorted(grouped.items())
    ]


def _conflicts(held, policy):
    actions = {(policy[i][0], policy[i][2]) for i in held}
    return sum(
        any((a, area) in actions and (b, area) in actions for a, b in CONFLICTS) for area in REGIONS
    )


class WithdrawalCalendar:
    """Resolve the fixed policy once, then prepare independent synthetic schedules."""

    def __init__(self):
        catalog = build_catalog()
        if any(check_actions(catalog).values()):
            raise ValueError("Unverified field mapping")
        actions = {a["id"]: a for a in catalog["actions"]}
        roles = expand_roles(ROLES, actions)
        for code, spec in PERMITTED_FIELDS.items():
            asset, names = spec.split(":")
            if {f"{asset}.{name}" for name in names.split()} != set(actions[code]["fields"]):
                raise ValueError("Action and policy fields differ")
        self.policy_atoms = tuple(sorted(atoms(actions, list(PERMITTED_FIELDS), list(REGIONS))))
        index = {cell: i for i, cell in enumerate(self.policy_atoms)}

        def encode(cells):
            if not cells.issubset(index):
                raise ValueError("Unmapped permission")
            return frozenset(index[cell] for cell in cells)

        self._rights = {
            (key, area): encode(
                atoms(actions, role["effective"], list(REGIONS) if area == "all" else [area])
            )
            for key, role in roles.items()
            if role["complete"]
            for area in ("all", *REGIONS)
        }
        self._duties = {
            (key, region): tuple(
                encode(cells) for cells in approved({"duty": key, "region": region})
            )
            for key, duty in DUTIES.items()
            if duty["needs"]
            for region in REGIONS
        }

    def dated(self, windows: Iterable[dict]) -> list[dict]:
        """Resolve compact evidence to ISO dates and (action, field, region) triples."""
        evidence = []
        for w in windows:
            start, end, ids = w["start"], w["end"], w["items"]
            if (
                type(start) is not int
                or type(end) is not int
                or not 0 <= start < end <= _MAX_DAY
                or not isinstance(ids, list)
                or not ids
                or any(type(i) is not int or not 0 <= i < len(self.policy_atoms) for i in ids)
                or ids != sorted(set(ids))
            ):
                raise ValueError("Invalid evidence")
            evidence.append(
                {
                    "start": start,
                    "end": end,
                    "items": ids.copy(),
                    "from": day(start),
                    "until_exclusive": day(end),
                    "atoms": [self.policy_atoms[i] for i in ids],
                }
            )
        return evidence

    def prepare(self, person: dict) -> CalendarReview:
        if (
            not isinstance(person, dict)
            or not isinstance(person.get("id"), str)
            or not person["id"].strip()
        ):
            raise ValueError("Expected an employee ID")
        if person.get("status") == "left":
            raise Ineligible("left")
        if person.get("status") not in ("active", "moved"):
            raise ValueError("Unsupported employment status")

        tasks = []
        for start, end, row in _rows(person, "posts"):
            duty, area = row.get("duty"), row.get("region")
            if (
                not isinstance(duty, str)
                or not isinstance(area, str)
                or (duty, area) not in self._duties
            ):
                raise ValueError("Unknown task or region")
            tasks.append((start, end, self._duties[duty, area]))
        if not tasks:
            raise Ineligible("no_task")
        horizon = max(end for _, end, _ in tasks)

        paths, signatures = [], {}
        for start, end, row in _rows(person, "grants"):
            source, via = row.get("source"), row.get("via")
            role, scope = row.get("role"), row.get("scope")
            if type(source) is not int or source <= 0:
                raise ValueError("Expected a positive integer source ID")
            if via not in ("direct", "group"):
                raise ValueError("Unsupported assignment type")
            if (
                not isinstance(role, str)
                or not isinstance(scope, str)
                or (role, scope) not in self._rights
            ):
                raise Ineligible("unknown")
            signature = (via, role, scope)
            if signatures.setdefault(source, signature) != signature:
                raise ValueError("Conflicting definitions of the same source")
            if start < horizon:
                paths.append((start, min(horizon, end), (source, self._rights[role, scope])))
        if not paths:
            raise Ineligible("no_grant")
        if person.get("evaluated", True) is not True:
            raise Ineligible("unknown")
        return CalendarReview(
            person["id"],
            horizon,
            tuple(sorted({s for _, _, (s, _) in paths})),
            tuple(_spans(tasks, paths)),
            self.policy_atoms,
        )


@dataclass(frozen=True)
class CalendarReview:
    """Only scheduled source IDs intersecting [0, last task end) can be selected."""

    employee: str
    horizon: int
    sources: tuple[int, ...]
    _calendar: tuple[_Span, ...]
    _policy: tuple[Atom, ...]

    def baseline(self) -> dict:
        prior = _windows((s, s.required - s.held) for s in self._calendar)
        outside = optional = conflicts = 0
        for s in self._calendar:
            length = s.end - s.start
            outside += length * len(s.held - s.allowed)
            optional += length * len((s.held & s.allowed) - s.required)
            conflicts += length * _conflicts(s.held, self._policy)
        return {
            "id": self.employee,
            "horizon": self.horizon,
            "prior": prior,
            "prior_item_days": item_days(prior),
            "outside_item_days": outside,
            "optional_item_days": optional,
            "conflict_region_days": conflicts,
        }

    def _selection(self, employee: str, remove: Iterable[int]) -> frozenset[int]:
        if employee != self.employee:
            raise ValueError("Employee mismatch")
        if isinstance(remove, (str, bytes, Mapping)) or not isinstance(remove, Iterable):
            raise TypeError("Expected a selection of source IDs")
        request = tuple(remove)
        if any(type(i) is not int for i in request):
            raise ValueError("Expected integer source IDs")
        chosen = frozenset(request)
        if not chosen.issubset(self.sources):
            raise ValueError("Expected scheduled source IDs for this employee")
        if len(chosen) != len(request):
            raise ValueError("Duplicate source in selection")
        return chosen

    def simulate(self, employee: str, remove: Iterable[int]) -> dict:
        """Evaluate one local selection against every known segment. No writes or ranking."""
        return self._trial(self._selection(employee, remove))

    def _trial(self, chosen, *, previous=()):
        """For an explanation, count only additional losses beyond a previous subset."""
        impact, outside, optional = [], [], []
        conflicts = 0
        for s in self._calendar:
            before = s.held
            if previous:
                before = frozenset().union(*(rights for i, rights in s.paths if i not in previous))
            after = frozenset().union(*(rights for i, rights in s.paths if i not in chosen))
            lost = before - after
            impact.append((s, lost & s.required))
            outside.append((s, lost - s.allowed))
            optional.append((s, (lost & s.allowed) - s.required))
            conflicts += (s.end - s.start) * _conflicts(after, self._policy)
        result = {"remove": sorted(chosen), "remaining_conflict_region_days": conflicts}
        for key, windows in (
            ("impact", impact),
            ("outside_removed", outside),
            ("optional_lost", optional),
        ):
            result[key] = _windows(windows)
            count = "lost" if key == "impact" else key
            result[count + "_item_days"] = item_days(result[key])
        return result

    def recommend(
        self,
        employee: str,
        candidates: Iterable[int] | None = None,
        *,
        preserve_optional=False,
        conflicts_first=False,
    ) -> dict:
        """Choose a feasible subset using the same preferences as the day-zero model."""
        return self.explain(
            employee,
            candidates,
            preserve_optional=preserve_optional,
            conflicts_first=conflicts_first,
        )["recommended"]

    def explain(
        self,
        employee: str,
        candidates: Iterable[int] | None = None,
        *,
        preserve_optional=False,
        conflicts_first=False,
    ) -> dict:
        """Explain retained candidates, including the best feasible trade for each one."""
        return explain_options(
            self,
            employee,
            candidates,
            preserve_optional=preserve_optional,
            conflicts_first=conflicts_first,
        )
