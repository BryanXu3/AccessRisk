"""Synthetic inventory contract, time boundaries and independent replay controls."""

from copy import deepcopy
from random import getstate

import pytest

from accessrisk import governance_batch as batch
from accessrisk.enterprise_fixture import ROLES
from accessrisk.governance_intake import SEED, TABLES, export_sample, load_sample
from scripts.study_governance_batch import MATRIX, OUTPUT, _compare, encode, study


def _grant(source=1, role="orders", scope="east", start=-180, end=30):
    return {
        "source": source,
        "via": "direct" if source == 1 else "group",
        "role": role,
        "scope": scope,
        "start": start,
        "end": end,
    }


def _employee(*grants):
    return {
        "id": "S00001",
        "status": "active",
        "posts": [
            {
                "kind": "primary",
                "dept": "service",
                "job": "agent",
                "duty": "track",
                "start": -180,
                "end": 30,
                "region": "east",
            }
        ],
        "grants": list(grants),
        "events": [],
        "logins": [],
        "coverage": [
            {"system": s, "days": 400, "login_days": 400}
            for s in ("oms", "bi", "crm", "finance", "legacy", "audit")
        ],
    }


def _review(employee):
    return batch._inventory([employee], SEED)["people"][0]


def test_canonical_csv_round_trip_and_seed_independence(tmp_path):
    path = tmp_path / "fixture"
    state = getstate()
    export_sample(path, size=128, seed=9)
    assert {p.stem for p in path.iterdir()} == {"manifest", *TABLES}
    records = load_sample(path, size=128, seed=9)
    assert [r["id"] for r in records] == [f"S{i:05d}" for i in range(1, 129)]
    assert all(set(r) == {"id", "status", *(set(TABLES) - {"people"})} for r in records)
    parsed = study(size=128, seed=9, directory=path)
    assert parsed == study(size=128, seed=9)
    assert parsed["input_sha256"] != study(size=128, seed=10)["input_sha256"]
    assert getstate() == state
    with pytest.raises(FileExistsError):
        export_sample(path, size=128, seed=9)
    with pytest.raises(ValueError):
        load_sample(path, size=128, seed=10)


@pytest.mark.parametrize(
    "size,seed", [(0, 1), (20001, 1), (True, 1), (1, -1), (1, 2**32), (1, False)]
)
def test_reject_bad_settings_before_writing(tmp_path, size, seed):
    with pytest.raises(ValueError):
        export_sample(tmp_path / "fixture", size=size, seed=seed)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "change", ["missing", "extra", "trailing", "modified", "link", "truncated"]
)
def test_reject_inputs_outside_synthetic_format(tmp_path, change):
    path = tmp_path / "sample"
    export_sample(path, size=16)
    target = path / "people.csv"
    if change == "extra":
        (path / "unrelated.csv").write_text("note\n")
    elif change == "missing":
        target.unlink()
    elif change == "link":
        copy = target.rename(tmp_path / "original.csv")
        target.symlink_to(copy)
    else:
        data = target.read_bytes()
        target.write_bytes(
            {
                "trailing": data + b"extra\n",
                "modified": data.replace(b"S00001", b"X00001"),
                "truncated": data[:-1],
            }[change]
        )
    with pytest.raises(ValueError):
        load_sample(path, size=16)


