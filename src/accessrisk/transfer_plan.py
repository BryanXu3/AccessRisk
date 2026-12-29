"""Read-only, bounded planning across changes in duties, source validity and ownership.

A held assignment can be released once. Reopening requires a separately listed
candidate. Fixed assignments are enforced at every boundary, including future starts.
"""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from itertools import pairwise

from .transfer_catalog import default_catalog, digest, validate_catalog, validate_request

SCHEMA = "role-transition/1"
MAX_ATOMS = 2048
MAX_PERIODS = 128
MAX_ADJUSTABLE = 16
MAX_SUBSETS = 131_072
MAX_EDGES = 1_000_000
MAX_CELLS = 65_536


class _Limit(Exception):
    def __init__(self, reason, index=None):
        super().__init__(reason)
        self.index = index


def _positions(mask):
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def _union(masks):
    result = 0
    for value in masks:
        result |= value
    return result


def _issue(index, reason, *, atoms=0, conflicts=(), sources=(), outside=()):
    return {
        "index": index,
        "reason": reason,
        "atoms": list(_positions(atoms)),
        "conflicts": [list(pair) for pair in conflicts],
        "sources": list(sources),
        "outside": list(outside),
    }


@dataclass(frozen=True)
class _Span:
    days: int
    required: int
    allowed: int
    available: int
    fixed: int


def _evidence(req, catalog, roles):
    horizon = req["horizon"]
    rows = req["sources"] + req["posts"]
    dates = sorted(
        {0, horizon} | {d for r in rows for d in (r["start"], r["end"]) if 0 < d < horizon}
    )
    if len(dates) > MAX_PERIODS + 1:
        raise _Limit("period_limit")
    universe = set()

    def collect(items):
        right = set()
        for item in items:
            universe.add(item)
            if len(universe) > MAX_ATOMS:
                raise _Limit("atom_limit")
            right.add(item)
        return right

    sources, posts = {}, {}
    incomplete_sources, incomplete_posts = set(), set()
    for row in req["sources"]:
        role = roles[row["role"]]
        areas = catalog["regions"] if row["scope"] == "all" else [row["scope"]]
        sources[row["id"]] = collect(
            (action, field, area)
            for action in role["effective"]
            for field in catalog["actions"][action]["fields"]
            for area in areas
        )
        if not role["complete"]:
            incomplete_sources.add(row["id"])
    for row in req["posts"]:
        duty = catalog["duties"][row["duty"]]
        areas = catalog["regions"] if duty["nationwide"] else [row["region"]]
        posts[row["id"]] = tuple(
            collect(
                (rule["action"], field, area)
                for rule in duty[kind]
                for field in rule["fields"]
                for area in areas
            )
            for kind in ("needs", "optional")
        )
        if any(
            not catalog["actions"][r["action"]]["complete"]
            for r in duty["needs"] + duty["optional"]
        ):
            incomplete_posts.add(row["id"])

    if len(universe) * (len(sources) + len(dates) - 1) > MAX_CELLS:
        raise _Limit("evidence_limit")
    atoms = sorted(universe)
    index = {key: i for i, key in enumerate(atoms)}

    def mask(items):
        return sum(1 << index[item] for item in items)

    return (
        dates,
        atoms,
        {key: mask(items) for key, items in sources.items()},
        {key: (mask(need), mask(optional)) for key, (need, optional) in posts.items()},
        incomplete_sources,
        incomplete_posts,
    )


