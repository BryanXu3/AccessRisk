"""Receipt intake, independent judgments and per-checkpoint business consequences."""

from copy import deepcopy

import pytest

from accessrisk.business_panel import (
    compare,
    compare_reviewers,
    read_answers,
    score_path,
    summarize,
)
from accessrisk.receipt_review import receipt_index, review_batch
from accessrisk.term_intake import strict_json
from accessrisk.term_review import RosterError
from research.blind_review.assessment import RAW, RESULT, check_replay, run_data, summary, technical
from research.blind_review.design import BOOK, DAY, MANIFEST, controls, load_design, work_order
from research.blind_review.measure import verify
from research.blind_review.panel import original
from research.term_review.observations import model

BOOK_BY_ID = {row["id"]: row for row in strict_json(BOOK)}
CATALOG = model()


def cases(*ids):
    return [deepcopy(BOOK_BY_ID[uid]) for uid in ids]


def review(rows, inventory=None):
    if inventory is None:
        inventory = receipt_index(rows, DAY)
    return review_batch(rows, inventory, CATALOG, as_of=DAY)


def test_effective_tickets_on_the_day_and_scope_of_business_packet():
    rows = cases("PVF4FV", "T6S9F8", "ZUJ7", "J9KLF", "JA72Y", "CER5KN", "W6ELY")
    before = deepcopy(rows)
    renewed, unsigned, added, future, expired, overlap, finance = review(rows)
    assert rows == before
    # A ticket ending today counts only after its renewal. The former acting duty was cancelled.
    assert renewed["export"]["active"] == ["MRA7G"]
    assert renewed["receipts"]["active"] == ["X5VP"]
    assert renewed["receipts"]["required"] == ["B.self"]
    assert unsigned["export"]["required"] == ["A.view"]
    assert unsigned["receipts"]["required"] == ["A.view", "B.view"]
    assert added["receipts"]["active"] == ["UZ3B"]
    assert added["receipts"]["required"] == ["B.view"]
    assert added["receipts"]["allowed"] == ["B.view", "B.edit"]
    assert future["receipts"]["active"] == ["G7D2"]
    assert not expired["receipts"]["active"]
    assert expired["receipts"]["status"] == finance["receipts"]["status"] == "hold"
    assert overlap["receipts"]["required"] == overlap["receipts"]["allowed"] == ["A.self", "A.pool"]
    for r in rows:
        packet = work_order(r)
        assert set(packet) == {
            "id",
            "department",
            "job",
            "memo",
            "confirmed_on",
            "complete",
            "joint_finance",
            "tickets",
            "receipts",
        }
        assert packet["joint_finance"] is (r["id"] == "W6ELY")


@pytest.mark.parametrize(
    "section,field,value",
    [
        ("row", "as_of", "2027-03-30"),
        ("row", "confirmed_on", "2027-04-01"),
        ("row", "confirmed_on", "2027-02-29"),
        ("row", "complete", 1),
        ("row", "department", "销售运营部"),
        ("row", "grafana", ["south", "south"]),
        ("row", "odoo", ["own", "none", "B"]),
        ("row", "last", {"odoo": False, "grafana": None}),
        ("row", "last", {"odoo": -1, "grafana": None}),
        ("ticket", "task", "inspect"),  # Rejected even though this ticket was declined.
        ("ticket", "start", "20270331"),
        ("ticket", "end", DAY),
        ("ticket", "state", "signed"),
        ("renew", "signed", 1),
        ("renew", "note", "two\nlines"),
        ("renew", "ticket", "CE9AU"),  # Declined.
        ("renew", "ticket", "QBR2BL"),  # Approved for someone else in the same batch.
        ("renew", "ticket", "x5vp"),  # Aliases must match the actual ticket.
        ("renew", "end", DAY),
        ("renew", "kind", "extend"),
        ("renew", "extra", True),
        ("cancel", "ticket", "X5VP"),  # Signed twice.
        ("cancel", "id", "v5sxh8"),
        ("add", "state", "pending"),
        ("add", "task", "inspect"),
        ("add", "id", "qbr2bl"),
    ],
)
def test_malformed_or_mixed_inputs_fail_before_filtering(section, field, value):
    rows = cases("PVF4FV", "XUGD2B", "ZUJ7")
    row = rows[0]
    target = {
        "row": row,
        "ticket": row["tickets"][2],
        "renew": row["receipts"][0],
        "cancel": row["receipts"][1],
        "add": rows[2]["receipts"][1]["entry"],
    }[section]
    target[field] = value
    with pytest.raises(RosterError):
        receipt_index(rows, DAY)


