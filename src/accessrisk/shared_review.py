"""Compare changes to one shared role against all holders over a fixed synthetic window."""

from __future__ import annotations

import re

from .enterprise_fixture import AS_OF, DUTIES, PERMITTED_FIELDS, day
from .enterprise_iam import _resolve, approved, areas, atoms, digest, expand_roles
from .governance import dataset

SCHEMA = "shared-role/1"
HORIZON = 30
CASES = ("base", "duty", "split", "expiry")
HOLDERS = ("E103", "E105", "E106", "E107", "E108", "E109", "E110", "E111")
ACTIONS = ("order_lookup", "order_summary", "order_export", "phone_plain")
WIDTHS = (6, 3, 4, 2)
Q, B, X, P = 1, 2, 4, 8
FULL = Q | B | X | P
SIZE = tuple(
    sum(width for bit, width in enumerate(WIDTHS) if mask & (1 << bit)) for mask in range(FULL + 1)
)


class StaleReview(ValueError):
    """The requested plan belongs to a different snapshot."""


def _require(ok: bool) -> None:
    if not ok:
        raise RuntimeError("Shared role, duties or assignment scope have changed. Recheck inputs.")


def _check_schema(company: dict) -> None:
    """One bit must stand for one removable edge or action and its entire projection."""
    _require(company["as_of"] == AS_OF.isoformat() and company["duties"] == DUTIES)
    roles, actions = company["roles"], company["actions"]
    _require(roles == expand_roles(roles, actions))
    edges = {
        "order_admin": (["order_export", "phone_plain"], ["orders", "board"]),
        "orders": (["order_lookup"], []),
        "board": (["order_summary"], []),
    }
    for name, (direct, inherited) in edges.items():
        role = roles[name]
        _require(role["actions"] == direct and role["includes"] == inherited and role["complete"])
    _require(all("order_admin" not in role["includes"] for role in roles.values()))
    for code, width in zip(ACTIONS, WIDTHS, strict=True):
        action = actions[code]
        asset, names = PERMITTED_FIELDS[code].split(":")
        expected = {f"{asset}.{name}" for name in names.split()}
        _require(
            action["id"] == code
            and action["asset"] == asset
            and action["complete"]
            and not action["issues"]
            and not company["protection"][code]
            and len(action["fields"]) == len(expected) == width
            and set(action["fields"]) == expected
        )


def _people(company: dict) -> list[dict]:
    """Only reduce to eastern rights after verifying the fixed southern path separately."""
    _check_schema(company)
    people = []
    for person_id, person in sorted(company["people"].items()):
        _require(person["id"] == person_id)
        current = []
        for grant in person["grants"]:
            _require(
                type(grant["start"]) is int
                and type(grant["end"]) is int
                and grant["start"] < grant["end"]
                and grant["since"] == day(grant["start"])
                and grant["until"] == day(grant["end"])
                and grant["active"] is (grant["start"] <= 0 < grant["end"])
                and grant["role"] in company["roles"]
            )
            if grant["end"] > 0 and grant["start"] < HORIZON:
                current.append(grant)
        _require(person["effective"] == _resolve(person, company["roles"], company["actions"]))
        if not any(g["role"] == "order_admin" for g in current):
            continue
        _require(person_id in HOLDERS)
        kind, region, status, duty = {
            "E108": ("moved", "south", "moved", "track"),
            "E109": ("left", "east", "left", "ended"),
        }.get(person_id, ("service", "east", "active", "track"))
        _require((person["region"], person["status"], person["duty"]) == (region, status, duty))
        expected = [("order_admin", ["east"])]
        if kind == "moved":
            expected.append(("orders", ["south"]))
        for g in current:
            _require(
                g["start"] <= 0
                and g["end"] >= HORIZON
                and g["areas"] == areas(person, g["scope"])
                and bool(g["path"])
                and bool(g["id"])
            )
        _require(len({g["id"] for g in current}) == len(current))
        _require(sorted((g["role"], g["areas"]) for g in current) == expected)
        required, allowed = approved(person)
        needed = [] if kind == "left" else [ACTIONS[0]]
        permitted = [] if kind == "left" else list(ACTIONS[:2])
        _require(required == atoms(company["actions"], needed, [region]))
        _require(allowed == atoms(company["actions"], permitted, [region]))
        people.append(
            {
                "id": person_id,
                "kind": kind,
                "required": Q if kind == "service" else 0,
                "allowed": Q | B if kind == "service" else 0,
                "backup": 0,
            }
        )
    _require(tuple(row["id"] for row in people) == HOLDERS and "E901" not in company["people"])
    return people


def _row(person: dict, mask: int, keep: bool, add: int) -> dict:
    required, allowed, backup = person["required"], person["allowed"], person["backup"]
    end = (mask if keep else 0) | add
    start = end | X if backup else end
    # The only internal boundary is a temporary export expiring after day three.
    outside = missing = optional = 0
    first = None
    for rights, days, begin in ((start, backup, 1), (end, HORIZON - backup, backup + 1)):
        if not days:
            continue
        outside += SIZE[rights & ~allowed] * days
        optional += SIZE[rights & allowed & ~required] * days
        gap = SIZE[required & ~rights]
        missing += gap * days
        if gap and first is None:
            first = begin
    return {
        "id": person["id"],
        "keep": keep,
        "add": add,
        "start": start,
        "end": end,
        "outside": outside,
        "missing": missing,
        "optional": optional,
        "first": first,
    }


