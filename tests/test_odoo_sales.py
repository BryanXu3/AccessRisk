"""Negative controls for the Odoo reader, offline study and local worksheet."""

import csv
import json
import subprocess
import sys
from itertools import product

import pytest

from accessrisk.odoo_sales import AccessDenied, EvidenceError, Reader, reconcile
from research.odoo_sales import audit, order, sheet


def snapshot():
    return json.loads(audit.EVIDENCE.read_text())


def test_bounded_rpc_and_denied():
    calls = []

    def execute(*args):
        calls.append(args)
        if args[1] == "search":
            return [21]
        if args[2][0] == [21]:
            return [{"id": 21, "state": "draft"}]
        raise AccessDenied

    r = Reader(execute, [11, 12], {"a": 21, "b": 22})
    assert r.search([11]) == (["a"], "ok")
    assert r.read_one("a") and not r.read_one("b")
    assert calls[0] == (
        "sale.order",
        "search",
        [[("id", "in", [21, 22])]],
        {"context": {"allowed_company_ids": [11]}},
    )
    assert calls[1:] == [
        ("sale.order", "read", [[i], ["state"]], {"context": {"allowed_company_ids": [11, 12]}})
        for i in (21, 22)
    ]
    for active in ([], [13], [11, 11], [True], ["11"]):
        with pytest.raises(EvidenceError):
            r.search(active)
    assert len(calls) == 3


@pytest.mark.parametrize("result", [None, True, False, [True], [1, 1], [2], ["1"], {}, [{"id": 1}]])
def test_invalid_listing(result):
    with pytest.raises(EvidenceError):
        Reader(lambda *_: result, [11], {"a": 1}).search([11])


@pytest.mark.parametrize(
    "result",
    [
        [],
        True,
        None,
        [{}],
        [{"id": 1, "state": "sale"}],
        [{"id": 2, "state": "draft"}],
        [{"id": True, "state": "draft"}],
        [{"id": 1, "state": "draft", "name": "x"}],
    ],
)
def test_invalid_read(result):
    with pytest.raises(EvidenceError):
        Reader(lambda *_: result, [11], {"a": 1}).read_one("a")


def test_transport_failure_never_proves_denial():
    def unavailable(*_):
        raise TimeoutError

    def denied(*_):
        raise AccessDenied

    with pytest.raises(TimeoutError):
        Reader(unavailable, [1], {"a": 1}).search([1])
    assert Reader(denied, [1], {"a": 1}).search([1]) == ([], "model_denied")
    with pytest.raises(EvidenceError):
        Reader(denied, [1], {"a": 1, "b": 1}).search([1])


def test_closed_review_only_when_complete():
    for first, second in product((True, False, None), repeat=2):
        seen = {k for k, v in zip("ab", (first, second), strict=True) if v}
        for listing in ([], ["a"], ["b"], ["a", "b"], None):
            v = reconcile(["a"], ["a"], ["a", "b"], listing, {"a": first, "b": second})
            if None in (first, second, listing) or set(listing) != seen:
                assert v["status"] == "review"
            else:
                assert v["status"] == ("match" if seen == {"a"} else "change")
    assert (
        reconcile(["a"], ["a", "b"], ["a", "b"], ["a"], {"a": True, "b": False})["status"]
        == "match"
    )


def test_cost_cases_and_complete_replays():
    data = snapshot()
    report = audit.report(data)
    assert report["sweep"] == {"total": 33, "reduced": 20, "expanded": 4, "unchanged": 9}
    assert report["scores"]["observed"]["cells"] == {"tp": 12, "fn": 0, "fp": 0, "tn": 36}
    assert report["scores"]["primary"]["missed"] == ["C05"]
    assert report["scores"]["primary"]["spurious"] == ["C06"]
    assert report["scores"]["nominal"]["cells"] == {"tp": 10, "fn": 2, "fp": 5, "tn": 31}
    assert report == json.loads(audit.WEB.read_text().split("=", 1)[1].strip(" ;\n"))
    assert (
        len({tuple(e[k]["state"]) for e in data["transitions"] for k in ("before", "after")}) == 18
    )
    assert order.all_exits(data["transitions"]) == {
        "starts": 17,
        "paths": 60,
        "monotone": 42,
        "beyond_start": 8,
    }
    runs = order.paths(data["transitions"])
    assert [(r["counts"], r["monotone"]) for r in runs] == [([2, 3, 0], False), ([2, 2, 0], True)]
    assert not any(
        r["monotone"] for r in order.paths(data["transitions"], target=("none", "invoice", "A"))
    )


def test_all_endpoint_mutations_fail():
    data = snapshot()
    for edge in data["transitions"]:
        for part in ["before", "after"]:
            for column in ["listed", "read"]:
                vals = edge[part][column]
                edge[part][column] = vals[1:] if vals else ["A.self"]
                with pytest.raises(EvidenceError):
                    audit.report(data)
                edge[part][column] = vals
    data["transitions"].pop()
    with pytest.raises(EvidenceError):
        audit.report(data)


def test_worksheet(tmp_path):
    dest = tmp_path / "review.csv"

    def run(*args):
        return subprocess.run(
            [sys.executable, "-ISB", sheet.__file__, *args, dest],
            capture_output=True,
            timeout=10,
            check=False,
        )

    assert run("blank").returncode == 0
    assert run("check").returncode == 3
    assert run("sample").returncode == 2
    dest.unlink()
    assert run("sample").returncode == 0
    result = run("check")
    assert result.returncode == 1
    assert json.loads(result.stdout)["C05"]["extra"] == ["B.pool", "B.self"]
    with dest.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))

    def replace(entries):
        with dest.open("w", newline="") as f:
            csv.writer(f).writerows(entries)

    for i in range(1, len(rows)):
        replace(rows[:i] + rows[i + 1 :])
        with pytest.raises(EvidenceError):
            sheet.check(dest)
    replace(rows + [rows[2]])
    assert run("check").returncode == 2
    for row in rows[1:]:
        row[4:] = ["yes" if row[3] == "required" else "no"] * 2
    replace(rows)
    assert run("check").returncode == 0
    for val in ["no", "unknown", ""]:
        rows[1][5] = val
        replace(rows)
        assert run("check").returncode == 3
    rows[1][3] = "outside"
    replace(rows)
    assert run("check").returncode == 2
