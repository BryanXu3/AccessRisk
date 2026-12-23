import json
import warnings
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from accessrisk import approval_queue as aq

ROOT = Path(__file__).resolve().parents[1]


def row(resource="1", manager="10", department="5", code="8", title="9"):
    return (resource, manager, "3", "4", department, title, "6", "7", code)


@pytest.fixture
def dense_arff(monkeypatch):
    # Keep the 343 distinct title/code pairs without using the private data file.
    monkeypatch.setattr(aq, "ROWS", 343)
    monkeypatch.setattr(aq, "DENIED", 172)
    records = [(*row("0", "010", code=str(i), title=str(i)), str(i % 2)) for i in range(343)]
    header = ["@relation amazon-employee-access", ""]
    for name, values in zip((*aq.COLUMNS, "target"), zip(*records, strict=True), strict=True):
        header.append(f"@attribute {name} {{{','.join(sorted(set(values)))}}}")
    return ("\n".join([*header, "", "@data", *map(",".join, records), ""])).encode("ascii")


def test_schema_and_label_direction(dense_arff):
    rows, denied = aq._parse_arff(dense_arff)
    assert rows[0] == row("0", "010", code="0", title="0")
    assert denied[:3].tolist() == [1, 0, 1]
    assert len(rows) == 343 and sum(map(int, denied)) == 172


@pytest.mark.parametrize(
    ("original", "replacement"),
    [
        (b"@relation", b"@RELATION"),
        (b"@attribute RESOURCE", b"@attribute ROLE_CODE"),
        (b"{010}", b"{010,010}"),
        (b"{0,1}", b"{0,2}"),
        (b"@data\n", b"@data\n\n"),
        (b"@data\n0,", b"@data\n"),
        (b"@data\n0,", b"@data\n?,"),
        (b",0,0\n", b",0,1\n"),
        (b",0,0\n", b",0,2\n"),
        (b"@data", b"\xff"),
    ],
)
def test_rejects_malformed_inputs(dense_arff, original, replacement):
    assert original in dense_arff
    with pytest.raises(ValueError):
        aq._parse_arff(dense_arff.replace(original, replacement, 1))


def test_frozen_protocol_and_data_hashes(monkeypatch):
    actual = Path.read_bytes
    for name, reason in (
        ("APPROVAL_PROTOCOL.md", "Protocol SHA-256"),
        ("Amazon_employee_access.arff", "ARFF SHA-256"),
    ):
        monkeypatch.setattr(
            Path,
            "read_bytes",
            lambda path, name=name: b"changed" if path.name == name else actual(path),
        )
        with pytest.raises(ValueError, match=reason):
            aq.load_inputs(ROOT)


def test_hash_uses_original_strings_and_ordinal_rows():
    rows = [row(manager="00010"), row(), row(), row(), row()]
    assert aq.assign_folds(rows, "row", 1213).tolist() == [4, 3, 3, 3, 3]
    assert aq.assign_folds(rows, "manager", 1213).tolist() == [4, 3, 3, 3, 3]
    with pytest.raises(ValueError):
        aq.assign_folds(rows, "peer", 1213)


@pytest.mark.parametrize(("scheme", "column"), [("manager", 1), ("resource", 0)])
def test_group_isolation_and_overlap_guard(scheme, column, monkeypatch):
    rows = [row(str(i % 19), str(i % 23)) for i in range(100)]
    folds = aq.assign_folds(rows, scheme, 1214)
    for fold in range(5):
        train = {r[column] for i, r in enumerate(rows) if folds[i] != fold}
        test = {r[column] for i, r in enumerate(rows) if folds[i] == fold}
        assert test and train.isdisjoint(test)
    monkeypatch.setattr(aq, "assign_folds", lambda *_: np.arange(100) % 5)
    with pytest.raises(RuntimeError, match="overlap"):
        aq._run_round(rows, np.arange(100) % 2, scheme, 1214)


def test_held_out_labels_change_evaluation_only_for_that_fold(monkeypatch):
    rows = [row(str(i % 7), str(i % 11), str(i % 5), str(i % 3)) for i in range(100)]
    y = np.arange(len(rows)) % 2
    fold_zero = aq.assign_folds(rows, "row", 1213) == 0
    score = aq.score_fold
    results = []

    def capture(train, y_train, test):
        scores, seen = score(train, y_train, test)
        if len(results) % 5 == 0:
            np.testing.assert_array_equal(y_train, y[~fold_zero])
            assert test == [r for i, r in enumerate(rows) if fold_zero[i]]
        results.append(scores)
        return scores, seen

    monkeypatch.setattr(aq, "score_fold", capture)
    for label in (0, 1):
        y[fold_zero] = label
        aq._run_round(rows, y, "row", 1213)
    assert len(results) == 10
    for method in aq.METHODS:
        np.testing.assert_array_equal(results[0][method], results[5][method])
    assert any(not np.array_equal(results[1][m], results[6][m]) for m in aq.KEYS)


