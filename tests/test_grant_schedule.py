"""Judge first-choice calendars by expanding each day from the raw synthetic roster."""

from itertools import product

import pytest

from accessrisk.enterprise_catalog import build_catalog
from accessrisk.enterprise_fixture import DUTIES, PEOPLE, PERMITTED_FIELDS, REGIONS, grant
from accessrisk.enterprise_iam import directory
from accessrisk.governance import review
from accessrisk.governance_flow import simulate

# The effective operations here are a separate, flattened reading of the 12 role definitions.
_OPERATIONS = {
    "orders": "order_lookup",
    "contacts": "contact_masked",
    "board": "order_summary",
    "service": "order_lookup contact_masked order_summary",
    "order_admin": "order_lookup order_summary phone_plain order_export",
    "customer_ops": "contact_masked contact_export",
    "callback": "contact_masked phone_plain",
    "settle": "cash_reconcile",
    "maker": "cash_reconcile pay_submit",
    "checker": "cash_reconcile pay_approve",
    "audit": "audit_view",
    "legacy": "legacy_export",
}


@pytest.fixture(scope="module")
def catalog():
    return build_catalog()


def _calendar(catalog, person, report):
    """Use no production expansion, interval, conflict or scheduling helpers."""
    args = report["input"]
    facts = report["facts"]
    plans = facts["solution"]["plans"]
    schedule = facts["schedule"]
    if not plans or not plans[0]["roles"]:
        assert schedule is None
        return
    first = plans[0]
    job = DUTIES[person["duty"]]
    horizon = job["days"]
    regions = list(REGIONS) if job["nationwide"] else [person["region"]]
    columns = {action["id"]: action["fields"] for action in catalog["actions"]}

    def policy(actions):
        result = set()
        for action in actions:
            asset, fields = PERMITTED_FIELDS[action].split(":")
            for field, region in product(fields.split(), regions):
                result.add((action, f"{asset}.{field}", region))
        return result

    def expand(role, scope):
        areas = (
            list(REGIONS) if scope == "all" else [person["region"] if scope == "home" else scope]
        )
        return {
            (action, field, region)
            for action in _OPERATIONS[role].split()
            for field in columns[action]
            for region in areas
        }

    required = policy(job["needs"])
    allowed = required | policy(job["optional"])
    before = [set() for _ in range(horizon)]
    kept = [set() for _ in range(horizon)]
    for index, source in enumerate(person["grants"], 1):
        rights = expand(source["role"], source["scope"])
        for day in range(horizon):
            if source["start"] <= day < source["end"]:
                before[day].update(rights)
                if f"{args['subject']}-G{index}" not in args["remove"]:
                    kept[day].update(rights)

    gaps = {r for held in kept for _, _, r in required - held}
    assert first["areas"] == ([next(iter(gaps))] if len(gaps) == 1 else regions)
    additions = [set() for _ in range(horizon)]
    lines = []
    immediate = staged = 0
    for role, area in product(first["roles"], first["areas"]):
        rights = expand(role, area)
        immediate += horizon * len(rights)
        missing_days = [day for day in range(horizon) if rights & (required - kept[day])]
        if missing_days:
            offset = missing_days[0]
            lines.append(
                {
                    "role": role,
                    "region": area,
                    "offset": offset,
                    "days": horizon - offset,
                    "count": len(rights),
                }
            )
            for day in range(offset, horizon):
                additions[day].update(rights)
                staged += len(rights)

    overlap = set()
    daily = []
    for old, held, added in zip(before, kept, additions, strict=True):
        assert required <= held | added <= allowed
        for region in REGIONS:
            pair = {"pay_submit", "pay_approve"}
            assert not pair <= {a for a, _, r in held | added if r == region}
            if pair <= {a for a, _, r in old | added if r == region}:
                overlap.add(("pay_submit", "pay_approve", region))
        daily.append(
            (
                len(required & held),
                len(required - held),
                len((held | added) - required),
                len(held & added),
            )
        )

    assert schedule["horizon"] == horizon
    assert schedule["lines"] == lines
    assert (schedule["immediate"], schedule["staged"]) == (immediate, staged)
    assert schedule["overlap"] == [list(row) for row in sorted(overlap)]
    assert schedule["split"] is (
        len({item["offset"] for item in lines}) > 1
        or len(lines) < len(first["roles"]) * len(first["areas"])
    )
    decoded = []
    for span in schedule["periods"]:
        assert len(decoded) == span["start"] < span["end"]
        stats = tuple(span[k] for k in ("held", "supplement", "optional", "duplicate"))
        assert not decoded or decoded[-1] != stats
        decoded.extend([stats] * (span["end"] - span["start"]))
    assert decoded == daily


