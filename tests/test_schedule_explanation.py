"""Check individual reversals, constrained optima and evidence against daily enumeration."""

import csv
import json
import subprocess
import sys
from datetime import date, timedelta
from itertools import combinations, product
from pathlib import Path

import pytest

from accessrisk import schedule_intake as intake
from accessrisk.schedule_explanation import explain
from research.withdrawal_calendar.fixtures import grant, post
from research.withdrawal_calendar.options.fixtures import examples
from research.withdrawal_calendar.oracle import daily

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts/explain_schedule.py"
SAMPLE = ROOT / "examples/schedule-review/csv"
AS_OF = "2026-12-13"
START = date(2028, 2, 27)


def example(person, source, **flags):
    return explain(SAMPLE, person, source, as_of=AS_OF, **flags)


def write_schedule(folder, row, fixed=()):
    def dates(r):
        return [(START + timedelta(days=r[k])).isoformat() for k in ("start", "end")]

    duties = [["P009", "active", p["duty"], p["region"], *dates(p)] for p in row["posts"]]
    grants = [
        [
            "P009",
            g["source"],
            g["via"],
            g["role"],
            g["scope"],
            *dates(g),
            "fixed" if g["source"] in fixed else "candidate",
        ]
        for g in row["grants"]
    ]
    for table, rows in (("duties", duties), ("grants", grants)):
        with (folder / (table + ".csv")).open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(intake.TABLES[table][0].split())
            writer.writerows(rows)


def test_original_bytes_match_intake_and_either_choice_can_be_reversed():
    report = intake.build_report(SAMPLE, as_of=AS_OF)
    for i in (1, 2):
        result = example("P001", i)
        assert result["input_sha256"] == report["input_sha256"]
        assert result["original"] == report["employees"][0]
        assert result["status"] == result["alternative"]["difference"] == "tie"
        assert result["original"]["optimal_count"] == "2"
        assert result["alternative"]["optimal_count"] == "1"
        assert result["alternative"]["recommended"]["remove"] == [2]
    kept = example("P001", 2)
    assert kept["decision"] == "keep" and kept["opposite"] == "remove"
    assert kept["direct"]["trial"]["lost_item_days"] == 12
    assert [(w["from"], w["until_exclusive"]) for w in kept["direct"]["trial"]["impact"]] == [
        ("2026-12-16", "2026-12-18"),
        ("2026-12-21", "2026-12-23"),
    ]
    removed = example("P001", 1)
    assert removed["direct"]["trial"]["remove"] == []
    assert removed["alternative"]["feasible_count"] == "2"


def test_baseline_gap_singleton_proof_and_contextual_gap_are_distinct():
    result = example("P008", 16)
    assert result["status"] == "infeasible" and result["reason"] == "required"
    assert result["original"]["prior_item_days"] == 4
    assert {a[0] for a in result["original"]["prior"][0]["atoms"]} == {"pay_approve"}
    assert result["alone"]["remove"] == [16] and result["alone"]["lost_item_days"] == 6
    proof = result["alone"]["impact"][0]
    assert (proof["from"], proof["until_exclusive"]) == ("2026-12-26", "2026-12-27")
    assert {(a[0], a[2]) for a in proof["atoms"]} == {("cash_reconcile", "north")}
    north = example("P008", 22)
    assert north["direct"]["reason"] == "required"
    assert north["reason"] == "protected_optional"
    assert north["alone"]["lost_item_days"] == 0
    assert north["alone"]["optional_lost_item_days"] == 3


def test_worse_plan_can_remove_more_sources_and_still_lose_exposure_benefit():
    for i in (17, 31):
        result = example("P008", i)
        assert result["status"] == "worse"
        other = result["alternative"]
        assert other["difference"] == "outside"
        assert other["delta"]["remove_count"] == 1
        assert other["delta"]["outside_removed_item_days"] == -6
        assert other["recommended"]["outside_removed_item_days"] == 54
        assert other["recommended"]["lost_item_days"] == 0
    loose = example("P008", 3, preserve_optional=False, conflicts_first=True)
    assert loose["alternative"]["difference"] == "conflicts"
    assert loose["direct"]["marginal"]["direction"] == "restored"
    assert loose["direct"]["delta"]["optional_lost_item_days"] == -3
    assert loose["direct"]["trial"]["optional_lost_item_days"] == 48