def test_independent_calendar_all_rows_and_snapshot_are_reproducible():
    data = study()
    assert encode(data) == OUTPUT.read_bytes()
    assert set(MATRIX) == set(ROLES)
    rows = data["people"]
    totals = data["totals"]
    assert len({r["id"] for r in rows}) == len(rows) == totals["people"] == 5000
    assert rows == sorted(rows, key=lambda r: (r["priority"], r["id"]))
    assert sum(r["priority"] != "none" for r in rows) == totals["queued"]
    assert sum(data["priorities"].values()) == len(rows)
    comp = data["evaluation"]
    assert comp["daily_mismatches"] == 0
    assert comp["n"] + sum(comp["reasons"].values()) == len(rows)
    assert comp["n"] == sum(r["evaluated"] for r in rows)
    assert comp["primary_only"]["false_positives"] > 0
    for name, metrics in comp["methods"].items():
        assert sum(metrics.values()) == comp["n"]
        assert metrics["tp"] + metrics["fn"] == comp["positive"]
        assert metrics["tn"] + metrics["fp"] == comp["negative"]
        if name == "boundary":
            assert metrics["fp"] == metrics["fn"] == 0
        else:
            assert min(metrics.values()) > 0
    for name, counts in comp["unresolved"].items():
        assert counts["n"] == sum(r["evaluated"] and r[name] == "unknown" for r in rows)
        assert counts["positive"] <= comp["methods"][name]["fn"]
    removals = data["removal"]
    assert removals["n"] + removals["unknown"] == totals["active_grants"]
    assert removals["mismatches"] == 0 < removals["both"]
    assert 0 < removals["both"] < min(removals["remaining"], removals["lost"])
    assert len(set(data["examples"].values())) == 9
    assert data["examples"]["duration"] == "S00116"
    assert data["examples"]["goal"] == "S00829"
    assert (comp["n"], comp["conditions"]["sod"], comp["positive"]) == (4501, 170, 1656)
    assert comp["preflight"] == {"goal_sod": 3, "task_sod": 6}
    assert (removals["n"], removals["lost"], removals["remaining"]) == (7510, 4824, 2441)
    assert removals["term"] == {
        "with_task": 7376,
        "lost": 4884,
        "delayed_only": 60,
        "mixed": 71,
        "mismatches": 0,
    }
    example = next(r for r in rows if r["id"] == data["examples"]["duration"])
    direct, group = example["grants"]
    assert direct["lost"] == group["lost"] == 0
    assert not group["impact"]
    (window,) = direct["impact"]
    assert (window["start"], window["end"]) == (45, 60)
    assert {tuple(data["policy_atoms"][i]) for i in window["items"]} == {
        ("order_summary", f"order_summary_board.{field}", "south")
        for field in ("gross_minor", "order_count", "region")
    }
    goal = next(r for r in rows if r["id"] == data["examples"]["goal"])
    assert goal["goal_sod"] == ["south"] and goal["flags"] == ["missing"]


def test_independent_checks_detect_both_changed_summary_and_grant_claims():
    records = [_employee(_grant())]
    data = batch._inventory(records, SEED)
    data["people"][0]["outside"] = 1
    data["people"][0]["grants"][0]["lost"] = 0
    _compare(data, records)
    assert data["evaluation"]["daily_mismatches"] == data["removal"]["mismatches"] == 1


@pytest.mark.parametrize("corrupt", ["start", "end", "field", "duplicate", "empty"])
def test_calendar_oracle_identifies_changed_period_without_changing_day_zero(corrupt):
    records = [_employee(_grant(end=12), _grant(2, end=3))]
    data = batch._inventory(records, SEED)
    intervals = data["people"][0]["grants"][0]["impact"]
    if corrupt == "empty":
        intervals.clear()
    elif corrupt == "duplicate":
        intervals.append(intervals[0])
    elif corrupt == "field":
        intervals[0]["items"][0] = 0
    else:
        intervals[0][corrupt] -= 1
    _compare(data, records)
    assert data["removal"]["mismatches"] == 0
    assert data["removal"]["term"]["mismatches"] == 1


@pytest.mark.parametrize(
    "start,age,covered,state",
    [
        (-90, 89, 400, "recent"),
        (-90, 90, 400, "stale"),
        (-89, None, 400, "new"),
        (-91, None, 89, "gap"),
        (-90, None, 90, "stale"),
        (-20, 1, 14, "recent"),
    ],
)
def test_system_login_window_uses_only_this_system(start, age, covered, state):
    person = _employee(_grant(start=start), _grant(2, "board"))
    person["logins"] = [{"system": "bi", "age": 0}]
    person["coverage"][0]["login_days"] = covered
    if age is not None:
        person["logins"].append({"system": "oms", "age": age})
    row = _review(person)
    assert row["login_days"] == 0
    systems = {s["system"]: s for s in row["login_systems"]}
    assert systems["oms"]["state"] == state
    assert systems["bi"]["state"] == "recent"
    assert row["system_login"] == (state if state in ("recent", "stale") else "unknown")