class _Problem:
    def __init__(self, req, catalog, roles, report):
        self.req = req
        self.rows = {s["id"]: s for s in req["sources"]}
        self.ids = sorted(self.rows)
        self.bits = {key: 1 << i for i, key in enumerate(self.ids)}
        dates, atoms, sources, posts, bad_sources, bad_posts = _evidence(req, catalog, roles)
        self.rights = [sources[key] for key in self.ids]
        self.held = self.select(k for k, r in self.rows.items() if r["mode"] == "held")
        self.initial = self.select(
            k
            for k, r in self.rows.items()
            if r["end"] >= 0 and (r["mode"] == "held" or (r["mode"] == "fixed" and r["start"] < 0))
        )
        self.template = self.select(req["template"])
        by_action = defaultdict(int)
        for i, (action, _, area) in enumerate(atoms):
            by_action[action, area] |= 1 << i
        self.pairs = {
            (a, b, area): (by_action[a, area], by_action[b, area])
            for a, b in sorted(catalog["conflicts"])
            for area in sorted(catalog["regions"])
            if (a, area) in by_action and (b, area) in by_action
        }

        report["atoms"] = [list(atom) for atom in atoms]
        report["source_atoms"] = {k: list(_positions(sources[k])) for k in self.ids}
        # The retail approval term covers an entire post, including elapsed days.
        # A short review horizon cannot turn a longer, unsupported grant into approval.
        overlong = {
            row["id"]
            for row in req["posts"]
            if "max_days" in (duty := catalog["duties"][row["duty"]])
            and row["end"] - row["start"] > duty["max_days"]
        }
        self.spans = []
        for i, (start, end) in enumerate(pairwise(dates)):
            duties = sorted(r["id"] for r in req["posts"] if r["start"] <= start < r["end"])
            live = sorted(k for k, r in self.rows.items() if r["start"] <= start < r["end"])
            fixed = [k for k in live if self.rows[k]["mode"] == "fixed"]
            required = _union(posts[d][0] for d in duties)
            allowed = required | _union(posts[d][1] for d in duties)
            self.spans.append(
                _Span(end - start, required, allowed, self.select(live), self.select(fixed))
            )
            report["periods"].append(
                {
                    "start": start,
                    "end": end,
                    "posts": duties,
                    "available": live,
                    "fixed": fixed,
                    "required": list(_positions(required)),
                    "allowed": list(_positions(allowed)),
                    "feasible": None,
                    "reachable": None,
                }
            )
            if not req["verified"]:
                report["issues"].append(_issue(i, "unverified_evidence"))
            if not duties:
                report["issues"].append(_issue(i, "task_gap"))
            if long_posts := overlong.intersection(duties):
                report["issues"].append(
                    _issue(i, "approval_window") | {"posts": sorted(long_posts)}
                )
            if bad_sources.intersection(live) or bad_posts.intersection(duties):
                report["issues"].append(
                    _issue(i, "unknown_mapping", sources=sorted(bad_sources.intersection(live)))
                    | {"posts": sorted(bad_posts.intersection(duties))}
                )

        # A release is irreversible for a held route. Ignoring an already known
        # later duty could remove its only supplier, even if that duty starts
        # strictly after this review. Never invent an extension or a renewal.
        later = {p["id"]: p["end"] for p in req["posts"] if p["end"] > req["horizon"]}
        if later:
            issue = _issue(len(self.spans) - 1, "truncated_duties") | {
                "posts": sorted(later),
                "required_horizon": max(later.values()),
            }
            if all(x["reason"] == "task_gap" for x in report["issues"]):
                report["issues"].insert(0, issue)
            else:
                report["issues"].append(issue)

    def select(self, keys):
        return _union(self.bits[key] for key in keys)

    def names(self, mask):
        return tuple(self.ids[i] for i in _positions(mask))

    def effective(self, selection):
        return _union(self.rights[i] for i in _positions(selection))

    def conflicts(self, mask):
        return [key for key, (a, b) in self.pairs.items() if a & mask and b & mask]

    def _choices(self, index, span, report):
        """Enumerate source sets, including redundant paths that can matter later."""
        need, allowed = span.required, span.allowed
        adjustable = span.available & ~span.fixed
        if adjustable.bit_count() > MAX_ADJUSTABLE:
            raise _Limit("source_limit", index)
        fixed = self.effective(span.fixed)
        mandatory = need | fixed
        conflicts = self.conflicts(mandatory)
        if conflicts:
            cells = _union(_union(self.pairs[pair]) for pair in conflicts) & mandatory
            report["issues"].append(
                _issue(
                    index,
                    "mandatory_conflict",
                    atoms=cells,
                    conflicts=conflicts,
                    sources=[self.ids[i] for i in _positions(span.fixed) if cells & self.rights[i]],
                )
            )
            return {}
        if fixed & ~allowed:
            report["issues"].append(
                _issue(
                    index,
                    "fixed_outside",
                    atoms=fixed & ~allowed,
                    sources=[
                        self.ids[i] for i in _positions(span.fixed) if self.rights[i] & ~allowed
                    ],
                )
            )
            return {}

        def eligible(i):
            right = self.rights[i]
            return not (right & ~allowed or self.conflicts(right | mandatory))

        options = [i for i in _positions(adjustable) if eligible(i)]
        missing = need & ~(fixed | _union(self.rights[i] for i in options))
        if missing:
            rejected = [i for i in _positions(adjustable) if self.rights[i] & missing]
            rights = _union(self.rights[i] for i in rejected)
            reason = "missing_coverage" if missing & ~rights else "unsafe_bundle"
            report["issues"].append(
                _issue(
                    index,
                    reason,
                    atoms=missing,
                    sources=[self.ids[i] for i in rejected],
                    outside=_positions(rights & ~allowed),
                    conflicts=sorted(
                        {p for i in rejected for p in self.conflicts(mandatory | self.rights[i])}
                    ),
                )
            )
            return {}

        subsets = 1 << len(options)
        if report["stats"]["subset_budget_used"] + subsets > MAX_SUBSETS:
            raise _Limit("subset_limit", index)
        report["stats"]["subset_budget_used"] += subsets
        # A conflicting subset contains either an internally unsafe source (already
        # filtered), or at least one incompatible pair of otherwise eligible sources.
        forbidden = {
            i: sum(
                1 << j for j in options if j > i and self.conflicts(self.rights[i] | self.rights[j])
            )
            for i in options
        }
        choices = {}

        def visit(n, chosen, rights, blocked):
            if n == len(options):
                if not need & ~rights:
                    choices[chosen] = (rights & ~need).bit_count() * span.days
                return
            i = options[n]
            visit(n + 1, chosen, rights, blocked)
            if not blocked & (1 << i):
                visit(n + 1, chosen | (1 << i), rights | self.rights[i], blocked | forbidden[i])

        visit(0, span.fixed, fixed, 0)
        if not choices:
            rights = _union(self.rights[i] for i in options)
            report["issues"].append(
                _issue(
                    index,
                    "incompatible_candidates",
                    atoms=need,
                    sources=[self.ids[i] for i in options],
                    conflicts=self.conflicts(rights),
                )
            )
        return choices

    def search(self, report):
        # States with the same last assignment have exactly the same permitted futures.
        frontier = {self.initial: (0, 0, 0, ())}
        greedy, last = [], self.initial
        for index, span in enumerate(self.spans):
            choices = self._choices(index, span, report)
            report["periods"][index]["feasible"] = len(choices)
            edges = len(choices) * len(frontier)
            if report["stats"]["edges"] + edges > MAX_EDGES:
                raise _Limit("edge_limit", index)
            report["stats"]["edges"] += edges
            adjustable = span.available & ~span.fixed
            best_local = None
            current = {}
            for chosen, optional in choices.items():
                days = chosen.bit_count() * span.days
                held = chosen & self.held
                names = self.names(chosen)
                best = None
                for prior, (exposure, edits, duration, path) in frontier.items():
                    if held & ~prior:
                        continue
                    changes = ((prior ^ chosen) & adjustable).bit_count()
                    candidate = (exposure + optional, edits + changes, duration + days, path)
                    if best is None or candidate < best:
                        best = candidate
                    if last == prior:
                        local = (optional, changes, days, names)
                        if best_local is None or local < best_local:
                            best_local = local
                if best is not None:
                    current[chosen] = (*best[:3], best[3] + (names,))
            if best_local is not None:
                greedy.append(best_local[-1])
                last = self.select(greedy[-1])
            else:
                last = None
            if frontier and choices and not current:
                # Every locally legal set needs one or more already-released sources.
                # Return one smallest such group as a witness, without restoring it.
                witness = min(
                    (chosen & self.held & ~prior for chosen in choices for prior in frontier),
                    key=lambda mask: (mask.bit_count(), mask),
                )
                report["issues"].append(
                    _issue(
                        index,
                        "held_would_reopen",
                        sources=self.names(witness),
                        atoms=self.effective(witness) & span.required,
                    )
                )
            report["periods"][index]["reachable"] = len(current)
            frontier = current
        if not frontier:
            return {}
        result = {"plan": min(frontier.values())[-1]}
        if last is not None:
            result["greedy"] = greedy
        return result

    def baselines(self):
        return {
            name: [self.names(s.fixed | (s.available & mask)) for s in self.spans]
            for name, mask in (
                ("unchanged", self.held),
                ("stack", self.held | self.template),
                ("replace", self.template),
            )
        }

    def replay(self, path):
        """Recompute field-level differences and boundary hazards for one whole itinerary."""
        measures = ("missing", "outside", "optional", "duplicates", "conflicts")
        totals = dict.fromkeys((*measures, "changes", "source_days"), 0)
        periods = []
        prior, prior_need = self.initial, self.spans[0].required
        for span, names in zip(self.spans, path, strict=True):
            chosen = self.select(names)
            effective = duplicate = 0
            for i in _positions(chosen):
                duplicate |= effective & self.rights[i]
                effective |= self.rights[i]
            changes = (chosen ^ prior) & span.available & ~span.fixed
            conflicts = self.conflicts(effective)
            before = self.effective(prior & span.available)
            existing = set(conflicts) | set(self.conflicts(before))
            continuous = self.effective(prior) & effective & span.required & prior_need
            retained = self.effective((prior & chosen) | span.fixed)
            row = {
                "selected": list(names),
                "add": list(self.names(changes & chosen)),
                "remove": list(self.names(changes & prior)),
                "expired": list(self.names(prior & ~span.available)),
                "activated": list(self.names(span.fixed & ~prior)),
                "effective": list(_positions(effective)),
                "missing": list(_positions(span.required & ~effective)),
                "outside": list(_positions(effective & ~span.allowed)),
                "optional": list(_positions(effective & span.allowed & ~span.required)),
                "duplicates": list(_positions(duplicate)),
                "conflicts": [list(p) for p in conflicts],
                "overlap_conflicts": [
                    list(p) for p in self.conflicts(before | effective) if p not in existing
                ],
                "remove_first_missing": list(_positions(continuous & ~retained)),
            }
            for metric in measures:
                totals[metric] += len(row[metric]) * span.days
            totals["changes"] += changes.bit_count()
            totals["source_days"] += chosen.bit_count() * span.days
            periods.append(row)
            prior, prior_need = chosen, span.required
        return {
            "totals": totals,
            "periods": periods,
            "review_after": [
                k for k in self.names(prior) if self.rows[k]["end"] > self.req["horizon"]
            ],
        }


