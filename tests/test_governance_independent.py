"""Recompute the synthetic business cases from raw assignments, by calendar day."""

import json
from datetime import timedelta
from pathlib import Path
from random import Random

import pytest

from accessrisk import enterprise_fixture
from accessrisk.enterprise_catalog import build_catalog
from accessrisk.enterprise_fixture import (
    AS_OF,
    DUTIES,
    PEOPLE,
    PERMITTED_FIELDS,
    REGIONS,
    REQUESTS,
    REVIEWS,
    ROLES,
    duty,
    grant,
)
from accessrisk.enterprise_iam import directory, peers
from accessrisk.governance import review
from accessrisk.governance_flow import workbench_snapshot


def _date(n):
    return (AS_OF + timedelta(days=n)).isoformat()


def _request(subject, *roles, days=30, scope="home"):
    return {
        "mode": "request",
        "subject": subject,
        "roles": list(roles),
        "scope": scope,
        "days": days,
        "remove": [],
    }


def _remove(subject, *indexes):
    ids = [f"{subject}-G{i}" for i in indexes]
    return {
        "mode": "inventory",
        "subject": subject,
        "roles": [],
        "scope": "home",
        "days": 0,
        "remove": ids,
    }


def _change(monkeypatch, subject, **overrides):
    monkeypatch.setitem(PEOPLE, subject, PEOPLE[subject] | overrides)


def _cells(rows):
    cells = [(r["action"], field, r["region"]) for r in rows for field in r["fields"]]
    assert len(cells) == len(set(cells))
    return set(cells)


def _catalog_rights(catalog):
    """Propagate sets to a fixed point without walking the production role paths."""
    columns = {a["id"]: a["fields"] for a in catalog["actions"]}
    rights = {
        key: {(code, field) for code in role["actions"] for field in columns[code]}
        for key, role in ROLES.items()
    }
    for _ in range(len(ROLES)):
        for key, role in ROLES.items():
            for parent in role["includes"]:
                rights[key].update(rights[parent])
    return rights


def _calendar(report, rights):
    args = report["input"]
    subject = args["subject"]
    employee = PEOPLE[subject]
    task = DUTIES[employee["duty"]]
    home = [employee["region"]]
    areas = list(REGIONS) if task["nationwide"] else home
    period = range(max(1, task["days"]))

    def policy(actions):
        result = set()
        for code in actions:
            asset, names = PERMITTED_FIELDS[code].split(":")
            result.update((code, f"{asset}.{name}", r) for r in areas for name in names.split())
        return result

    def expand(roles, scope):
        regions = {"home": home, "all": list(REGIONS)}.get(scope, [scope])
        return {(a, f, r) for key in roles for a, f in rights[key] for r in regions}

    required = policy(task["needs"])
    allowed = required | policy(task["optional"])
    before, removed = set(), set()
    retained = [set() for _ in period]
    for i, g in enumerate(employee["grants"], 1):
        cells = expand([g["role"]], g["scope"])
        for n in period:
            if g["start"] <= n < g["end"]:
                if not n:
                    before.update(cells)
                if f"{subject}-G{i}" in args["remove"]:
                    removed.update(cells)
                else:
                    retained[n].update(cells)

    offer = expand(args["roles"], args["scope"])
    selected = removed if args["mode"] == "inventory" else offer
    daily = [retained[n] | offer if n < args["days"] else retained[n] for n in period]
    after = daily[0]
    missing = set.union(*(required - day for day in daily))
    expected = {
        "required": required,
        "allowed": allowed,
        "before": before,
        "after": after,
        "requested": offer,
        "selected": selected,
        "added": after - before,
        "outside_before": before - allowed,
        "outside_after": after - allowed,
        "outside_added": after - allowed - before,
        "lost": before - after,
        "residual": selected & retained[0],
        "missing": missing,
        "missing_now": required - after,
        "expiring": missing & after,
        "optional": (after & allowed) - required,
    }
    for group, cells in expected.items():
        assert _cells(report["sets"][group]) == cells, (args, group)
        assert report["counts"][group] == len(cells)
    assert report["deadline"] == _date(task["days"])

    def check_day(cells):
        assert required <= cells <= allowed
        for r in REGIONS:
            assert not {"pay_submit", "pay_approve"} <= {a for a, _, region in cells if region == r}

    if report["decision"]["code"] in {"ready", "sensitive"}:
        assert args["mode"] == "request" and employee["status"] != "left"
        assert args["days"] <= task["days"]
        for cells in daily:
            check_day(cells)
    for plan in report["facts"]["solution"]["plans"]:
        assert plan["until"] == _date(task["days"])
        assert set(plan["starts"]) == set(plan["roles"])
        additions = expand(plan["roles"], plan["scope"])
        assert _cells(plan["permissions"]) == additions
        for n in period:
            active = [role for role, start in plan["starts"].items() if start <= _date(n)]
            check_day(retained[n] | expand(active, plan["scope"]))
        last_day = retained[-1] | additions
        assert plan["total"] == len(last_day)
        assert plan["extra"] == len(last_day - required)
        assert plan["added"] == len(last_day - retained[-1])