def test_training_counts_unseen_keys_and_encoder(monkeypatch):
    train = [row(), row("2"), row("2", "11", code="12"), row("3", "12", code="12")]
    test = [row(), row(title="111"), row("55", "66", "77", "88", "99")]
    original = aq.LogisticRegression.predict_proba

    def inspect(model, features):
        assert model.solver == "liblinear" and model.fit_intercept and model.C == 1.0
        assert model.tol == 1e-8 and model.max_iter == 1000 and model.random_state == 1213
        assert model.class_weight is None and model.classes_.tolist() == [0, 1]
        assert features.shape[1] == sum(len(set(c)) for c in zip(*map(aq.JOINT, train)))
        assert features.getnnz(axis=1).tolist() == [8, 8, 4]
        return original(model, features)

    monkeypatch.setattr(aq.LogisticRegression, "predict_proba", inspect)
    scores, seen = aq.score_fold(train, np.array([1, 0, 0, 0]), test)
    assert aq.JOINT(row()) == ("10", "1", "3", "4", "5", "6", "7", "8")
    assert seen == dict.fromkeys(aq.KEYS, 2)
    assert scores["joint"][0] == scores["joint"][1]
    for method in aq.KEYS:
        n = 2 if method in ("peer", "manager") else 1
        expected = round((1 + 20 * 0.25) / (n + 20), 6)
        assert scores[method].tolist() == [expected, expected, 0.25]


def test_rounds_before_ranking_and_rejects_invalid_scores(monkeypatch):
    rows = [row(), row("2"), row("3")]
    y = np.array([1, 0, 1])
    monkeypatch.setattr(aq, "_joint", lambda *_: np.array([0.1234565, 0.1234564, 0.1234575]))
    scores, _ = aq.score_fold(rows, y, rows)
    assert scores["joint"].tolist() == [0.123456, 0.123456, 0.123458]
    assert aq.count_hits(scores["joint"], y, 2) == aq.Hits(Fraction(3, 2), 1, 2)
    monkeypatch.setattr(aq, "_joint", lambda *_: np.array([0.1, np.nan, 0.2]))
    with pytest.raises(ValueError, match="denial scores"):
        aq.score_fold(rows, y, rows)
    with pytest.raises(ValueError, match="training classes"):
        aq.score_fold(rows, np.zeros(3), rows)


@pytest.mark.parametrize("warning", [False, True])
def test_failed_convergence_stops_study(monkeypatch, warning):
    def failed_fit(model, *_):
        if warning:
            warnings.warn("failed", aq.ConvergenceWarning, stacklevel=2)
        model.n_iter_ = np.array([model.max_iter])

    monkeypatch.setattr(aq.LogisticRegression, "fit", failed_fit)
    with pytest.raises(RuntimeError, match="converge|iteration limit"):
        aq.score_fold([row(), row("2")], np.array([1, 0]), [row("3")])


def test_fold_remainders_use_ordinal_tie_breaking():
    assert aq.allocate([19, 19, 10, 10, 10], 10) == [2, 1, 1, 1, 1]
    assert aq.allocate([11, 19, 19, 18, 13], 10) == [1, 2, 2, 2, 1]
    for p, expected in ((5, 1638), (10, 3276), (20, 6553)):
        assert sum(aq.allocate([6553] + [6554] * 4, p)) == expected


def test_tied_cutoffs_are_exact_and_order_independent():
    scores = np.array([0.8, 0.7, 0.7, 0.7, 0.1])
    y = np.array([1, 1, 1, 0, 0])
    assert aq.count_hits(scores, y, 3) == aq.Hits(Fraction(7, 3), 2, 3)
    assert aq.count_hits(scores[::-1], y[::-1], 3) == aq.Hits(Fraction(7, 3), 2, 3)
    assert aq.count_hits(np.ones(5), y, 2) == aq.Hits(Fraction(6, 5), 0, 2)
    assert aq.count_hits(scores, y, 0) == aq.Hits()
    assert aq.count_hits(scores, y, 5) == aq.Hits(Fraction(3), 3, 3)
    with pytest.raises(ValueError):
        aq.count_hits(scores, y, 6)


def test_only_aggregate_fields_and_cold_start_invariants():
    source = (ROOT / "web/approval-queue-data.js").read_text(encoding="ascii")
    report = json.loads(source.removeprefix("window.APPROVAL_QUEUE = ").removesuffix(";\n"))
    assert set(report) == {"schema", "rows", "denied", "approved", "seeds", "folds", "splits"}
    assert report["schema"] == "approval-queue/v1"
    assert (report["rows"], report["denied"], report["approved"]) == (32769, 1897, 30872)
    assert report["seeds"] == list(range(1213, 1218)) and report["folds"] == 5
    assert set(report["splits"]) == {"row", "manager", "resource"}
    for scheme, split in report["splits"].items():
        assert set(split) == {"seen", "budgets"}
        assert set(split["seen"]) == {"peer", "manager", "resource", "peer_resource"}
        assert set(split["budgets"]) == {"5", "10", "20"}
        for p, budget in split["budgets"].items():
            assert set(budget) == {"slots", "methods"}
            assert budget["slots"] == 32769 * int(p) // 100
            methods = budget["methods"]
            assert set(methods) == {"random", "joint", *split["seen"]}
            for result in methods.values():
                assert set(result) == {"low", "high", "hits", "series"}
                assert (
                    0
                    <= result["low"]
                    <= result["hits"]
                    <= result["high"]
                    <= min(budget["slots"], 1897)
                )
                assert len(result["series"]) == 5 and result["hits"] == result["series"][0]
            if scheme != "row":
                assert split["seen"][scheme] == 0 and methods[scheme] == methods["random"]
            if scheme == "resource":
                assert split["seen"]["peer_resource"] == 0
                assert methods["peer_resource"] == methods["random"]