@pytest.mark.parametrize(
    ("employee", "source", "status", "reason"),
    [
        ("P001", 3, "protected", "fixed"),
        ("P003", 2, "protected", "held_for_future"),
        ("P003", 3, "excluded", "outside_horizon"),
        ("P003", 4, "excluded", "outside_horizon"),
    ],
)
def test_protected_or_excluded_never_offer_a_plan(employee, source, status, reason):
    row = example(employee, source)
    assert row["status"] == status and row["reason"] == reason
    assert row["direct"] is row["alternative"] is None


def test_each_search_can_independently_exceed_its_budget(tmp_path):
    first = example("P008", 16, max_states=1)
    assert first["status"] == "limit" and first["stage"] == "original"
    assert first["decision"] is first["direct"] is first["alternative"] is None
    grants = [
        grant(i, role, "east", a, b)
        for i, (role, a, b) in enumerate(
            (("contacts", 1, 4), ("contacts", 0, 3), ("service", 0, 5), ("maker", 2, 5)), 1
        )
    ]
    write_schedule(tmp_path, {"posts": [post("track", "east", 0, 5)], "grants": grants})
    answer = explain(tmp_path, "P009", 2, as_of=START.isoformat(), max_states=1)
    assert answer["original"]["status"] == "exact" and answer["direct"]["feasible"]
    assert answer["status"] == "limit" and answer["stage"] == "alternative"
    assert answer["observed"] == 2 and answer["alternative"] is None
    from accessrisk.schedule_view import render

    assert "反向选择可行。最优替代方案尚未确定" in render(answer, "zh").decode()
    assert b"The opposite choice is feasible" in render(answer, "en")
    exact = explain(tmp_path, "P009", 2, as_of=START.isoformat(), max_states=2)
    assert exact["status"] == "worse"


def test_forcing_last_grant_out_keeps_original_prior_and_full_optional_cost(tmp_path):
    row = {"posts": [post("track", "east", 0, 3)], "grants": [grant(8, "board", "east", 0, 3)]}
    write_schedule(tmp_path, row)
    result = explain(tmp_path, "P009", 8, as_of=START.isoformat(), preserve_optional=False)
    assert result["original"]["prior_item_days"] == 18
    assert result["alternative"]["difference"] == "optional"
    assert result["alternative"]["recommended"]["optional_lost_item_days"] == 9
    assert result["alternative"]["recommended"]["keep"] == []
    assert result["alternative"]["feasible_count"] == result["alternative"]["optimal_count"] == "1"


def test_constrained_ties_still_count_all_distinct_assignments(tmp_path):
    row = {
        "posts": [post("summary", "east", 0, 3)],
        "grants": [grant(i, "board", "east", 0, 3, "group") for i in range(1, 129)],
    }
    write_schedule(tmp_path, row)
    result = explain(tmp_path, "P009", 128, as_of=START.isoformat())
    assert result["status"] == "tie"
    assert result["original"]["optimal_count"] == "128"
    assert result["alternative"]["feasible_count"] == str(2**127 - 1)
    assert result["alternative"]["optimal_count"] == "127"
    assert result["alternative"]["recommended"]["keep"] == [127]


