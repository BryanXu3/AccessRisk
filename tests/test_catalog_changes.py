"""Paired schema and authorization controls with fixed, independently listed expectations."""

import hashlib
import json
from contextlib import contextmanager
from copy import deepcopy

import pytest

from accessrisk import catalog_changes as changes
from accessrisk.enterprise_catalog import demo_database
from accessrisk.enterprise_fixture import PEOPLE, ROLES
from scripts.study_catalog_changes import OUTPUT, encode

# Manual review of active order lookup grants in the fixture, including duplicates and a leaver.
EXPECTED = {
    ("E103", "east"): [1],
    ("E104", "east"): [1, 2],
    ("E105", "east"): [1],
    ("E106", "east"): [1],
    ("E107", "east"): [1],
    ("E108", "east"): [1],
    ("E108", "south"): [2],
    ("E109", "east"): [2],
    ("E110", "east"): [1],
    ("E111", "east"): [1],
    ("E112", "east"): [1],
}
NO_PREVIOUS_PLAIN = {("E104", "east"), ("E108", "south"), ("E112", "east")}


@pytest.fixture(scope="module")
def cases():
    return {c["id"]: c for c in changes.study()["cases"]}


def test_snapshot_is_deterministic_and_never_changes_the_role_or_hr_fixtures():
    original = deepcopy((PEOPLE, ROLES))
    data = changes.study()
    assert data["summary"] == {
        "people": 20,
        "employed": 19,
        "roles": 12,
        "active_grants": 19,
        "audit_events": 25,
    }
    assert data["synthetic"] and len(data["cases"]) == 6
    assert (PEOPLE, ROLES) == original
    assert encode(data) == OUTPUT.read_bytes() == encode(changes.study())


@pytest.mark.parametrize(
    "case,change",
    [
        ("mask_plain", "weakened"),
        ("mask_failed", "unverified"),
        ("wildcard", "added"),
        ("repair", "removed"),
    ],
)
def test_subject_area_source_counts_and_departure_are_distinct(cases, case, change):
    item = cases[case]
    rows = item["holders"]
    actual = {(r["subject"], r["region"]): r["grants"] for r in rows}
    assert len(rows) == len(EXPECTED)
    assert actual == {(s, r): [f"{s}-G{n}" for n in grants] for (s, r), grants in EXPECTED.items()}
    assert {r["subject"] for r in rows if r["status"] == "left"} == {"E109"}
    assert item["changed_fields"] == [item["field"]] and item["changed_actions"] == ["order_lookup"]
    assert all(r["change"] == change and r["field"] == item["field"] for r in rows)
    impact = item["impact"]
    assert (impact["people"], impact["areas"], impact["sources"]) == (9, 10, 11)
    assert impact["left_people"] == impact["left_sources"] == 1
    assert impact[change] == 10
    assert sum(impact[k] for k in ("weakened", "unverified", "added", "removed")) == 10


@pytest.mark.parametrize("case", ["mask_plain", "wildcard"])
def test_verified_new_route_and_first_cleartext_reachability_are_different(cases, case):
    item = cases[case]
    impact = item["impact"]
    assert (
        impact["new_plain_areas"],
        impact["first_plain_areas"],
        impact["first_plain_people"],
    ) == (10, 3, 2)
    before_empty = {(r["subject"], r["region"]) for r in item["holders"] if not r["had_plain"]}
    assert before_empty == NO_PREVIOUS_PLAIN
    for r in item["holders"]:
        assert set(r["current_plain_actions"]) == set(r["previous_plain_actions"]) | {
            "order_lookup"
        }
        if r["had_plain"]:
            assert r["previous_plain_actions"] == ["order_export", "phone_plain"]
    after = item["after"]
    assert after["complete"] and after["protection"] == "plain" and after["level"] == 4
    assert after["plain_match"] == after["valid_rows"] == 9


def test_same_name_same_width_no_extra_cells_but_independent_protection_fails(cases):
    case = cases["mask_plain"]
    before, after = case["before"], case["after"]
    assert before["protection"] == "masked" and before["mask_match"] == before["valid_rows"] == 9
    assert before["action_columns"] == after["action_columns"] == 6
    assert case["impact"]["added"] == 0
    request = case["request"]["after"]
    assert request["outside"] == request["missing"] == 0
    assert request["code"] == "protection"
    assert {r["cause"] for r in request["protection_breaches"]} == {
        "level",
        "protection",
        "transform",
    }


def test_unverified_protection_is_not_positive_evidence_of_plaintext(cases):
    item = cases["mask_failed"]
    after = item["after"]
    assert after["valid_rows"] == 9 and after["mask_match"] == after["plain_match"] == 0
    assert after["protection"] == "unknown" and not after["complete"]
    assert "unverified" in after["issues"]
    assert item["impact"]["new_plain_areas"] == item["impact"]["weakened"] == 0
    assert item["request"]["after"]["code"] == "unknown"
    assert all(r["had_plain"] == r["has_plain"] for r in item["holders"])