def _signature(row: dict) -> tuple[int, int]:
    return (int(not row["keep"]), row["add"])


def _edits(row: dict) -> int:
    return int(not row["keep"]) + row["add"].bit_count()


def _rank(edits: int, optional: int, objective: str) -> tuple[int, int]:
    return (edits, optional) if objective == "cheap" else (optional, edits)


def _plan(mask: int, rows: list[dict]) -> dict:
    return {
        "mask": mask,
        "edits": (FULL ^ mask).bit_count() + sum(map(_edits, rows)),
        **{k: sum(row[k] for row in rows) for k in ("outside", "missing", "optional")},
        "first": min((row["first"] for row in rows if row["first"] is not None), default=None),
        "rows": rows,
    }


def _template(mask: int, people: list[dict], split: bool) -> dict:
    raw = _plan(mask, [_row(p, mask, True, 0) for p in people])
    result = {"mask": mask, "raw": raw, "cheap": None, "least": None}
    # With the definition fixed, constraints and the lexicographic costs separate by holder.
    buckets = {"cheap": [], "least": []}
    for person in people:
        candidates = (
            _row(person, mask, keep, add)
            for keep in (True, False)
            for add in range(8 if split else 4)
        )
        feasible = [r for r in candidates if not (r["outside"] or r["missing"])]
        if not feasible:
            return result
        for name, rows in buckets.items():
            rows.append(
                min(
                    feasible,
                    key=lambda r, n=name: (_rank(_edits(r), r["optional"], n), _signature(r)),
                )
            )
    for name, rows in buckets.items():
        result[name] = _plan(mask, rows)
    return result


def _best(templates: list[dict], objective: str) -> dict:
    return min(
        (t[objective] for t in templates if t[objective] is not None),
        key=lambda p: (
            _rank(p["edits"], p["optional"], objective),
            p["mask"],
            tuple(map(_signature, p["rows"])),
        ),
    )


def _case(key: str, people: list[dict], revision: str, previous: dict | None) -> dict:
    if key != "base":
        people = [
            *people,
            {
                "id": "E901",
                "kind": "dispatcher",
                "required": Q | X,
                "allowed": Q | B | X,
                "backup": 3 if key == "expiry" else 0,
            },
        ]
    templates = [_template(i, people, key == "split") for i in range(1, FULL + 1)]
    least = _best(templates, "least")
    prior = previous or least
    changes = {r["id"]: (r["keep"], r["add"]) for r in prior["rows"]}
    reused = [_row(p, prior["mask"], *changes.get(p["id"], (True, 0))) for p in people]
    plans = {
        "original": templates[-1]["raw"],
        "local": templates[-1]["cheap"],
        "cheap": _best(templates, "cheap"),
        "least": least,
        "reused": _plan(prior["mask"], reused),
        "off": _plan(FULL, [_row(p, FULL, False, 0) for p in people]),
    }
    result = {"key": key, "people": people, "plans": plans, "templates": templates}
    result["fingerprint"] = digest(
        {
            "schema": SCHEMA,
            "directory": revision,
            "horizon": HORIZON,
            "actions": ACTIONS,
            "widths": WIDTHS,
            "case": result,
        }
    )
    return result


def _study(company: dict, only: str | None = None) -> list[dict]:
    people, revision = _people(company), digest(company)
    base = _case("base", people, revision, None)
    cases = [base]
    for key in CASES[1:]:
        if only is None or only == key:
            cases.append(_case(key, people, revision, base["plans"]["least"]))
    return cases


def build_study(company: dict | None = None) -> dict:
    return {
        "schema": SCHEMA,
        "synthetic": True,
        "as_of": AS_OF.isoformat(),
        "horizon": HORIZON,
        "cases": _study(dataset()[1] if company is None else company),
    }


def check_plan(company: dict, *, case: str, selection: str, fingerprint: str) -> dict:
    """Resolve only known plan names. Never accept client edits, roles or a verdict."""
    if (
        not isinstance(case, str)
        or case not in CASES
        or not isinstance(selection, str)
        or not isinstance(fingerprint, str)
        or not re.fullmatch("[0-9a-f]{64}", fingerprint)
    ):
        raise ValueError("Unknown shared review inputs.")
    study = _study(company, only=case)[-1]
    if fingerprint != study["fingerprint"]:
        raise StaleReview("The study changed. Refresh the shared role review.")
    template = re.fullmatch(r"([1-9]|1[0-5])-(raw|cheap|least)", selection)
    if template:
        plan = study["templates"][int(template[1]) - 1][template[2]]
    else:
        plan = study["plans"].get(selection)
    if plan is None:
        raise ValueError("Unknown selection or no feasible plan for this template.")
    verdict = {
        (True, True): "both",
        (True, False): "outside",
        (False, True): "missing",
        (False, False): "verified",
    }[(bool(plan["outside"]), bool(plan["missing"]))]
    if selection == "reused" and case != "base":
        verdict = "stale"
    return {
        "schema": "shared-check/1",
        "synthetic": True,
        "dry_run": True,
        "case": case,
        "selection": selection,
        "fingerprint": fingerprint,
        "plan": plan,
        "verdict": verdict,
        "effects": [],
    }