@pytest.mark.parametrize("end,expected", [(-11, "new"), (-10, "recent"), (-8, "recent")])
def test_login_across_role_switches_never_proves_use_of_new_action(end, expected):
    person = _employee(_grant(role="order_admin", end=end), _grant(2, start=-10))
    person["logins"] = [{"system": "oms", "age": 40}]
    person["events"] = [
        {"action": "order_export", "region": "east", "age": 40, "result": "success"}
    ]
    row = _review(person)
    assert row["login_systems"][0]["state"] == expected
    assert row["action_idle"] == ("unknown" if end == -11 else "idle")
    assert "observed" not in row["flags"]


def test_operation_and_login_windows_and_legacy_unknown_are_distinct():
    person = _employee(_grant())
    person["logins"] = [{"system": "oms", "age": 0}]
    person["events"] = [{"action": "order_lookup", "region": "east", "age": 1, "result": "denied"}]
    assert _review(person)["action_idle"] == "idle"
    person["coverage"][0]["days"] = 20
    assert _review(person)["action_idle"] == "unknown"
    person["events"][0]["result"] = "success"
    assert _review(person)["action_idle"] == "used"
    person["grants"].append(_grant(2, "legacy"))
    report = batch._inventory([person], SEED)
    _compare(report, [person])
    assert report["removal"]["unknown"] == 2
    assert report["evaluation"]["n"] == 0
    assert all(g["impact"] is None for g in report["people"][0]["grants"])


def test_partial_overlap_can_leave_residual_and_lose_required_cells():
    person = _employee(_grant(role="service"), _grant(2))
    person["posts"][0]["duty"] = "identity"
    before = deepcopy(person)
    result = _review(person)
    assert person == before
    first, second = result["grants"]
    assert first["remaining"] == second["remaining"] == 6
    assert first["lost"] == 4 and second["lost"] == 0
    assert result["missing"] == 0


@pytest.mark.parametrize(
    "end,expected_expiring,expected_overhang", [(1, 6, 0), (2, 0, 0), (3, 0, 6)]
)
def test_temporary_role_with_independent_location_and_exact_end(
    end, expected_expiring, expected_overhang
):
    person = _employee(_grant(), _grant(2, "settle", "south", end=end))
    person["posts"].append(
        {
            "kind": "relief",
            "dept": "finance",
            "job": "reconcile",
            "duty": "settle",
            "region": "south",
            "start": -3,
            "end": 2,
        }
    )
    result = _review(person)
    assert result["outside"] == result["missing"] == 0
    assert result["expiring"] == expected_expiring
    assert result["overhang"] == expected_overhang


def test_same_region_conflict_can_exist_with_no_excess_or_missing_fields():
    person = _employee(_grant(role="maker"), _grant(2, "checker"))
    person["posts"][0].update(duty="verify", dept="finance", job="review", end=7)
    row = _review(person)
    assert row["outside"] == row["missing"] == 0
    assert row["sod"] == ["east"]
    assert row["priority"] == "P0"
    person["grants"][0]["scope"] = "west"
    assert "sod" not in _review(person)


def test_preflight_separates_missing_duties_current_conflicts_and_incompatible_roster():
    person = _employee(_grant(role="maker"))
    person["posts"][0].update(duty="verify", dept="finance", job="review", end=7)
    row = _review(person)
    assert row["goal_sod"] == ["east"]
    assert "sod" not in row and "task_sod" not in row and row["outside"] == 0
    assert row["priority"] == "P1"
    person["grants"][0]["scope"] = "west"
    assert "goal_sod" not in _review(person)
    person["posts"].append(dict(person["posts"][0], duty="submit", job="pay", kind="relief", end=1))
    row = _review(person)
    assert row["task_sod"] == row["goal_sod"] == ["east"] and "sod" not in row
    person["grants"].extend([_grant(2, "maker"), _grant(3, "checker")])
    row = _review(person)
    assert row["sod"] == row["task_sod"] == ["east"] and "goal_sod" not in row
    person["posts"][1]["end"] = 0
    assert "task_sod" not in _review(person)


@pytest.mark.parametrize(
    "other_end,expected",
    [(0, [(0, 7, 6)]), (6, [(6, 7, 6)]), (7, []), (9, [])],
)
def test_remove_only_counts_new_gaps_before_original_expiry(other_end, expected):
    person = _employee(_grant(end=7), _grant(2, end=other_end))
    person["posts"][0]["duty"] = "identity"
    row = _review(person)
    assert row["missing"] == 4 and row["expiring"] == 6
    impact = row["grants"][0]["impact"]
    assert [(s["start"], s["end"], len(s["items"])) for s in impact] == expected