def test_same_new_sql_column_different_action_exposure_and_narrow_repair(cases):
    wide, narrow, repair = (cases[k] for k in ("wildcard", "explicit", "repair"))
    for case in (wide, narrow):
        assert not case["before"]["field_present"] and case["after"]["field_present"]
        assert case["before"]["view_columns"] == 6 and case["after"]["view_columns"] == 7
        assert case["after"]["plain_match"] == 9
    assert wide["after"]["projected"] and wide["after"]["action_columns"] == 7
    assert not narrow["after"]["projected"] and narrow["after"]["action_columns"] == 6
    assert wide["impact"]["outside_added"] == 10
    assert wide["request"]["after"]["outside"] == 1 and wide["request"]["after"]["code"] == "no_fit"
    assert repair["before"] == wide["after"] and repair["after"] == narrow["after"]
    assert repair["impact"]["required_lost"] == 0 and repair["impact"]["closed_plain_areas"] == 3
    assert (
        repair["request"]["after"]["code"] == "ready" and repair["request"]["after"]["missing"] == 0
    )
    assert repair["request"]["old_review"] == "blocked"


@pytest.mark.parametrize("case", ["explicit", "unrelated"])
def test_global_catalog_revision_expires_evidence_without_claiming_staff_impact(cases, case):
    item = cases[case]
    assert item["before"]["revision"] != item["after"]["revision"]
    assert item["changed_fields"] == [item["field"]]
    assert not item["changed_actions"] and not item["holders"] and not any(item["impact"].values())
    req = item["request"]
    assert req["before"] == req["after"] and req["after"]["code"] == "ready"
    assert req["old_review"] == "stale" and req["evidence_changed"]


def test_frozen_successes_only_describe_the_earlier_projection(cases):
    for key, item in cases.items():
        hist = item["history"]
        assert hist["events"] == 25 and hist["lookup_success"] == 10 and hist["changed"] == 0
        assert hist["field_success"] == (10 if key in ("mask_plain", "mask_failed") else 0)
        assert hist["post_change"] is None
        if key != "repair":
            assert item["request"]["old_review"] == "stale"


def test_result_contains_no_sample_values_even_if_valid_inputs_differ(monkeypatch):
    @contextmanager
    def altered_database():
        with demo_database() as con:
            con.execute("""UPDATE customer SET phone=substr(phone,5)||substr(phone,1,4)
                       WHERE length(phone)>=8 AND phone NOT GLOB '*[^0-9]*'""")
            con.execute("UPDATE service_ticket SET note='synthetic row content'")
            yield con

    original = encode(changes.study())
    monkeypatch.setattr(changes, "demo_database", altered_database)
    assert encode(changes.study()) == original


@pytest.mark.parametrize("case", [None, {}, False, "", "unlisted", "SELECT *"])
def test_only_the_six_registered_local_interventions_can_be_requested(case):
    with pytest.raises(ValueError, match="registered catalog change"):
        changes.compare_change(case)


def test_changes_to_unrelated_employee_or_operation_invalidate_the_pair(monkeypatch):
    before, after = changes._paired("mask_plain")
    monkeypatch.setattr(changes, "_paired", lambda _: (before, after))
    after["company"]["people"]["E104"]["audit"][0]["fields"].append("order_masked.phone_raw")
    with pytest.raises(ValueError, match="audit evidence"):
        changes.compare_change("mask_plain")
    after["company"]["people"]["E102"]["region"] = "west"
    with pytest.raises(ValueError, match="employee roster"):
        changes.compare_change("mask_plain")


def test_projection_policy_changes_revision_before_the_first_added_column(cases):
    wide = cases["wildcard"]["before"]
    narrow = cases["explicit"]["before"]
    assert wide["action_columns"] == narrow["action_columns"] == 6
    assert wide["definition_sha256"] == narrow["definition_sha256"]
    assert wide["projection"] == "wildcard" and narrow["projection"] == "explicit"
    assert wide["revision"] != narrow["revision"]
    assert (
        cases["wildcard"]["after"]["definition_sha256"]
        == cases["explicit"]["after"]["definition_sha256"]
    )


def test_equivalent_view_output_with_different_ddl_expires_old_review():
    metadata = json.loads(changes.METADATA.read_text(encoding="utf-8"))
    with demo_database() as con:
        before = changes._scan(con, metadata, changes.PHONE)
        query = "SELECT sql FROM main.sqlite_schema WHERE type='view' AND name='order_masked'"
        original = con.execute(query).fetchone()[0]
        con.execute("DROP VIEW order_masked")
        con.execute(original + " WHERE 1=1")
        after = changes._scan(con, metadata, changes.PHONE)
        observed = con.execute(query).fetchone()[0]
    assert after["state"]["definition_sha256"] == hashlib.sha256(observed.encode()).hexdigest()
    assert before["state"]["definition_sha256"] != after["state"]["definition_sha256"]
    assert before["state"]["revision"] != after["state"]["revision"]
    assert before["state"]["mask_match"] == after["state"]["mask_match"] == 9
    assert changes._changes(before, after) == ([], [])
    assert not changes._impact(before, after)[0]
    assert changes._request(before, after)["old_review"] == "stale"
