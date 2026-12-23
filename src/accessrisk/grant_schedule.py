"""Time-bound execution rehearsal for the first proposed role set. Never issues grants."""

from __future__ import annotations

from itertools import pairwise

from .enterprise_fixture import CONFLICTS, REGIONS
from .enterprise_iam import Atoms, atoms


def conflicts(rights: Atoms) -> list:
    area_actions = {(region, action) for action, _, region in rights}
    return sorted(
        [a, b, r]
        for a, b in CONFLICTS
        for r in REGIONS
        if (r, a) in area_actions and (r, b) in area_actions
    )


def schedule(
    plan: dict | None,
    *,
    horizon: int,
    company: dict,
    employee: dict,
    sources: dict,
    remove: set,
    required: Atoms,
    allowed: Atoms,
) -> dict | None:
    """Delay each selected role in each area until its first still-uncovered requirement.

    Existing assignments have already started. Future starts, temporary stops and renewals
    are never inferred. The result is a calendar for one plan, not a search over calendars.
    """
    if not plan or not plan["roles"]:
        return None
    current = {g["id"]: g["end"] for g in employee["grants"] if g["active"]}
    retained = current.keys() - remove
    covered = {
        right: max((current[k] for k in retained if right in sources[k]), default=0)
        for right in required
    }
    lines = []
    additions = []
    immediate = 0
    for role in plan["roles"]:
        actions = company["roles"][role]["effective"]
        for region in plan["areas"]:
            rights = atoms(company["actions"], actions, [region])
            immediate += len(rights) * horizon
            start = min((covered[r] for r in rights & required), default=horizon)
            if start >= horizon:
                continue
            additions.append((start, rights))
            lines.append(
                {
                    "role": role,
                    "region": region,
                    "offset": start,
                    "days": horizon - start,
                    "count": len(rights),
                }
            )

    # Grants change only at expiry or at a proposed start. Overlap is hypothetical: it
    # compares adding a new role before the old source has actually been withdrawn.
    boundaries = sorted(
        {0, horizon}
        | {end for end in current.values() if end < horizon}
        | {start for start, _ in additions}
    )
    overlap = set()
    periods = []
    for start, end in pairwise(boundaries):
        live = {k for k, expiry in current.items() if expiry > start}
        held = set().union(*(sources[k] for k in live & retained))
        proposed = set().union(*(rights for begin, rights in additions if begin <= start))
        effective = held | proposed
        if not required <= effective <= allowed or conflicts(effective):
            raise ValueError("The proposed handover does not satisfy the full task")
        if remove:
            late = effective.union(*(sources[k] for k in live & remove))
            overlap.update(tuple(c) for c in conflicts(late))
        stats = {
            "held": len(required & held),
            "supplement": len((required & proposed) - held),
            "optional": len(effective - required),
            "duplicate": len(proposed & held),
        }
        if periods and all(periods[-1][k] == n for k, n in stats.items()):
            periods[-1]["end"] = end
        else:
            periods.append({"start": start, "end": end, **stats})
    return {
        "horizon": horizon,
        "lines": lines,
        "immediate": immediate,
        "staged": sum(line["days"] * line["count"] for line in lines),
        "split": (
            len(lines) < len(plan["roles"]) * len(plan["areas"])
            or len({line["offset"] for line in lines}) > 1
        ),
        "periods": periods,
        "overlap": [list(row) for row in sorted(overlap)],
    }
