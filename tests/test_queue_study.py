"""Count eligible subsets independently of the queue study's hypergeometric formula."""

import json
import subprocess
import sys
from collections import Counter, defaultdict
from copy import deepcopy
from fractions import Fraction

import pytest

from research.blind_review.signoff import queue_study, run
from research.blind_review.signoff.packets import HOME, checked

WRONG = {"SYR2EU", "T6S9F8", "QQE5T", "HB6XF", "LF77"}


@pytest.fixture(scope="module")
def sealed():
    return run.verified()


def count_subsets(ids, priority):
    """Include or exclude each person. Retain subsets with maximal priority coverage per size."""
    counts = Counter({(0, 0, frozenset()): 1})
    for uid in ids:
        include = Counter()
        for (size, covered, caught), ways in counts.items():
            hits = caught | {uid} if uid in WRONG else caught
            include[size + 1, covered + (uid in priority), hits] += ways
        counts.update(include)

    grouped = defaultdict(lambda: defaultdict(Counter))
    for (size, covered, caught), ways in counts.items():
        grouped[size][covered][caught] += ways
    for size, options in sorted(grouped.items()):
        best = max(options)
        distribution = options[best]
        draws = sum(distribution.values())
        remaining = Counter()
        chosen = Counter()
        for caught, ways in distribution.items():
            remaining[len(WRONG - caught)] += ways
            for uid in caught:
                chosen[uid] += ways
        yield {
            "total": len(ids),
            "slots": size,
            "first": len(priority),
            "first_slots": best,
            "draws": draws,
            "low": min(remaining),
            "mean": str(Fraction(sum(k * v for k, v in remaining.items()), draws)),
            "high": max(remaining),
            "all": str(Fraction(remaining[0], draws)),
            "selected": {uid: str(Fraction(chosen[uid], draws)) for uid in WRONG},
            "pmf": [str(Fraction(remaining[k], draws)) for k in range(6)],
        }


def test_every_budget_notice_and_policy_against_independent_subset_counts(monkeypatch, sealed):
    # Read observable attributes directly from the original packets. Verify the archive once.
    cases, _, _ = checked()
    notices = {uid for uid, (row, _) in cases.items() if row["receipts"]}
    changes = {uid for uid, (_, card) in cases.items() if card["export"]["steps"]}
    monkeypatch.setattr(run, "verified", lambda: sealed)
    count = 0
    for missed in [None, *sorted(notices)]:
        policies = {
            "notice": {uid for uid in notices if uid != missed},
            "change": changes,
            "keep": cases.keys() - changes,
            "random": set(),
        }
        expected = {name: list(count_subsets(cases, group)) for name, group in policies.items()}
        for slots in range(26):
            rows = queue_study.study(slots, missed)
            assert list(rows) == list(policies)
            for name, row in rows.items():
                assert row == expected[name][slots], (slots, missed, name)
                count += 1
    assert count == 1040


def test_a_missing_hint_does_not_delete_the_receipts_or_change_other_policies():
    original = queue_study.study()
    missed = queue_study.study(9, "LF77")
    assert original["notice"]["all"] == "1"
    assert missed["notice"]["selected"]["LF77"] == "1/17"
    assert missed["notice"]["pmf"] == ["1/17", "16/17", "0", "0", "0", "0"]
    assert queue_study.study(9, "ZUJ7")["notice"]["all"] == "1"
    for name in ("change", "keep", "random"):
        assert original[name] == missed[name]


@pytest.mark.parametrize("slots", [-1, 26, 9.0, True, False, "9", None])
def test_reject_noninteger_or_out_of_range_budget(slots, monkeypatch, sealed):
    monkeypatch.setattr(run, "verified", lambda: sealed)
    with pytest.raises(ValueError, match="Slots"):
        queue_study.study(slots)


@pytest.mark.parametrize("missed", ["", "lf77", "XUGD2B", "UNKNOWN", "LF77,QQE5T", ["LF77"], 1])
def test_reject_missing_or_multiple_notice_ids(missed, monkeypatch, sealed):
    monkeypatch.setattr(run, "verified", lambda: sealed)
    with pytest.raises(ValueError, match="missed notice"):
        queue_study.study(9, missed)


@pytest.mark.parametrize(
    ("arm", "field", "value"),
    [
        ("snapshot", "signed_unsafe", ["LF77"] * 5),
        ("snapshot", "signed_unsafe", list(WRONG - {"LF77"}) + ["XUGD2B"]),
        ("supplemented", "signed_unsafe", ["LF77"]),
        ("snapshot", "delayed", ["XUGD2B"]),
        ("supplemented", "delayed", ["XUGD2B"]),
        ("supplemented", "eligible", 19),
        ("snapshot", "unsafe", 6),
        ("snapshot", "total", 24),
    ],
)
def test_fail_closed_on_changed_dual_signature_results(arm, field, value, monkeypatch, sealed):
    data = deepcopy(sealed)
    data["two_required"][arm][field] = value
    monkeypatch.setattr(run, "verified", lambda: data)
    with pytest.raises(ValueError):
        queue_study.study()


@pytest.mark.parametrize(
    ("field", "value"),
    [("changed", False), ("receipts", 0), ("receipts", -1), ("reference", "sign")],
)
def test_fail_closed_on_changed_cohort(field, value, monkeypatch, sealed):
    data = deepcopy(sealed)
    data["cases"]["LF77"][field] = value
    monkeypatch.setattr(run, "verified", lambda: data)
    with pytest.raises(ValueError):
        queue_study.study()


def test_wrong_vote_even_if_summary_unchanged(monkeypatch, sealed):
    data = deepcopy(sealed)
    votes = data["cases"]["LF77"]["votes"]
    for vote in votes.values():
        vote["decision"] = "sign"
    monkeypatch.setattr(run, "verified", lambda: data)
    with pytest.raises(ValueError, match="Unexpected supplemented vote"):
        queue_study.study()


def test_reverify_comparison_before_reporting(monkeypatch):
    queue_study.study()
    monkeypatch.setattr(run, "PUBLISHED", HOME / "ballots.json")
    with pytest.raises(ValueError, match="Comparison has changed"):
        queue_study.study()


def invoke(*args, success=True):
    result = subprocess.run(
        [sys.executable, "-ISB", HOME / "queue_study.py", *args],
        check=False,
        text=True,
        capture_output=True,
        timeout=30,
    )
    assert (result.returncode == 0) == success, result.stderr
    assert "Traceback" not in result.stderr
    if not success:
        assert not result.stdout
    return result.stdout


def test_public_function_imports_without_an_installed_package():
    code = (
        "from research.blind_review.signoff.queue_study import study; "
        "print(study()['random']['all'])"
    )
    result = subprocess.run(
        [sys.executable, "-ESB", "-c", code],
        cwd=HOME.parents[2],
        text=True,
        check=True,
        capture_output=True,
        timeout=30,
    )
    assert result.stdout.strip() == "3/1265"


def test_reproduce_and_check_from_isolated_python():
    assert json.loads(invoke("--slots", "9", "--missed", "LF77")) == queue_study.study(9, "LF77")
    assert "1040" in invoke("--check")
    invoke("--slots", "9.5", success=False)
    invoke("--slots", "26", success=False)
    invoke("--missed", "XUGD2B", success=False)
    invoke("--check", "--slots", "9", success=False)
    invoke("--missed", "LF77", "--missed", "ZUJ7", success=False)
