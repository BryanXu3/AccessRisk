"""Cross-check the synthetic review's peer counts and task gaps from dated role grants."""

import argparse
import json
from collections import Counter
from itertools import combinations, product

from accessrisk.enterprise_fixture import AS_OF, CONFLICTS, DUTIES, PEOPLE, REGIONS, ROLES, defaults
from accessrisk.governance import dataset, review


def _role_actions():
    actions = {key: set(role["actions"]) for key, role in ROLES.items()}
    for _ in ROLES:
        for key, role in ROLES.items():
            for included in role["includes"]:
                actions[key].update(actions[included])
    return actions


def _areas(person, scope):
    if scope == "all":
        return tuple(REGIONS)
    return (person["region"] if scope == "home" else scope,)


def _calendar(key, person, actions):
    """Keep source IDs separate until a removal has been applied to each day."""
    return [
        {
            f"{key}-G{i}": set(product(actions[g["role"]], _areas(person, g["scope"])))
            for i, g in enumerate(person["grants"], 1)
            if g["start"] <= day < g["end"]
        }
        for day in range(max(1, DUTIES[person["duty"]]["days"]))
    ]


def _inputs(key, term, current):
    durations = sorted({max(1, term + delta) for delta in (-1, 0, 1)})
    for role, scope, days in product(ROLES, ("all", "home", *REGIONS), durations):
        yield {
            "mode": "request",
            "subject": key,
            "roles": [role],
            "scope": scope,
            "days": days,
            "remove": [],
        }
    for size in range(1, len(current) + 1):
        for sources in combinations(current, size):
            yield {
                "mode": "inventory",
                "subject": key,
                "roles": [],
                "scope": "home",
                "days": 0,
                "remove": list(sources),
            }


def _peers(peers, home, selected):
    local = Counter(action for held in peers for action, area in held if area == home)
    coverage = []
    for action in sorted({a for a, _ in selected}):
        areas = [r for r in REGIONS if (action, r) in selected]
        coverage.append(
            {
                "action": action,
                "regions": areas,
                "holders": sum(all((action, r) in held for r in areas) for held in peers),
                "by_region": {r: sum((action, r) in held for held in peers) for r in areas},
            }
        )
    return {
        "size": len(peers),
        "small": len(peers) < 5,
        "actions": [{"action": a, "holders": local[a]} for a in sorted(local)],
        "coverage": coverage,
    }


def _conflict(pairs):
    return any((a, r) in pairs and (b, r) in pairs for a, b in CONFLICTS for r in REGIONS)


def _can_cover(calendar, required, allowed, actions):
    """Try every in-policy role subset over this fixture's task regions and days."""
    regions = {r for _, r in required}
    choices = [set(product(codes, regions)) for codes in actions.values()]
    choices = [option for option in choices if option and option <= allowed]
    held = [set().union(*day.values()) for day in calendar]
    for size in range(len(choices) + 1):
        for group in combinations(choices, size):
            extra = set().union(*group)
            if all(
                required <= day | extra <= allowed and not _conflict(day | extra) for day in held
            ):
                return True
    return False


def _equal(params, label, actual, expected):
    if actual != expected:
        raise ValueError(f"{params} {label}: expected {expected!r}, got {actual!r}")