def _case(catalog, person, code, roles=(), *, scope="home", days=None, remove=(), flow=False):
    company = directory(catalog, roster={"P001": person})
    args = {
        "mode": "inventory" if remove else "request",
        "subject": "P001",
        "roles": list(roles),
        "scope": scope,
        "days": 0 if remove else DUTIES[person["duty"]]["days"] if days is None else days,
        "remove": [f"P001-G{i}" for i in remove],
    }
    report = review(company, args)
    assert report["decision"]["code"] == code
    _calendar(catalog, person, report)
    if flow:
        result = simulate(company, args, report["evidence"], "normal")
        if code in {"ready", "sensitive"}:
            assert result["receipts"] == 1
        else:
            assert result["receipts"] == 0
            assert result["events"][0]["code"] == "blocked"
    return report


def test_four_area_calendars_include_omitted_regions_and_common_starts(catalog):
    # Includes equal starts, some permanent regions, partial expiries and exact expiry at H.
    for ends in product((0, 1, 6, 7), repeat=4):
        grants = [
            grant("audit", scope=r, start=-3, end=end)
            for r, end in zip(REGIONS, ends, strict=True)
            if end
        ]
        person = PEOPLE["E302"] | {"grants": grants}
        missing = [r for r, end in zip(REGIONS, ends, strict=True) if end < 7]
        if not missing:
            code = "covered"
        elif len(missing) == 1:
            code = "narrow"
        elif len(set(ends)) > 1:
            code = "stage"
        else:
            code = "renew" if ends[0] else "ready"
        report = _case(catalog, person, code, ["audit"], scope="all")
        if len(missing) == 1:
            facts = report["facts"]
            assert facts["dominated"]
            assert facts["solution"]["plans"][0]["scope"] == missing[0]
            assert facts["schedule"]["immediate"] == 28


@pytest.mark.parametrize(
    "scope, code", [("all", "narrow"), ("west", "ready"), ("home", "ready"), ("east", "missing")]
)
def test_same_net_access_different_gross_award(catalog, scope, code):
    grants = [grant("audit", scope=r, start=-3, end=7) for r in REGIONS if r != "west"]
    person = PEOPLE["E302"] | {"grants": grants, "region": "west"}
    result = _case(catalog, person, code, ["audit"], scope=scope, flow=True)
    assert result["facts"]["solution"]["plans"][0]["scope"] == "west"
    assert result["counts"]["requested"] == (16 if scope == "all" else 4)
    assert result["counts"]["added"] == (0 if scope == "east" else 4)
    assert result["counts"]["missing"] == (4 if scope == "east" else 0)
    assert result["facts"]["dominated"] is (scope == "all")


@pytest.mark.parametrize("end, code, volume", [(7, "renew", 230), (12, "stage", 210)])
def test_latest_duplicate_expiry_and_joint_renewal(catalog, end, code, volume):
    person = PEOPLE["E102"] | {
        "grants": [
            grant("orders", end=3),
            grant("orders", "group", end=7),
            grant("contacts", end=end),
        ]
    }
    report = _case(catalog, person, code, ["orders", "contacts"], flow=True)
    assert report["counts"]["added"] == 0
    schedule = report["facts"]["schedule"]
    assert schedule["staged"] == volume
    assert schedule["periods"][0]["end"] == 7