def test_number_of_withdrawals_can_decide_between_two_continuous_covers(tmp_path):
    row = {
        "posts": [post("summary", "east", 0, 4)],
        "grants": [
            grant(1, "board", "east", 0, 4),
            grant(2, "board", "east", 0, 2),
            grant(3, "board", "east", 2, 4),
        ],
    }
    write_schedule(tmp_path, row)
    result = explain(tmp_path, "P009", 1, as_of=START.isoformat())
    assert result["status"] == "worse"
    assert result["original"]["recommended"]["remove"] == [2, 3]
    assert result["alternative"]["recommended"]["remove"] == [1]
    assert result["alternative"]["difference"] == "count"
    assert result["alternative"]["delta"]["remove_count"] == -1


def _schedules():
    for row in examples():
        yield row, set(row["focus"])
    shapes = (((0, 4),), ((1, 4),), ((0, 1), (2, 4)))
    for duty, roles in (
        ("summary", ("board", "board", "board")),
        ("track", ("orders", "order_admin", "board")),
        ("verify", ("checker", "maker", "settle")),
    ):
        for windows in product(shapes, repeat=3):
            yield (
                {
                    "posts": [post(duty, "east", 0, 4)],
                    "grants": [
                        grant(i, role, "east", a, b)
                        for i, (role, periods) in enumerate(zip(roles, windows, strict=True), 1)
                        for a, b in periods
                    ],
                },
                {1, 2, 3},
            )


def _trial(days, remove):
    # Direct daily sets from the flat reference role matrix. No calendar solver
    # or preference helper participates in this reference calculation.
    evidence = {
        name: [] for name in ("impact", "outside_removed", "optional_lost", "remaining_conflicts")
    }
    for need, allowed, live, before in days:
        after = set().union(*(items for i, items in live if i not in remove))
        lost = before - after
        evidence["impact"].append(lost & need)
        evidence["optional_lost"].append(lost & (allowed - need))
        evidence["outside_removed"].append(lost - allowed)
        submit = {area for a, _, area in after if a == "pay_submit"}
        approve = {area for a, _, area in after if a == "pay_approve"}
        evidence["remaining_conflicts"].append(submit & approve)
    return evidence


def _decode(windows, count):
    slots = [set() for _ in range(count)]
    for item in windows:
        a = (date.fromisoformat(item["from"]) - START).days
        b = (date.fromisoformat(item["until_exclusive"]) - START).days
        assert 0 <= a < b <= count
        rights = {tuple(t) for t in item["atoms"]} if "atoms" in item else {item["region"]}
        for i in range(a, b):
            assert slots[i].isdisjoint(rights)
            slots[i].update(rights)
    return slots


def _check_trial(actual, remove, trials):
    assert actual["remove"] == list(remove)
    for key, field in (
        ("impact", "lost_item_days"),
        ("optional_lost", "optional_lost_item_days"),
        ("outside_removed", "outside_removed_item_days"),
        ("remaining_conflicts", "remaining_conflict_region_days"),
    ):
        expected = trials[remove][key]
        assert _decode(actual[key], len(expected)) == expected
        assert actual[field] == sum(map(len, expected))


def _compare_daily(result, days, trials, strict, first):
    scores = {}
    for ids, evidence in trials.items():
        if any(evidence["impact"]) or (strict and any(evidence["optional_lost"])):
            continue
        scores[ids] = (
            sum(map(len, evidence["remaining_conflicts"])) if first else 0,
            -sum(map(len, evidence["outside_removed"])),
            sum(map(len, evidence["optional_lost"])),
            -len(ids),
        )

    def rank(ids):
        return scores[ids], ids

    pick = min(scores, key=rank)
    original = result["original"]
    _check_trial(original["recommended"], pick, trials)
    assert _decode(original["prior"], len(days)) == [need - before for need, _, _, before in days]
    assert int(original["feasible_count"]) == len(scores)
    assert int(original["optimal_count"]) == sum(s == scores[pick] for s in scores.values())
    source = result["source"]
    flip = tuple(sorted(set(pick) ^ {source}))
    direct = result["direct"]
    _check_trial(direct["trial"], flip, trials)
    assert direct["feasible"] == (flip in scores)
    for key in ("impact", "optional_lost", "outside_removed"):
        assert _decode(direct["marginal"][key], len(days)) == [
            a ^ b for a, b in zip(trials[pick][key], trials[flip][key], strict=True)
        ]
    opposite = [ids for ids in scores if (source in ids) != (source in pick)]
    if not opposite:
        assert result["status"] == "infeasible" and result["alternative"] is None
        _check_trial(result["alone"], (source,), trials)
        expected = "required" if any(trials[(source,)]["impact"]) else "protected_optional"
        assert result["reason"] == expected
        return
    best = min(opposite, key=rank)
    alt = result["alternative"]
    _check_trial(alt["recommended"], best, trials)
    assert int(alt["feasible_count"]) == len(opposite)
    assert int(alt["optimal_count"]) == sum(scores[ids] == scores[best] for ids in opposite)
    assert result["status"] == ("tie" if scores[pick] == scores[best] else "worse")
    labels = ("conflicts", "outside", "optional", "count")
    assert alt["difference"] == next(
        (label for i, label in enumerate(labels) if scores[pick][i] != scores[best][i]), "tie"
    )