def test_calendar_all_demos_recommendations_and_flow_bindings():
    data = workbench_snapshot()
    rights = _catalog_rights(data["catalog"])
    assert data["cases"].keys() == REQUESTS.keys() | REVIEWS.keys()
    assert len(data["cases"]) == 22
    originals = {c["report"]["evidence"]: c["report"] for c in data["cases"].values()}
    assert len(originals) == len(data["cases"])
    assert data["alternatives"].keys() <= originals.keys()
    for evidence, alternative in data["alternatives"].items():
        assert alternative["input"]["subject"] == originals[evidence]["input"]["subject"]
    eligible = set()
    for report in (*originals.values(), *data["alternatives"].values()):
        _calendar(report, rights)
        if report["decision"]["code"] in {"ready", "sensitive"}:
            eligible.add(report["evidence"])
    assert eligible and data["flows"].keys() == eligible
    for evidence, scenarios in data["flows"].items():
        assert scenarios.keys() == data["scenarios"].keys()
        assert all(flow["evidence"] == evidence for flow in scenarios.values())


def test_calendar_seeded_combinations(monkeypatch):
    rng = Random(20261213)
    catalog = build_catalog()
    rights = _catalog_rights(catalog)
    roster = list(PEOPLE)
    scopes = ["home", "all", *REGIONS]
    for i in range(240):
        subject = rng.choice(roster)
        term = max(1, DUTIES[PEOPLE[subject]["duty"]]["days"])
        ends = [1, max(1, term - 1), term, term + 1]
        grants = [
            grant(rng.choice(list(ROLES)), "组", scope=rng.choice(scopes), end=rng.choice(ends))
            for _ in range(rng.randrange(1, 5))
        ]
        _change(monkeypatch, subject, grants=grants)
        if i % 2:
            selection = _remove(
                subject, *rng.sample(range(1, len(grants) + 1), rng.randint(1, len(grants)))
            )
        else:
            selection = _request(
                subject,
                *rng.sample(list(ROLES), rng.randint(1, 3)),
                scope=rng.choice(scopes),
                days=rng.choice(ends),
            )
        _calendar(review(directory(catalog), selection), rights)


def test_empty_unknown_projection_blocks_held_and_requested_rights(monkeypatch):
    catalog = build_catalog()
    next(a for a in catalog["actions"] if a["id"] == "legacy_export")["fields"] = []
    for held, extra in [([grant("legacy")], []), ([], ["legacy"])]:
        _change(monkeypatch, "E102", grants=held)
        report = review(directory(catalog), _request("E102", "orders", "contacts", *extra))
        assert report["decision"]["code"] == "unknown"
        assert report["facts"]["unknown"] == ["legacy_export"]
        assert not report["facts"]["solution"]["plans"]


def test_new_raw_column_cannot_rewrite_duty_or_past_success():
    catalog = build_catalog()
    audit = directory(catalog)["people"]["E104"]["audit"]
    lookup = next(a for a in catalog["actions"] if a["id"] == "order_lookup")
    lookup["fields"].append("customer.phone")
    company = directory(catalog)
    person = company["people"]["E104"]
    assert person["audit"] == audit
    assert "customer.phone" not in person["effective"][0]["recent_fields"]
    result = review(company, _remove("E104", 1, 2))
    assert _cells(result["sets"]["outside_before"]) == {("order_lookup", "customer.phone", "east")}
    assert not result["facts"]["recent_extra"]
    lookup["fields"].remove("customer.phone")
    lookup["fields"].remove("order_masked.phone")
    reduced = review(directory(catalog), _request("E102", "orders", "contacts"))
    assert _cells(reduced["sets"]["missing"]) == {("order_lookup", "order_masked.phone", "east")}
    assert not reduced["facts"]["solution"]["plans"]