def test_manifest_rejects_wrong_population_and_malformed_controls():
    rows = cases("T6S9F8", "ZUJ7")
    manifest = receipt_index(rows, DAY)
    for key, value in (("schema", "other"), ("as_of", "2027-03-30"), ("subjects", {})):
        with pytest.raises(RosterError):
            review(rows, {**manifest, key: value})
    for key, value in (("count", True), ("count", -1), ("sha256", "F" * 64), ("sha256", "a")):
        bad = deepcopy(manifest)
        bad["subjects"]["ZUJ7"][key] = value
        with pytest.raises(RosterError):
            review(rows, bad)
    rows[1]["id"] = "t6s9f8"
    with pytest.raises(RosterError):
        review(rows, manifest)


@pytest.mark.parametrize("change", ["missing", "reordered", "edited"])
def test_only_discrepant_subject_is_held_and_shared_omission_is_invisible(change):
    rows = cases("T6S9F8", "ZUJ7")
    manifest = receipt_index(rows, DAY)
    intact, other = review(rows, manifest)
    receipts = rows[0]["receipts"]
    if change == "missing":
        receipts.pop(0)
    elif change == "reordered":
        receipts.reverse()
    else:
        receipts[0]["note"] += "修订"
    held, unaffected = review(rows, manifest)
    assert unaffected == other
    assert held["export"] == intact["export"]
    assert held["receipts"]["status"] == "hold" and not held["receipts"]["steps"]
    if change == "missing":
        assert intact["receipts"]["status"] == "plan"
        assert review(rows)[0]["receipts"] == intact["export"]


def test_activity_is_application_specific_inclusive_and_subject_to_roster_gates():
    row = cases("XUGD2B")[0]
    before = {"rights": ["A.self", "B.view"]}
    result = controls(row, before)
    assert result["idle90"]["steps"] == [{"system": "grafana", "rights": ["A.self"]}]
    assert result["idle180"]["status"] == "noop"
    for r in cases("DPS3", "A6YSH", "W6ELY"):
        r["last"] = {"odoo": 180, "grafana": 180}
        assert controls(r, before)["idle30"] == {"status": "hold", "steps": []}


def ballot(uid, must, may=(), verdict="assess"):
    return {
        "id": uid,
        "verdict": verdict,
        "must": list(must),
        "may": list(may),
        "reason": "依据工单",
    }


@pytest.mark.parametrize(
    "change",
    [
        {"id": "P1"},
        {"id": "p2"},
        {"verdict": "accept"},
        {"verdict": "defer"},
        {"must": []},
        {"must": ["B.pool", "B.pool"]},
        {"must": ["B.all"]},
        {"may": ["B.view"]},
        {"reason": " "},
        {"reason": "a\nb"},
        {"extra": "x"},
    ],
)
def test_incomplete_ambiguous_or_malformed_ballots_fail(change):
    one = ballot("P1", ["A.view"])
    two = ballot("P2", ["B.view"])
    with pytest.raises(RosterError):
        read_answers([one, {**two, **change}], ["P1", "P2"])