class Reference:
    """Construct expected operation/area pairs solely from the unexpanded fixture."""

    def __init__(self, people):
        self.people = people
        self.actions = _role_actions()
        self.calendars = {k: _calendar(k, p, self.actions) for k, p in people.items()}
        self.today = {k: set().union(*days[0].values()) for k, days in self.calendars.items()}

    def _cohort(self, key):
        person = self.people[key]
        return [
            self.today[other]
            for other, candidate in self.people.items()
            if other != key
            and candidate["status"] != "left"
            and all(candidate[attr] == person[attr] for attr in ("department", "job", "region"))
        ]

    def check(self, params, report) -> tuple[bool, bool]:
        key = params["subject"]
        person = self.people[key]
        calendar = self.calendars[key]
        duty = DUTIES[person["duty"]]
        regions = _areas(person, "all" if duty["nationwide"] else "home")
        required = set(product(duty["needs"], regions))
        allowed = required | set(product(duty["optional"], regions))
        offered = {
            (a, r)
            for role in params["roles"]
            for a in self.actions[role]
            for r in _areas(person, params["scope"])
        }
        removed = params["remove"]
        selected = set().union(*(calendar[0][g] for g in removed)) if removed else offered
        covered = {area for _, area in selected}
        _equal(params, "scope", report["scope"], [area for area in REGIONS if area in covered])
        expected = _peers(self._cohort(key), person["region"], selected)
        for name, value in expected.items():
            actual = report["peers"][name]
            if name == "actions":
                actual = sorted(actual, key=lambda row: row["action"])
            _equal(params, f"peers.{name}", actual, value)

        before = self.today[key]
        retained = [
            set().union(*(rights for g, rights in day.items() if g not in removed))
            for day in calendar
        ]
        daily = [day | offered if n < params["days"] else day for n, day in enumerate(retained)]
        after = daily[0]
        missing = set().union(*(required - day for day in daily))
        groups = {
            "selected": selected,
            "required": required,
            "allowed": allowed,
            "before": before,
            "after": after,
            "added": after - before,
            "lost": before - after,
            "residual": selected & retained[0],
            "outside_after": after - allowed,
            "missing": missing,
            "missing_now": required - after,
            "expiring": missing & after,
        }
        for name, pairs in groups.items():
            actual = [(row["action"], row["region"]) for row in report["sets"][name]]
            _equal(params, f"sets.{name}", sorted(actual), sorted(pairs))

        too_long = params["days"] > duty["days"]
        _equal(params, "facts.too_long", report["facts"]["too_long"], too_long)
        mixed = (
            params["mode"] == "request" and bool(missing) and (bool(after - allowed) or too_long)
        )
        # The fixture's legacy download is explicitly unresolved, even if a role grants it.
        realign = (
            mixed
            and person["status"] != "left"
            and not any(action == "legacy_export" for action, _ in after)
            and not _conflict(after)
            and _can_cover(calendar, required, allowed, self.actions)
        )
        _equal(params, "decision.realign", report["decision"]["code"] == "realign", realign)
        return mixed, realign


def _wide_export(reference, company):
    params = defaults()["wide"]["input"]
    report = review(company, params)
    reference.check(params, report)
    peers = report["peers"]
    export = {row["action"]: row for row in peers["coverage"]}["order_export"]
    home = PEOPLE[params["subject"]]["region"]
    return {
        "subject": params["subject"],
        "days": params["days"],
        "peers": peers["size"],
        "home": export["by_region"][home],
        "all_regions": export["holders"],
    }


def verify():
    reference = Reference(PEOPLE)
    _, company = dataset()
    totals = Counter()
    distinct = {}
    for key, person in PEOPLE.items():
        term = DUTIES[person["duty"]]["days"]
        for params in _inputs(key, term, reference.calendars[key][0]):
            mixed, realign = reference.check(params, review(company, params))
            if params["mode"] == "inventory":
                totals["removals"] += 1
                continue
            totals["requests"] += 1
            totals["mixed"] += mixed
            totals["realign"] += realign
            identity = (key, params["roles"][0], _areas(person, params["scope"]), params["days"])
            distinct[identity] = (mixed, realign)
    if not totals["requests"] or not totals["removals"]:
        raise ValueError("Empty request or removal sweep")
    return {
        "as_of": AS_OF.isoformat(),
        "synthetic": True,
        "wide_export": _wide_export(reference, company),
        **totals,
        "distinct_requests": len(distinct),
        "distinct_mixed": sum(m for m, _ in distinct.values()),
        "distinct_realign": sum(r for _, r in distinct.values()),
        "mismatches": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print the aggregate counts as JSON")
    args = parser.parse_args()
    try:
        summary = verify()
    except (KeyError, ValueError, TypeError, IndexError) as error:
        raise SystemExit(f"Peer scope check failed: {error}") from None
    if args.json:
        print(json.dumps(summary, sort_keys=True))
    else:
        print(
            "合成目录 {as_of} · 同岗人数与任务范围核对\n"
            "单列预设 {wide_export[subject]}（{wide_export[days]} 天）· "
            "本区能导出 {wide_export[home]}/{wide_export[peers]}，"
            "同一人能覆盖四区 {wide_export[all_regions]}/{wide_export[peers]}\n"
            "单角色申请 {requests:,} 组，有任务缺口且越界或超期 {mixed:,} 组，"
            "其中 {realign:,} 组判为 realign\n"
            "合并 home 与本区名后 {distinct_requests:,} 组，"
            "有任务缺口且越界或超期 {distinct_mixed:,} 组，其中 {distinct_realign:,} 组判为 realign\n"
            "另核对 {removals} 组试撤。差异 {mismatches}。仅验证合成样例的一致性。".format(
                **summary
            )
        )