def test_mixed_loss_under_two_simultaneous_posts_respects_each_region_and_end():
    person = _employee(_grant(role="service", scope="all"), _grant(2, end=10))
    person["posts"][0]["duty"] = "identity"
    person["posts"].append(dict(person["posts"][0], kind="relief", region="west", end=2))
    data = batch._inventory([person], SEED)
    _compare(data, [person])
    first, other = data["people"][0]["grants"]
    assert first["lost"] == 14 and not other["impact"]
    assert [(s["start"], s["end"], len(s["items"])) for s in first["impact"]] == [
        (0, 2, 10),
        (0, 30, 4),
        (10, 30, 6),
    ]
    assert data["removal"]["term"]["mixed"] == 1
    assert data["removal"]["term"]["mismatches"] == 0
    person["posts"][1]["region"] = "east"
    assert len(_review(person)["grants"][0]["impact"]) == 2


@pytest.mark.parametrize("table", ["posts", "grants"])
def test_future_starts_do_not_silently_become_zero_loss(table):
    person = _employee(_grant())
    person[table][0]["start"] = 1
    with pytest.raises(ValueError, match="Future starts"):
        _review(person)


def test_vote_deduplicates_peers_and_uses_no_duty_or_reference_labels():
    records = [
        _employee(_grant()),
        _employee(_grant(role="orders"), _grant(2)),
        _employee(_grant(role="board")),
    ]
    for i, record in enumerate(records, 1):
        record["id"] = f"S{i:05d}"

    def inspect():
        return next(r for r in batch._inventory(records, SEED)["people"] if r["id"] == "S00001")

    before = inspect()
    assert (before["peer_role"], before["peer_votes"], before["peer_n"]) == ("board", 1, 2)
    records[0]["posts"][0]["duty"] = "summary"
    after = inspect()
    assert before["outside"] == 0 and after["outside"] == 6
    for key in ("peer_role", "peer_votes", "peer_n", "login_days", "system_login", "action_idle"):
        assert before[key] == after[key]


def test_catalog_extension_cannot_prove_historical_plaintext_access(monkeypatch):
    catalog = batch.build_catalog()
    lookup = next(a for a in catalog["actions"] if a["id"] == "order_lookup")
    lookup["fields"].append("customer.phone")
    monkeypatch.setattr(batch, "build_catalog", lambda: catalog)
    person = _employee(_grant())
    person["events"] = [{"action": "order_lookup", "region": "east", "age": 1, "result": "success"}]
    row = _review(person)
    assert row["action_idle"] == "used" and row["outside"] == 1
    assert row["evidence"]["field"] == "customer.phone"
    assert row["evidence"]["age"] is None and "observed" not in row["flags"]


@pytest.mark.parametrize("age,usage", [(364, "used"), (365, "idle")])
def test_annual_operation_calendar_is_separate_from_login_window(age, usage):
    person = _employee(_grant(role="checker", start=-399))
    person["posts"][0].update(dept="finance", job="standby", duty="close", start=-399)
    person["logins"] = [{"system": "finance", "age": age}]
    person["events"] = [
        {"action": action, "region": "east", "age": age, "result": "success"}
        for action in ("pay_approve", "cash_reconcile")
    ]
    row = _review(person)
    assert row["system_login"] == "stale" and row["action_idle"] == usage


def test_same_job_transfer_keeps_prior_operational_evidence_out_of_current_boundary():
    person = _employee(_grant(role="order_admin", scope="west"), _grant(2, start=-7))
    person["status"] = "moved"
    person["posts"].append({**person["posts"][0], "kind": "previous", "region": "west", "end": -7})
    person["posts"][0]["start"] = -7
    person["events"] = [{"action": "phone_plain", "region": "west", "age": 8, "result": "success"}]
    previous = _review(person)
    assert previous["success_days"] == 8 and "observed" not in previous["flags"]
    person["events"][0]["age"] = 7
    current = _review(person)
    assert current["evidence"]["age"] == 7 and current["evidence"]["region"] == "west"
    assert "observed" in current["flags"]