def test_exact_agreement_ignores_order_and_prose_but_never_settles_disputes():
    rows, cards = load_design()
    a, b = original(rows)
    with pytest.raises(RosterError):
        compare(cards, a, b[:-1])
    modified = deepcopy(b)
    by_id = {r["id"]: r for r in modified}
    by_id["N35RRS"]["must"].reverse()
    by_id["N35RRS"]["reason"] = "不同理由"
    by_id["X3FJA"]["may"].pop()
    by_id["XUGD2B"] = ballot("XUGD2B", [], verdict="defer")
    report = compare(cards, a, list(by_id.values()))
    assert report["agreement"]["matching_dispositions"] == 47
    assert report["agreement"]["exact"] == 46
    assert report["agreement"]["disputed"] == ["X3FJA", "XUGD2B"]
    assert [
        report[k]["policies"]["receipts"]["assessed"] for k in ("common", "first", "second")
    ] == [35, 37, 36]
    assert "不同理由" not in str(report)
    one = read_answers([a[0]], [a[0]["id"]])
    assert compare_reviewers(one, one)[1]["disposition_kappa"] is None


def plan(*steps, status="plan"):
    return {"status": status, "steps": [{"rights": list(s)} for s in steps]}


def test_a_service_gap_is_distinct_from_a_loss_and_optional_release_is_permitted():
    label = ballot("P1", ["A.self", "B.view"], ["A.pool"])
    start = ["A.self", "A.pool", "A.view"]
    held = score_path(start, plan(status="blocked"), label)
    assert held["missing_end"] == held["missing_before"] == ["B.view"]
    assert held["pending_excess"] == ["A.view"]
    assert not held["broken"] and not held["resolved"]
    done = score_path(start, plan(["A.self", "B.view"]), label)
    assert done["restored"] == ["B.view"] and done["released_optional"] == ["A.pool"]
    assert done["repair"] and done["resolved"] and not done["lost"]


def test_recovery_at_the_end_does_not_erase_temporary_interruption_or_new_exposure():
    final = ["A.view", "A.edit"]
    label = ballot("P1", final)
    for hazard in ([], [*final, "B.view"], [*final, "A.peer"]):
        score = score_path(final, plan(hazard, final, hazard, final), label)
        assert score["clean_end"] and not score["resolved"] and score["incorrect_decision"]
        assert not score["missing_end"] and not score["excess_end"]
        assert score["first_loss"] == (None if hazard else 1)
        assert set(score["lost"]) == set(final) - set(hazard)
        assert set(score["new_excess"]) == set(hazard) - set(final)
        assert len(score["new_conflicts"]) == int("A.peer" in hazard)
    # Each right was present at the start or permitted. Only their overlap creates a new risk.
    score = score_path(["A.peer"], plan([*final, "A.peer"], final), label)
    assert score["new_conflicts"] and not score["new_excess"] and not score["resolved"]


def test_unchanged_approval_can_bypass_a_stop_but_doing_nothing_cannot_claim_one():
    for verdict, must in (("defer", []), ("separate", ["A.peer", "A.view", "A.edit"])):
        label = ballot("P1", must, verdict=verdict)
        actions = [plan(status=s) for s in ("match", "hold", "blocked", "noop")]
        actions.append(plan([], status="disable"))
        result = summarize([score_path(["A.view"], action, label) for action in actions])
        assert result["assessed"] == 0 and not any(result["pairs"].values())
        assert result["stops"][verdict] == {"n": 5, "stopped": 2, "proceeded": 2, "changed": 1}


