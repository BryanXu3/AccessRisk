"""Exercise the purpose oracle against policy identities, input drift and rehashed snapshots."""

import json
import subprocess
import sys
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import combinations

import pytest

from scripts import verify_purpose_oracle as oracle


@pytest.fixture(scope="module")
def study():
    return oracle.compute()


def test_snapshot_and_single_task_optima(study):
    oracle.verify(study, oracle.REPORT.read_bytes())
    assert len(study["states"]) == 4096
    for mode, ship in (("current", None), ("split", 65)):
        groups = study["modes"][mode]["groups"]
        assert len(groups) == 41
        assert set(groups) == {str(row[0]) for row in study["states"].values()}
        for i, expected in enumerate([0, 1, 1, 4, 2, 8, 16, ship]):
            group = groups[str(1 << i)]
            assert group["safe"] == group["least"] == expected
            assert group["kind"] == ("redesign" if expected is None else "ready")
        assert groups["0"]["kind"] == "conflict"
        assert groups["0"]["least"] is groups["0"]["safe"] is None
        assert groups["6"]["least"] == 1
        assert groups["12"] == {
            "lower": 3,
            "upper": 3,
            "blocked": 0,
            "safe": 4,
            "least": None,
            "kind": "ask",
        }
        for mask, group in groups.items():
            assert group["blocked"] == (int(mask) & 128 if mode == "current" else 0)


def test_absent_evidence_does_not_remove_tasks(study):
    states = study["states"]
    assert states["------"] == [255, 3, 0, 4]
    assert states["--u---"] == [255, 4, 0, 4]
    assert states["1----1"] == [12, 1, 1, 1]
    assert states["1u---1"] == [12, None, None, None]
    assert states["10---1"] == [4, 0, None, 0]
    assert states["11---1"] == [8, 0, None, 0]
    assert states["1---1-"] == [128, 0, None, 0]
    assert states["10000-"] == [6, 0, None, 0]
    assert states["000000"] == [1, 0, None, 0]
    assert states["111111"] == [0, None, None, None]
    assert Counter(
        "conflict" if not m else "unknown" if d is None else "finite"
        for m, d, _, _ in states.values()
    ) == {
        "conflict": 1516,
        "unknown": 728,
        "finite": 1852,
    }


def test_every_adaptive_choice_partitions_and_minimizes_worst_case(study):
    states = study["states"]
    groups = study["modes"]["current"]["groups"]
    for code, (mask, depth, question, fixed) in states.items():
        assert states[code.replace("u", "-")][0] == mask
        candidates = []
        for q, mark in enumerate(code):
            if mark != "-":
                continue
            no, yes, missing = (states[code[:q] + v + code[q + 1 :]] for v in "01u")
            assert (no[0] | yes[0]) == missing[0] == mask
            assert not no[0] & yes[0]
            if missing[1] is not None:
                assert depth <= missing[1] <= missing[3]
                assert fixed <= missing[3]
            if no[0] and yes[0] and no[1] is not None and yes[1] is not None:
                candidates.append((1 + max(no[1], yes[1]), q))
        kind = groups[str(mask)]["kind"]
        if kind in {"ready", "redesign"}:
            assert (depth, question, fixed) == (0, None, 0)
        elif candidates:
            assert kind == "ask"
            assert (depth, question) == min(candidates)
            assert depth <= fixed <= code.count("-")
        else:
            assert depth is question is fixed is None


def test_fixed_costs_by_partitioning_all_remaining_answer_patterns(study):
    groups = study["modes"]["split"]["groups"]
    signs = [t["signs"] for t in study["tasks"]]

    def solves(mask, questions):
        buckets = defaultdict(int)
        for i, row in enumerate(signs):
            if mask & (1 << i):
                buckets[tuple(row[q] for q in questions)] |= 1 << i
        return all(groups[str(m)]["kind"] == "ready" for m in buckets.values())

    for code, (mask, _, _, fixed) in study["states"].items():
        available = [q for q, v in enumerate(code) if v == "-"]
        passing = (
            n
            for n in range(len(available) + 1)
            for s in combinations(available, n)
            if mask and solves(mask, s)
        )
        assert fixed == next(passing, None)
    assert [s for s in combinations(range(6), 4) if solves(255, s)] == [
        (0, 1, 2, 3),
        (0, 1, 2, 4),
        (0, 1, 3, 4),
    ]