def test_daily_exhaustion_of_direct_and_constrained_answers(tmp_path):
    checked = 0
    for index, (row, pool) in enumerate(_schedules()):
        days = daily(row)
        write_schedule(tmp_path, row, {g["source"] for g in row["grants"]} - pool)
        trials = {
            ids: _trial(days, ids)
            for n in range(len(pool) + 1)
            for ids in combinations(sorted(pool), n)
        }
        for strict, first, source in product((False, True), (False, True), sorted(pool)):
            result = explain(
                tmp_path,
                "P009",
                source,
                as_of=START.isoformat(),
                order="min_open" if index % 2 else "source",
                preserve_optional=strict,
                conflicts_first=first,
            )
            _compare_daily(result, days, trials, strict, first)
            checked += 1
    assert checked == 1016


def test_unavailable_grants_validation_and_read_once(tmp_path, monkeypatch):
    write_schedule(
        tmp_path,
        {"posts": [post("track", "east", 0, 4)], "grants": [grant(5, "legacy", "east", 0, 4)]},
    )
    tables = intake._tables
    calls = []

    def read(folder):
        calls.append(folder)
        return tables(folder)

    monkeypatch.setattr(intake, "_tables", read)
    result = explain(tmp_path, "P009", 5, as_of=START.isoformat())
    assert calls == [tmp_path] and result["status"] == "unavailable"
    assert result["reason"] == "unknown" and result["direct"] is result["alternative"] is None
    for source in (True, 1.0, "1", 0, 4):
        with pytest.raises(intake.ScheduleError):
            explain(tmp_path, "P009", source, as_of=START.isoformat())
    for options in ({"order": "other"}, {"max_states": True}, {"conflicts_first": 1}):
        with pytest.raises(intake.ScheduleError):
            explain(tmp_path, "P009", 5, as_of=START.isoformat(), **options)


def test_cli_exit_codes_and_no_value_or_path_echo():
    def run(*args):
        return subprocess.run(
            [sys.executable, "-ISB", CLI, *args], capture_output=True, text=True, check=False
        )

    assert run("--check").returncode == 0
    args = [SAMPLE, "--as-of", AS_OF, "--subject", "P008", "--source"]
    trial = run(*args, "16")
    assert trial.returncode == 0 and json.loads(trial.stdout) == example("P008", 16)
    limited = run(*args, "16", "--max-states", "1")
    assert limited.returncode == 3 and json.loads(limited.stdout)["status"] == "limit"
    private = "private@example.invalid"
    for bad in (
        [*args, "016"],
        [*args, "16", "--source", "2"],
        [*args, private],
        [*args, "16", "--order", private],
        [ROOT / private, *args[1:], "16"],
    ):
        result = run(*bad)
        assert result.returncode == 2 and not result.stdout
        assert private not in result.stderr and str(ROOT) not in result.stderr
        assert "Traceback" not in result.stderr