@pytest.mark.parametrize(
    "end,region,connected",
    [
        (-11, "east", False),
        (-10, "east", True),
        (-9, "east", True),
        (0, "east", True),
        (0, "south", False),
    ],
)
def test_previous_grant_counts_only_on_unbroken_regional_history(
    monkeypatch, end, region, connected
):
    grants = [
        grant("order_admin", start=-180, end=-30),
        grant("order_admin", "轮班组", scope=region, start=-30, end=end),
        grant("order_admin", "在岗组", start=-10),
    ]
    _change(monkeypatch, "E103", grants=grants, uses=(("order_export", 45),))
    company = directory(build_catalog())
    row = next(r for r in company["people"]["E103"]["effective"] if r["action"] == "order_export")
    assert [p["grant"] for p in row["sources"]] == ["E103-G3"]
    assert row["continuous_since"] == _date(-180 if connected else -10)
    assert row["last_success_days"] == (45 if connected else None)
    assert row["usage"] == ("used" if connected else "new")
    result = review(company, _remove("E103", 3))
    assert result["facts"]["recent_extra"] is connected
    assert result["decision"]["code"] == ("investigate" if connected else "replace")


@pytest.mark.parametrize(
    "gap,age,result,usage",
    [
        ("oms", 19, "success", "used"),
        ("oms", 20, "success", "incomplete"),
        ("oms", 19, "denied", "incomplete"),
        ("", 89, "success", "used"),
        ("", 90, "success", "dormant"),
    ],
)
def test_system_login_does_not_substitute_for_operation_coverage(
    monkeypatch, gap, age, result, usage
):
    _change(monkeypatch, "E106", login={"oms": 0}, gap=gap, uses=(("order_export", age, result),))
    company = directory(build_catalog())
    row = next(r for r in company["people"]["E106"]["effective"] if r["action"] == "order_export")
    assert row["last_login_days"] == 0 and row["usage"] == usage
    assert row["denied"] == int(result == "denied")
    report = review(company, _remove("E106", 1))
    assert (
        report["decision"]["code"]
        == {"used": "investigate", "incomplete": "logs", "dormant": "replace"}[usage]
    )


def test_staggered_renewals_wait_for_last_grant_by_action(monkeypatch):
    grants = [grant("orders", end=3), grant("orders", "派单组", end=7), grant("contacts", end=12)]
    _change(monkeypatch, "E102", grants=grants)
    catalog = build_catalog()
    report = review(directory(catalog), _request("E102", "orders", "contacts"))
    _calendar(report, _catalog_rights(catalog))
    plan = report["facts"]["solution"]["plans"][0]
    assert plan["starts"] == {"orders": _date(7), "contacts": _date(12)}
    assert (plan["delayed"], plan["days"]) == (7, 23)


@pytest.mark.parametrize(
    "end,missing_now,expiring", [(0, 6, 0), (1, 0, 6), (29, 0, 6), (30, 0, 0), (31, 0, 0)]
)
def test_removing_one_duplicate_respects_exact_end_of_other_path(
    monkeypatch, end, missing_now, expiring
):
    _change(monkeypatch, "E104", grants=[grant("orders"), grant("orders", "派单组", end=end)])
    company = directory(build_catalog())
    report = review(company, _remove("E104", 1))
    counts = report["counts"]
    assert counts["lost"] == counts["missing_now"] == missing_now
    assert counts["expiring"] == expiring
    assert counts["residual"] == 6 - missing_now
    expected = "keep" if end < 30 else "redundant" if end == 30 else "check_term"
    assert report["decision"]["code"] == expected
    retained = report["facts"]["term"]["retained"]
    assert retained["item_days"] == 6 * max(end - 30, 0)
    assert retained["items"] == (6 if end > 30 else 0)
    if end == 0:
        with pytest.raises(ValueError):
            review(company, _remove("E104", 2))