def test_preexisting_duty_is_not_evidence_of_the_new_task(study, monkeypatch):
    monkeypatch.setitem(oracle.source.PEOPLE["E101"], "duty", "unrelated")
    monkeypatch.setattr(oracle.source, "DUTIES", {})
    assert oracle.compute() == study


@pytest.mark.parametrize(
    ("target", "key", "new"),
    [
        ("person", "uses", (("order_summary", 1, "denied"),)),
        ("person", "region", "south"),
        ("grant", "end", 0),
        ("grant", "scope", "all"),
        ("grant", "path", "直接授权"),
        ("role", "includes", ["orders", "board"]),
        ("fields", "phone_plain", "customer:customer_id email"),
    ],
)
def test_raw_grants_role_inheritance_and_same_width_field_changes(target, key, new, monkeypatch):
    person = oracle.source.PEOPLE["E101"]
    records = {
        "person": person,
        "grant": person["grants"][0],
        "role": oracle.source.ROLES["service"],
        "fields": oracle.source.PERMITTED_FIELDS,
    }
    monkeypatch.setitem(records[target], key, new)
    with pytest.raises(ValueError):
        oracle.compute()


@pytest.fixture(scope="module")
def revision():
    return oracle.digest(oracle.company_snapshot())


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("synthetic",), 1),
        (("person",), "E102"),
        (("kept",), 0),
        (("actions", 4, "w"), 4.0),
        (("tasks", 2, "signs"), "110001"),
        (("tasks", 2, "required"), 3),
        (("questions", 1, "source"), "任务单"),
        (("roles", 5, "rights"), 9),
        (("states", "------", 2), 1),
        (("states", "------", 3), 3),
        (("states", "1u---1"), [4, 0, None, 0]),
        (("states", "--u--u", 1), 3),
        (("states", "111111", 1), 0),
        (("modes", "current", "groups", "0", "safe"), 0),
        (("modes", "split", "groups", "1", "least"), False),
        (("modes", "current", "groups", "8", "least"), 3),
        (("modes", "current", "groups", "12", "least"), 4),
        (("modes", "split", "groups", "12", "kind"), "ready"),
        (("modes", "current", "groups", "128", "blocked"), 0),
        (("modes", "split", "groups", "128", "least"), None),
        (("modes", "split", "groups", "128", "safe"), 32),
    ],
)
def test_rejects_tampering_even_after_recomputing_fingerprint(study, revision, path, value):
    altered = deepcopy(study)
    target = altered
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    del altered["fingerprint"]
    altered["fingerprint"] = oracle.digest({"company": revision, "study": altered})
    assert altered["fingerprint"] != study["fingerprint"]
    body = json.dumps(altered, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    with pytest.raises(ValueError, match="differs"):
        oracle.verify(study, f"window.PURPOSE_REVIEW={body};\n".encode())


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (b'"synthetic":true', b'"synthetic":false,"synthetic":true'),
        (b'"000000":[1,0,null,0],', b""),
        (b"window.PURPOSE_REVIEW=", b"window.OTHER="),
        (b";\n", b";\nwindow.OTHER=true;\n"),
        (b";\n", b"\xff"),
    ],
)
def test_wire_rejects_missing_duplicate_or_executable_content(study, old, new):
    wire = oracle.REPORT.read_bytes()
    assert old in wire
    with pytest.raises(ValueError, match="differs"):
        oracle.verify(study, wire.replace(old, new, 1))


def test_optimized_process_rejects_stale_fingerprint_without_the_solver(study):
    raw = oracle.REPORT.read_bytes().replace(study["fingerprint"].encode(), b"0" * 64)
    result = subprocess.run(
        [
            sys.executable,
            "-BO",
            "-c",
            (
                "import sys\nsys.modules['accessrisk.purpose_review'] = None\n"
                "from scripts import verify_purpose_oracle as v\n"
                "v.verify(v.compute(), sys.stdin.buffer.read())"
            ),
        ],
        cwd=oracle.ROOT,
        input=raw,
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert b"Purpose snapshot differs" in result.stderr
