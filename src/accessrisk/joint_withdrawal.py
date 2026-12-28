"""Read-only, employee-local withdrawal trials for the synthetic governance batch.

A source is one assignment or one person's membership edge. No operation here
edits a directory, the supplied record, a role definition or another employee.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations

from .enterprise_catalog import build_catalog
from .enterprise_fixture import CONFLICTS, DUTIES, PERMITTED_FIELDS, REGIONS, ROLES
from .enterprise_iam import Atom, approved, atoms, expand_roles
from .projection_contracts import check_actions

MAX_CANDIDATES = 12


class Ineligible(ValueError):
    """The record has no supported in-service withdrawal decision."""


@dataclass(frozen=True)
class _Path:
    source: int
    end: int
    rights: frozenset[Atom]


def _active(rows):
    for row in rows:
        start, end = row["start"], row["end"]
        if type(start) is not int or type(end) is not int or start >= end:
            raise ValueError("Expected integer day offsets with start < end")
        if start > 0:
            raise ValueError("Future starts require a separate schedule")
        if end > 0:
            yield row


def _extend(deadlines, cells, end):
    for cell in cells:
        deadlines[cell] = max(deadlines.get(cell, 0), end)


def _coverage(paths, remove):
    held = {}
    for path in paths:
        if path.source not in remove:
            _extend(held, path.rights, path.end)
    return held


def _conflict_region_days(held):
    # An action remains available while at least one of its fields is available.
    last = defaultdict(int)
    for (action, _, region), end in held.items():
        last[action, region] = max(last[action, region], end)
    return sum(
        max((min(last[a, region], last[b, region]) for a, b in CONFLICTS), default=0)
        for region in REGIONS
    )


def _windows(before, required, after, indexes):
    """Group affected atoms by their exact [first loss, original coverage end)."""
    grouped = defaultdict(list)
    for cell, deadline in required.items():
        start = after.get(cell, 0)
        end = min(deadline, before.get(cell, 0))
        if start < end:
            grouped[start, end].append(indexes[cell])
    return [
        {"start": a, "end": b, "items": sorted(items)} for (a, b), items in sorted(grouped.items())
    ]


def item_days(windows):
    return sum((w["end"] - w["start"]) * len(w["items"]) for w in windows)


def preference(trial, *, conflicts_first=False):
    """Ascending sort key for feasible subsets, with a deterministic final tie break."""
    return (
        trial["remaining_conflict_region_days"] if conflicts_first else 0,
        -trial["outside_removed_item_days"],
        trial["optional_lost_item_days"],
        -len(trial["remove"]),
        tuple(trial["remove"]),
    )


class WithdrawalCatalog:
    """Expand the bundled catalog once, then inspect many inventory rows or raw records."""

    def __init__(self):
        catalog = build_catalog()
        if any(check_actions(catalog).values()):
            raise ValueError("Check field protection before withdrawal analysis")
        actions = {a["id"]: a for a in catalog["actions"]}
        roles = expand_roles(ROLES, actions)
        self._rights = {
            (key, scope): frozenset(
                atoms(actions, role["effective"], list(REGIONS) if scope == "all" else [scope])
            )
            for key, role in roles.items()
            if role["complete"]
            for scope in ("all", *REGIONS)
        }
        # Match governance_batch.policy_atoms. Catalog additions are outside
        # the policy and never receive a required-item index.
        policy = set()
        for code, spec in PERMITTED_FIELDS.items():
            asset, fields = spec.split(":")
            policy.update((code, f"{asset}.{f}", r) for f in fields.split() for r in REGIONS)
        self.policy_atoms = tuple(sorted(policy))
        self._indexes = {atom: i for i, atom in enumerate(self.policy_atoms)}

    def prepare(self, person: dict) -> EmployeeReview:
        employee = person["id"]
        if not isinstance(employee, str) or not employee:
            raise ValueError("Expected an employee ID")
        if person["status"] == "left":
            raise Ineligible("left")
        if person["status"] not in ("active", "moved"):
            raise ValueError("Unsupported employment status")
        required, allowed = {}, {}
        for post in _active(person["posts"]):
            if post["region"] not in REGIONS or post["duty"] not in DUTIES:
                raise ValueError("Unknown task or region")
            need, permit = approved(post)
            _extend(required, need, post["end"])
            _extend(allowed, permit, post["end"])
        if not required:
            raise Ineligible("no_task")
        horizon = max(required.values())
        ids = [g["source"] for g in person["grants"]]
        if any(type(i) is not int or i <= 0 for i in ids) or len(set(ids)) != len(ids):
            raise ValueError("Expected unique positive source IDs within this employee")
        paths = []
        for grant in _active(person["grants"]):
            if grant["via"] not in ("direct", "group"):
                raise ValueError("Unsupported assignment type")
            rights = self._rights.get((grant["role"], grant["scope"]))
            if not rights:
                raise Ineligible("unknown")
            paths.append(_Path(grant["source"], min(horizon, grant["end"]), rights))
        if not paths:
            raise Ineligible("no_grant")
        return EmployeeReview(
            employee,
            horizon,
            tuple(paths),
            required,
            allowed,
            self._indexes,
            _coverage(paths, ()),
            tuple(sorted(p.source for p in paths)),
        )


@dataclass(frozen=True)
class EmployeeReview:
    """Prepared inputs for one person. Public trial outputs are fresh values."""

    employee: str
    horizon: int
    _paths: tuple[_Path, ...]
    _required: dict[Atom, int]
    _allowed: dict[Atom, int]
    _indexes: dict[Atom, int]
    _before: dict[Atom, int]
    sources: tuple[int, ...]

    def _selection(self, employee, remove):
        if employee != self.employee:
            raise ValueError("Employee mismatch")
        chosen = tuple(remove)
        if any(type(i) is not int or i not in self.sources for i in chosen):
            raise ValueError("Use only this employee's active integer source IDs")
        if len(chosen) != len(set(chosen)):
            raise ValueError("Duplicate source in selection")
        return tuple(sorted(chosen))

    def baseline(self) -> dict:
        prior = _windows(self._required, self._required, self._before, self._indexes)
        outside, optional = self._changes({})
        return {
            "id": self.employee,
            "horizon": self.horizon,
            "prior": prior,
            "prior_item_days": item_days(prior),
            "outside_item_days": outside,
            "optional_item_days": optional,
            "conflict_region_days": _conflict_region_days(self._before),
        }

    def _changes(self, after):
        # For each lost interval [a,b), optional and outside are disjoint.
        outside = optional = 0
        for cell, b in self._before.items():
            a = after.get(cell, 0)
            if a == b:
                continue
            permitted = self._allowed.get(cell, 0)
            required = self._required.get(cell, 0)
            optional += max(0, min(b, permitted) - max(a, required))
            outside += max(0, b - max(a, permitted))
        return outside, optional

    def simulate(self, employee: str, remove: Iterable[int]) -> dict:
        """Withdraw the specified local paths together from day zero, including the empty set."""
        chosen = self._selection(employee, remove)
        after = _coverage(self._paths, chosen)
        impact = _windows(self._before, self._required, after, self._indexes)
        outside, optional = self._changes(after)
        return {
            "remove": list(chosen),
            "impact": impact,
            "lost_item_days": item_days(impact),
            "outside_removed_item_days": outside,
            "optional_lost_item_days": optional,
            "remaining_conflict_region_days": _conflict_region_days(after),
        }

    def recommend(
        self,
        employee: str,
        candidates: Iterable[int] | None = None,
        *,
        preserve_optional=False,
        conflicts_first=False,
    ) -> dict:
        """Return a best subset for review, with no new required gaps in the known term.

        Optionally forbid any loss of approved optional coverage or rank
        residual separation-of-duties conflicts ahead of excess access.
        """
        if type(preserve_optional) is not bool or type(conflicts_first) is not bool:
            raise ValueError("Policy switches must be booleans")
        pool = self._selection(employee, self.sources if candidates is None else candidates)

        def feasible(trial):
            return not trial["impact"] and not (
                preserve_optional and trial["optional_lost_item_days"]
            )

        def rank(trial):
            return preference(trial, conflicts_first=conflicts_first)

        # In a union of grants, withdrawing more paths cannot restore a lost
        # item. Every feasible set consists only of individually feasible paths.
        singles = [i for i in pool if feasible(self.simulate(employee, [i]))]
        if len(singles) > MAX_CANDIDATES:
            raise ValueError(f"Exact search supports up to {MAX_CANDIDATES} eligible sources")
        best = self.simulate(employee, [])
        for size in range(1, len(singles) + 1):
            for chosen in combinations(singles, size):
                trial = self.simulate(employee, chosen)
                if feasible(trial) and rank(trial) < rank(best):
                    best = trial
        return best