def test_remove_allowed_but_unnecessary_and_reject_broader_request(monkeypatch):
    _change(
        monkeypatch, "E104", grants=[grant("board"), grant("orders")], uses=(("order_summary", 1),)
    )
    company = directory(build_catalog())
    optional = review(company, _remove("E104", 1))
    assert optional["decision"]["code"] == "optional"
    assert optional["counts"]["lost"] == 3 and optional["counts"]["missing"] == 0
    excess = review(company, _request("E104", "order_admin", scope="all"))
    assert excess["counts"]["outside_added"] > 0
    assert excess["decision"]["code"] == "excess"
    assert excess["facts"]["solution"]["plans"][0]["roles"] == []


@pytest.mark.parametrize(
    "subject,role,scope,days,requested,missing_now,expiring",
    [
        ("E101", "contacts", "home", 30, 4, 6, 0),
        ("E101", "orders", "south", 30, 6, 6, 0),
        ("E102", "board", "home", 60, 3, 10, 0),
        ("E302", "board", "home", 7, 3, 16, 0),
        ("E112", "contacts", "home", 30, 4, 0, 6),
    ],
)
def test_wrong_scope_or_duration_with_gaps_requires_reselection(
    subject, role, scope, days, requested, missing_now, expiring
):
    company = directory(build_catalog())
    report = review(company, _request(subject, role, scope=scope, days=days))
    counts = report["counts"]
    assert (counts["requested"], counts["missing_now"], counts["expiring"]) == (
        requested,
        missing_now,
        expiring,
    )
    assert counts["outside_after"] or report["facts"]["too_long"]
    assert report["decision"]["code"] == "realign"
    assert report["decision"]["title"] == "申请范围与任务不符"
    assert "不要直接叠加" in report["decision"]["detail"]
    plan = report["facts"]["solution"]["plans"][0]
    assert plan["roles"] and _cells(report["sets"]["missing"]) <= _cells(plan["permissions"])


@pytest.mark.parametrize(
    "subject,role,expected",
    [
        ("E101", "legacy", "unknown"),
        ("E201", "board", "sod"),
        ("E401", "board", "no_fit"),
        ("E102", "board", "existing"),
    ],
)
def test_blocking_conditions_still_precede_reselection(subject, role, expected):
    roster = PEOPLE | {"E102": PEOPLE["E102"] | {"grants": [grant("audit")]}}
    company = directory(build_catalog(), roster=roster)
    report = review(company, _request(subject, role, scope="all", days=60))
    assert report["counts"]["outside_after"] and report["counts"]["missing"]
    assert report["decision"]["code"] == expected
    assert not report["facts"]["solution"]["plans"]


def test_short_lived_source_disqualifies_only_conflicting_candidate(monkeypatch):
    policy = duty("对账", "测试可选职责", "cash_reconcile", "pay_submit pay_approve")
    monkeypatch.setitem(DUTIES, "settle", policy)
    _change(monkeypatch, "E203", grants=[grant("maker", end=1)])
    catalog = build_catalog()
    report = review(directory(catalog), _request("E203", "settle"))
    _calendar(report, _catalog_rights(catalog))
    plans = report["facts"]["solution"]["plans"]
    assert plans[0]["roles"] == ["settle"]
    assert all("checker" not in plan["roles"] for plan in plans)


def test_transfer_within_region_and_departmental_peers(monkeypatch):
    grants = [grant("order_admin", "旧部门组"), grant("orders", "新部门组")]
    _change(monkeypatch, "E108", department="新部门", grants=grants)
    sample = PEOPLE["E108"] | {
        "status": "active",
        "grants": [grant("orders"), grant("orders", "组")],
    }
    for key, overrides in {
        "P1": {},
        "P2": {"status": "left"},
        "P3": {"department": "旧部门"},
        "P4": {"job": "其他岗位"},
        "P5": {"region": "east"},
        "P6": {"grants": [grant("orders", scope="east")]},
    }.items():
        monkeypatch.setitem(PEOPLE, key, sample | overrides)
    company = directory(build_catalog())
    result = review(company, _remove("E108", 1))
    assert result["decision"]["code"] == "move"
    assert "当前区域与旧岗不一致" not in result["decision"]["detail"]
    assert {r for _, _, r in _cells(result["sets"]["outside_before"])} == {"south"}
    cohort = peers(company, company["people"]["E108"])
    assert cohort["size"] == 2
    assert cohort["actions"] == [{"action": "order_lookup", "holders": 1}]


