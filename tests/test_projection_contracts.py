"""A task names columns and requires a particular transformation and origin."""

import sqlite3
from contextlib import closing
from copy import deepcopy

import pytest

from accessrisk.enterprise_catalog import build_catalog
from accessrisk.enterprise_fixture import PERMITTED_FIELDS, defaults
from accessrisk.enterprise_iam import directory
from accessrisk.governance import review
from accessrisk.governance_flow import ReceiptBook
from accessrisk.projection_contracts import OPERATIONS, PROMISES, check_actions


def find(catalog, name):
    return next(row for row in catalog["fields"] + catalog["actions"] if row["id"] == name)


@pytest.fixture(scope="module")
def sample():
    return build_catalog()


@pytest.fixture
def current(sample):
    return deepcopy(sample)


def selection():
    return dict(defaults()["wide"]["input"], roles=["orders"], scope="home", days=30)


def test_policy_enumerates_all_approved_outputs_and_their_ancestors(sample):
    assert OPERATIONS.keys() == PERMITTED_FIELDS.keys()
    assert not any(check_actions(sample).values())
    queue = []
    for key, definition in PERMITTED_FIELDS.items():
        asset, columns = definition.split(":")
        stated = {asset + "." + column for column in columns.split()}
        assert stated == set(find(sample, key)["fields"])
        queue.extend(stated)
    seen = set()
    while queue:
        output = queue.pop()
        if output not in seen:
            seen.add(output)
            queue.extend(find(sample, output)["upstream"])
    assert set(PROMISES) == seen and len(seen) == 56


def test_raw_with_identical_projection_is_stopped_on_request_and_on_inventory(current):
    request = selection()
    original = review(directory(current), request)
    assert original["decision"]["code"] == "ready"
    find(current, "order_masked.phone").update(protection="plain", transform="copy", level=4)
    find(current, "order_lookup").update(exposure="plain", level=4)
    company = directory(current)
    after = review(company, request)
    inventory = review(company, defaults()["duplicate"]["input"])
    assert original["sets"] == after["sets"]
    for case in [after, inventory]:
        assert case["decision"]["code"] == "protection"
        assert not case["facts"]["solution"]["plans"]
        assert {e["cause"] for e in case["facts"]["protection_breaches"]} == {
            "protection",
            "transform",
            "level",
        }
    assert after["evidence"] != original["evidence"]
    with closing(sqlite3.connect(":memory:")) as connection:
        book = ReceiptBook(connection, original)
        assert book.advance(0, "E101", company) == "stale"
        assert connection.execute("SELECT COUNT(*) FROM simulation").fetchone() == (0,)


@pytest.mark.parametrize(
    "field,capability",
    [
        ("order_masked.phone", "order_lookup"),
        ("customer_masked.phone", "contact_masked"),
        ("reconciliation.account_tail", "cash_reconcile"),
        ("order_summary_board.gross_minor", "order_summary"),
        ("order_summary_board.order_count", "order_summary"),
        ("order_summary_board.region", "order_summary"),
    ],
)
def test_policy_detects_lost_mask_or_aggregation_without_relying_on_level(
    current, field, capability
):
    find(current, field).update(protection="plain", transform="copy")
    issues = check_actions(current)[capability]
    assert {issue["cause"] for issue in issues} == {"protection", "transform"}


@pytest.mark.parametrize(
    "field,change",
    [
        ("order_detail.phone", {"upstream": ["customer.email"]}),
        ("order_detail.phone", {"type": "BLOB"}),
        ("order_detail.phone", {"complete": False}),
        ("customer.phone", {"level": 3}),
        ("order_lookup", {"system": "finance"}),
        ("order_lookup", {"external": 0}),
        ("order_lookup", {"external": True}),
        ("order_lookup", {"operation": "export"}),
    ],
)
def test_misrouted_action_or_intermediate_only_blocks_related_permissions(current, field, change):
    find(current, field).update(**change)
    company = directory(current)
    result = review(company, selection())
    assert result["decision"]["code"] == "protection"
    assert {e["at"] for e in result["facts"]["protection_breaches"]} == {field}
    assert review(company, defaults()["audit"]["input"])["decision"]["code"] == "ready"


def test_incomplete_data_is_not_proof_of_plaintext(current):
    find(current, "order_masked.phone").update(complete=False, protection="unknown")
    find(current, "order_lookup")["complete"] = False
    result = review(directory(current), selection())
    assert result["decision"]["code"] == "unknown"
    assert result["facts"]["protection_breaches"][0]["actual"] == "unknown"


def test_unsafe_role_is_also_excluded_from_recommendations(current):
    find(current, "order_masked.phone")["transform"] = "copy"
    other = selection() | {"roles": ["contacts"]}
    case = review(directory(current), other)
    assert not case["facts"]["solution"]["plans"]
    assert case["decision"]["code"] == "no_fit"


@pytest.mark.parametrize("section", ["fields", "actions"])
def test_duplicate_evidence_fails_closed(current, section):
    current[section].append(current[section][0])
    with pytest.raises(ValueError, match="Duplicate"):
        check_actions(current)


def test_policy_change_requires_scanning_the_directory_again(sample, monkeypatch):
    company = directory(sample)
    monkeypatch.setitem(OPERATIONS, "order_lookup", ("oms", "export", True))
    with pytest.raises(ValueError, match="current data policy"):
        review(company, selection())
    assert review(directory(sample), selection())["decision"]["code"] == "protection"