def test_frozen_paths_scored_from_both_native_runs_and_omissions_are_separate_trials():
    rows, cards, captures, checks = run_data()
    assert receipt_index(rows, DAY) == strict_json(MANIFEST)
    assert [(r["accounts_per_system"], r["checkpoints"], r["interventions"]) for r in checks] == [
        (96, 136, 40)
    ] * 2
    report = summary(rows, cards, captures, checks)
    assert report == strict_json(RESULT)
    assert report["agreement"]["exact"] == 48
    result = report["common"]
    assert result == report["first"] == report["second"]
    assert result["change"]["fixed"] == ["LF77", "NMV4W", "SX4QW2", "T6S9F8", "W5WZ7V"]
    assert not result["change"]["regressed"] and len(result["change"]["neither"]) == 12
    for method, expected in (
        ("export", (20, 6, 1, 2, 47, 6, 2)),
        ("receipts", (25, 11, 0, 0, 35, 3, 0)),
    ):
        out = result["policies"][method]
        people, pairs = out["people"], out["pairs"]
        assert (out["assessed"], people["match"], people["adjusted"]) == (37, 10, 4)
        assert (pairs["held_required"], pairs["missing_before"], pairs["excess_before"]) == (
            76,
            8,
            56,
        )
        assert (
            people["resolved"],
            people["repair"],
            people["broken"],
            pairs["lost"],
            pairs["pending_excess"],
            pairs["missing_end"],
            out["stops"]["defer"]["proceeded"],
        ) == expected
    omissions = result["omissions"]
    assert (omissions["subjects"], omissions["trials"], omissions["assessed_trials"]) == (
        19,
        28,
        23,
    )
    assert omissions["missed_stops"] == ["DXC9", "M2JX"]
    outcomes = omissions["outcomes"]
    assert outcomes["guarded"]["outcomes"]["hold"] == 28
    assert [outcomes[k]["people"]["resolved"] for k in ("intact", "silent", "guarded")] == [
        13,
        6,
        0,
    ]
    assert len(omissions["by_removal"]["regressed"]) == 7


@pytest.mark.parametrize(
    "defect",
    [
        "missing",
        "wrong_order",
        "case",
        "erp_alias",
        "board_alias",
        "step",
        "mask",
        "source",
        "list",
        "read",
        "dashboards",
        "denial",
        "probe",
        "calls",
        "timer",
    ],
)
def test_checkpoint_cannot_be_skipped_reassigned_or_replaced_with_inconsistent_data(defect):
    _, cards = load_design()
    capture = strict_json(RAW[0])
    points = capture["observed"]
    first, second = points[:2]
    match defect:
        case "missing":
            points.pop()
        case "wrong_order":
            points[:2] = second, first
        case "case":
            first["case"] = second["case"]
        case "erp_alias" | "board_alias":
            i = int(defect == "board_alias")
            first["accounts"][i] = second["accounts"][i]
        case "step":
            first["step"] = False
        case "mask":
            next(r for r in points if r["state"][-1] == 0)["state"][-1] = False
        case "source":
            first["sources"] = ["south"]
        case "list" | "read" | "dashboards":
            next(r for r in points if r[defect])[defect].pop()
        case "denial":
            first["status"] = "ok"
        case "probe":
            next(r for r in points if r["probe"])["probe"]["samples"] = []
        case "calls":
            capture["timings"]["read"] -= 1
        case "timer":
            first["read_ms"] = float("nan")
    with pytest.raises(ValueError):
        verify(capture, cards)


@pytest.mark.parametrize("run,samples", [(0, 96), (1, 88)])
def test_technical_report_requires_board_reads_write_checks_and_visibility_samples(run, samples):
    _, cards = load_design()
    capture = strict_json(RAW[run])
    traces = verify(capture, cards)
    # Both runs have 136 checkpoints and 146 visible boards. Only the sampling length varies.
    minimum = 7 * 136 + 2 * 146 + 3 * samples
    capture["timings"]["grafana_calls"] = minimum
    assert technical(capture, traces)["get_calls_to_two_boards_at_checkpoints"] == 272
    for undercount in (271, minimum - 1):
        capture["timings"]["grafana_calls"] = undercount
        with pytest.raises((ValueError, RuntimeError)):
            technical(capture, traces)


@pytest.mark.parametrize("defect", ["missing_samples", "unexpected_field"])
def test_replay_rejects_incomplete_or_extended_visibility_observations(defect):
    _, cards = load_design()
    capture = strict_json(RAW[0])
    target = strict_json(RESULT)["measurements"][0]["readback_sha256"]
    assert check_replay(capture, cards, target)["readback_sha256"] == target
    probe = next(r["probe"] for r in capture["observed"] if r["probe"])
    if defect == "missing_samples":
        del probe["samples"]
    else:
        probe["unrecognized"] = True
    with pytest.raises((ValueError, RuntimeError)):
        check_replay(capture, cards, target)