def test_peer_coverage_intersects_current_holders_per_operation_and_selected_region():
    def employee(*grants):
        return PEOPLE["E102"] | {"grants": list(grants)}

    roster = {
        "P001": employee(grant("orders", scope="south"), grant("service", scope="west")),
        "P002": employee(grant("orders", scope="all", end=1), grant("orders", "组", end=1)),
        "P003": employee(*(grant("orders", scope=r) for r in REGIONS)),
        "P004": employee(grant("orders"), grant("orders", scope="west")),
        "P005": employee(grant("orders", scope="south"), grant("orders", scope="north")),
        "P006": employee(grant("orders"), grant("service", scope="all", end=0)),
        "P007": employee(grant("service", scope="all")) | {"status": "left", "duty": "ended"},
    }
    company = directory(build_catalog(), roster=roster)
    for scope, regional, total in [
        ("home", {"east": 4}, 4),
        ("south", {"south": 3}, 3),
        ("all", {"east": 4, "south": 3, "west": 3, "north": 3}, 2),
    ]:
        cohort = review(company, _request("P001", "orders", scope=scope))["peers"]
        assert cohort["size"] == 5 and not cohort["small"]
        assert cohort["actions"] == [{"action": "order_lookup", "holders": 4}]
        assert cohort["coverage"] == [
            {
                "action": "order_lookup",
                "regions": list(regional),
                "holders": total,
                "by_region": regional,
            }
        ]

    # Removal uses the actual source areas, which can differ by action on the same ticket.
    removed = review(company, _remove("P001", 1, 2))
    assert company["people"]["P001"]["region"] == "east"
    assert removed["input"]["scope"] == "home"
    assert removed["scope"] == ["south", "west"]
    assert removed["peers"]["coverage"] == [
        {"action": "contact_masked", "regions": ["west"], "holders": 0, "by_region": {"west": 0}},
        {
            "action": "order_lookup",
            "regions": ["south", "west"],
            "holders": 2,
            "by_region": {"south": 3, "west": 3},
        },
        {"action": "order_summary", "regions": ["west"], "holders": 0, "by_region": {"west": 0}},
    ]


def test_map_counts_only_grants_and_observations_on_each_field_branch():
    data = workbench_snapshot()
    catalog = data["catalog"]
    rights = _catalog_rights(catalog)
    # Propagate direct observations back to sources. A sibling branch cannot enter the result.
    sources = {field["id"]: {field["id"]} for field in catalog["fields"]}
    for edge in catalog["lineage"]:
        sources[edge["dst"]].add(edge["src"])
    for mid, ancestors in sources.items():
        for upstream in sources.values():
            if mid in upstream:
                upstream.update(ancestors)

    held, observed = set(), set()
    projections = Path(enterprise_fixture.__file__).with_name("operation_projections_v1.json")
    columns = json.loads(projections.read_text())
    for key, employee in PEOPLE.items():
        region = employee["region"]
        for i, g in enumerate(employee["grants"], 1):
            if not g["start"] <= 0 < g["end"]:
                continue
            areas = {"all": list(REGIONS), "home": [region]}.get(g["scope"], [g["scope"]])
            for code, field in rights[g["role"]]:
                for src in sources[field]:
                    held.update(
                        (src, key, employee["status"], code, area, field, f"{key}-G{i}")
                        for area in areas
                    )
        for i, entry in enumerate(employee["uses"], 1):
            code, age = entry[:2]
            if len(entry) >= 3 and entry[2] != "success":
                continue
            area = entry[3] if len(entry) > 3 else region
            if age >= employee["tenure"] or age >= (
                20 if employee["gap"] == columns[code]["system"] else 400
            ):
                continue
            for field in columns[code]["fields"]:
                observed.update(
                    (src, key, code, area, field, f"{key}-A{i}", _date(-age))
                    for src in sources[field]
                )

    assert data["fields"].keys() == sources.keys()
    actual_held = [
        (src, h["subject"], h["status"], cap["action"], cap["region"], field, source)
        for src, branch in data["fields"].items()
        for h in branch["holders"]
        for cap in h["capabilities"]
        for field in cap["fields"]
        for source in cap["grants"]
    ]
    actual_events = [
        (src, event["subject"], event["action"], event["region"], field, event["id"], event["date"])
        for src, branch in data["fields"].items()
        for event in branch["events"]
        for field in event["fields"]
    ]
    assert sorted(actual_held) == sorted(held)
    assert sorted(actual_events) == sorted(observed)