def solve(request: dict, *, catalog: dict | None = None) -> dict:
    """Draft a single person's calendar. A missing 'plan' never means 'remove all'."""
    if catalog is None:
        catalog = default_catalog()
    roles = validate_catalog(catalog)
    validate_request(request, catalog)
    report = {
        "schema": SCHEMA,
        "read_only": True,
        "subject": request["subject"],
        "request": deepcopy(request),
        "catalog_revision": catalog["revision"],
        "catalog_sha256": digest(catalog),
        "atoms": [],
        "source_atoms": {},
        "periods": [],
        "issues": [],
        "methods": {},
        "stats": {"subset_budget_used": 0, "edges": 0},
    }
    try:
        problem = _Problem(request, catalog, roles, report)
        if report["issues"]:
            return report | {"status": "unknown", "reason": report["issues"][0]["reason"]}
        paths = problem.baselines() | problem.search(report)
    except _Limit as limit:
        if limit.index is not None:
            report["issues"].append(_issue(limit.index, str(limit)))
        return report | {"status": "limit", "reason": str(limit)}
    report["methods"] = {name: problem.replay(path) for name, path in paths.items()}
    if "plan" not in paths:
        return report | {"status": "infeasible", "reason": report["issues"][0]["reason"]}
    return report | {"status": "optimal", "reason": "covered"}