@pytest.mark.parametrize("board_end, code, volume", [(29, "narrow", 258), (30, "ready", 390)])
def test_carried_optional_board_changes_selected_bundle(catalog, board_end, code, volume):
    person = PEOPLE["E102"] | {"grants": [grant("board", end=board_end), grant("orders", end=7)]}
    schedule = _case(catalog, person, code, ["service"], flow=True)["facts"]["schedule"]
    assert schedule["staged"] == volume
    assert schedule["periods"][0]["duplicate"] == (9 if board_end == 30 else 0)


@pytest.mark.parametrize("days, code", [(27, "missing"), (30, "renew"), (31, "narrow")])
def test_request_duration_starts_today_not_on_proposed_date(catalog, days, code):
    report = _case(catalog, PEOPLE["E112"], code, ["orders"], days=days, flow=True)
    assert report["counts"]["missing"] == (6 if days == 27 else 0)
    assert report["facts"]["schedule"]["lines"] == [
        {"role": "orders", "region": "east", "offset": 3, "days": 27, "count": 6}
    ]


@pytest.mark.parametrize("settle, shortened", [(False, 6), (True, 0)])
def test_conflicting_handover_precedes_old_gap_even_if_reconciliation_survives(
    catalog, settle, shortened
):
    grants = [grant("maker", end=1)] + ([grant("settle")] if settle else [])
    person = PEOPLE["E201"] | {"grants": grants}
    facts = _case(catalog, person, "handover", remove=[1], flow=True)["facts"]
    assert facts["removal"]["shortened"] == shortened
    assert facts["schedule"]["overlap"] == [["pay_submit", "pay_approve", "east"]]


def test_no_handover_conflict_between_distinct_regions(catalog):
    person = PEOPLE["E201"] | {"grants": [grant("maker", scope="west")], "uses": ()}
    facts = _case(catalog, person, "prior_gap", remove=[1])["facts"]
    assert not facts["schedule"]["overlap"]


def test_south_transfer_excludes_old_east_fields(catalog):
    person = PEOPLE["E108"]
    assert _case(catalog, person, "move", remove=[1])["facts"]["schedule"] is None
    facts = _case(catalog, person, "move", remove=[1, 2])["facts"]
    assert [line["region"] for line in facts["schedule"]["lines"]] == ["south"]


def test_blocked_request_never_gets_a_calendar(catalog):
    facts = _case(catalog, PEOPLE["E201"], "sod", ["checker"], flow=True)["facts"]
    assert facts["schedule"] is None


@pytest.mark.parametrize("days, code", [(29, "missing"), (30, "stage"), (31, "narrow")])
def test_new_contacts_now_but_orders_later_needs_separate_requests(catalog, days, code):
    person = PEOPLE["E102"] | {"grants": [grant("orders", end=7)]}
    result = _case(catalog, person, code, ["contacts", "orders"], days=days, flow=True)
    assert result["counts"]["added"] == 4
    assert result["facts"]["schedule"]["staged"] == 258


@pytest.mark.parametrize("removed, day, code", [(1, 7, "prior_gap"), (2, 3, "mixed_gap")])
def test_simulated_removal_delays_until_last_retained_source(catalog, removed, day, code):
    person = PEOPLE["E104"] | {"grants": [grant("orders", end=3), grant("orders", "group", end=7)]}
    result = _case(catalog, person, code, remove=[removed])
    assert result["counts"]["lost"] == 0
    assert result["facts"]["schedule"]["lines"][0]["offset"] == day
    assert result["facts"]["removal"]["prior_missing"] == 6
    assert result["facts"]["removal"]["shortened"] == (0 if removed == 1 else 6)
