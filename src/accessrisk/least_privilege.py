"""Exact least-extra-permission selection over bounded, prevalidated grants. No I/O."""

from bisect import insort
from itertools import combinations

Atom = tuple[str, str, str]
MAX_CANDIDATES = 18
MAX_ATOMS = 4096
MAX_CONFLICTS = 128
MAX_PLANS = 10
MAX_ID_LENGTH = 256
MAX_EVIDENCE = 32


def _identifier(value):
    if type(value) is str and len(value) > MAX_ID_LENGTH:
        return False
    if type(value) is not str or not value.strip() or not value.isprintable():
        raise ValueError("Expected nonempty printable identifiers")
    return True


def _validate(groups, candidates, conflicts, limit):
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be a positive integer")
    if not isinstance(candidates, dict) or not all(
        isinstance(group, (set, frozenset)) for group in (*groups, conflicts)
    ):
        raise ValueError("Expected a candidate dictionary and permission/conflict sets")
    if len(candidates) > MAX_CANDIDATES:
        return "candidate_limit"
    if limit > MAX_PLANS:
        return "plan_limit"
    if len(conflicts) > MAX_CONFLICTS:
        return "conflict_limit"
    for pair in conflicts:
        if type(pair) is not tuple or len(pair) != 2 or pair[0] == pair[1]:
            raise ValueError("Each conflict must name two distinct actions")
        if not all(_identifier(key) for key in pair):
            return "identifier_limit"
    if not all(isinstance(grant, (set, frozenset)) for grant in candidates.values()):
        raise ValueError("Each candidate must contain a permission set")
    if not all(_identifier(key) for key in candidates):
        return "identifier_limit"
    atoms = set()
    for group in (*groups, *candidates.values()):
        if len(group) > MAX_ATOMS:
            return "atom_limit"
        for atom in group:
            if type(atom) is not tuple or len(atom) != 3:
                raise ValueError("Expected an (action, field, region) tuple")
            if not all(_identifier(part) for part in atom):
                return "identifier_limit"
            atoms.add(atom)
        if len(atoms) > MAX_ATOMS:
            return "atom_limit"
    return None


def _regions(atoms):
    regions = {}
    for action, _, region in atoms:
        regions.setdefault(action, set()).add(region)
    return regions


def _violations(regions, pairs):
    for left, right in pairs:
        if left in regions and right in regions:
            yield from ((left, right, area) for area in sorted(regions[left] & regions[right]))


def _search(roles, need, allowed, required, held, pairs, limit, report):
    """Enumerate irredundant covers. All bitsets are local to this request."""
    keys = sorted(roles)
    size = len(keys)
    positions = {atom: i for i, atom in enumerate(sorted(allowed))}

    def mask(atoms):
        return sum(1 << positions[a] for a in atoms)

    target = mask(need)
    gains = [mask(roles[k] & need) for k in keys]
    extras = [mask(roles[k] - required - held) for k in keys]
    suffix = [0] * (size + 1)
    for i in reversed(range(size)):
        suffix[i] = suffix[i + 1] | gains[i]

    # A conflict has exactly two endpoints, so checking pairs suffices after filtering.
    blocked = [0] * size
    regions = [_regions(roles[key]) for key in keys]
    for i, j in combinations(range(size), 2):
        first, second = regions[i], regions[j]
        if any(
            (a in first and b in second and not first[a].isdisjoint(second[b]))
            or (b in first and a in second and not first[b].isdisjoint(second[a]))
            for a, b in pairs
        ):
            blocked[i] |= 1 << j
            report["pair_conflicts"] += 1

    best = []
    fixed = len(held - required)

    def visit(start, covered, bonus, forbidden, chosen, private):
        report["visited"] += 1
        extra = fixed + bonus.bit_count()
        lower = (extra, len(chosen) + int(covered != target))
        if len(best) == limit and lower > best[-1][:2]:
            return
        if covered == target:
            report["evaluated"] += 1
            insort(best, (extra, len(chosen), chosen))
            if len(best) > limit:
                best.pop()
            return

        for i in range(start, size):
            if covered | suffix[i] != target:
                break
            gained = gains[i] & ~covered
            if not gained or forbidden & (1 << i):
                continue
            # Every chosen grant must retain a required atom that no other grant supplies.
            surviving = tuple(bits & ~gains[i] for bits in private)
            if 0 in surviving:
                continue
            visit(
                i + 1,
                covered | gained,
                bonus | extras[i],
                forbidden | blocked[i],
                chosen + (keys[i],),
                surviving + (gained,),
            )

    visit(0, 0, 0, 0, (), ())
    return [
        {
            "roles": list(chosen),
            "extra": extra,
            "role_count": count,
            "total": len(required) + extra,
            "added": len(required) + extra - len(held),
        }
        for extra, count, chosen in best
    ]


def solve(
    *,
    required: set[Atom],
    allowed: set[Atom],
    held: set[Atom],
    candidates: dict[str, set[Atom]],
    conflicts: set[tuple[str, str]],
    limit: int = 3,
) -> dict:
    """Return up to limit irredundant plans ordered by extras, grant count and sorted keys.

    Caller resolves identity, effective dates, field definitions and region scope. Existing
    grants are immutable here. No result from this function authorizes a grant or revocation.
    """
    exceeded = _validate((required, allowed, held), candidates, conflicts, limit)
    report = {
        "plans": [],
        "required_count": len(required),
        "held_count": len(held),
        "candidate_count": len(candidates),
        "eligible_count": 0,
        "uncovered_count": None,
        "existing": {"outside_count": None, "outside": [], "conflict_count": None, "conflicts": []},
        "rejected": {"outside": 0, "conflict": 0, "no_gain": 0},
        "pair_conflicts": 0,
        "visited": 0,
        "evaluated": 0,
    }
    if exceeded:
        return report | {"status": "limit", "reason": exceeded}

    pairs = sorted({tuple(sorted(pair)) for pair in conflicts})
    violations = list(_violations(_regions(held), pairs))
    outside = held - allowed
    report["existing"] = {
        "outside_count": len(outside),
        "outside": [list(a) for a in sorted(outside)[:MAX_EVIDENCE]],
        "conflict_count": len(violations),
        "conflicts": [list(v) for v in violations[:MAX_EVIDENCE]],
    }
    if outside or violations:
        return report | {"status": "existing_violation", "reason": "held_policy_violation"}
    if not required <= allowed:
        return report | {"status": "infeasible", "reason": "required_outside"}
    mandatory = held | required
    if any(_violations(_regions(mandatory), pairs)):
        return report | {"status": "infeasible", "reason": "mandatory_conflict"}

    need = required - held
    eligible = {}
    for key, grant in candidates.items():
        if not grant <= allowed:
            report["rejected"]["outside"] += 1
        elif any(_violations(_regions(grant | mandatory), pairs)):
            report["rejected"]["conflict"] += 1
        elif not grant & need:
            report["rejected"]["no_gain"] += 1
        else:
            eligible[key] = grant
    report["eligible_count"] = len(eligible)
    report["uncovered_count"] = len(need.difference(*eligible.values()))
    if report["uncovered_count"]:
        return report | {"status": "infeasible", "reason": "missing_coverage"}

    plans = _search(eligible, need, allowed, required, held, pairs, limit, report)
    if not plans:
        return report | {"status": "infeasible", "reason": "incompatible_candidates"}
    return report | {
        "status": "optimal",
        "reason": "covered" if need else "already_held",
        "plans": plans,
    }
