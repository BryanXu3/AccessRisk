"""Regression checks for the dated, single-template role lab and its offline evidence."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest

from accessrisk.governance import dataset
from accessrisk.shared_review import StaleReview, build_study, check_plan, digest
from scripts import study_shared_review as cli

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def company():
    return dataset()[1]


@pytest.fixture(scope="module")
def study(company):
    return build_study(company)


@pytest.mark.parametrize(
    "index,cheap,least,reuse,local",
    [
        (0, (3, 4, 540), (1, 5, 0), (0, None), 14),
        (1, (7, 15, 90), (5, 16, 0), (120, 1), None),
        (2, (3, 5, 630), (1, 6, 0), (120, 1), 17),
        (3, (7, 15, 90), (5, 16, 0), (108, 4), None),
    ],
)
def test_objectives_and_unavailable_actions(index, cheap, least, reuse, local, study):
    plans = study["cases"][index]["plans"]
    for plan, target in ((plans["cheap"], cheap), (plans["least"], least)):
        assert not (plan["outside"] or plan["missing"])
        assert tuple(plan[k] for k in ("mask", "edits", "optional")) == target
    assert (plans["reused"]["missing"], plans["reused"]["first"]) == reuse
    assert (plans["local"] and plans["local"]["edits"]) == local
    assert all(row["end"] == 0 for row in plans["off"]["rows"])
    assert sum(row["outside"] for row in plans["original"]["rows"]) == (2040 if index else 1980)


def test_split_preserves_members_and_selects_narrow_role(study):
    base, duty, split, expiry = study["cases"]
    for case in (base, split):
        rows = case["plans"]["least"]["rows"]
        assert [r["id"] for r in rows if not r["keep"]] == ["E108", "E109"]
    assert [(r["id"], r["add"]) for r in rows if r["add"]] == [("E901", 4)]
    for case in (duty, expiry):
        rows = case["plans"]["least"]["rows"]
        assert [r["id"] for r in rows if r["keep"]] == ["E901"]
        assert sum(r["add"] == 1 for r in rows) == 6
        assert rows[-1]["start"] == rows[-1]["end"] == 5
    assert expiry["plans"]["reused"]["rows"][-1] == {
        "id": "E901",
        "keep": True,
        "add": 0,
        "start": 5,
        "end": 1,
        "outside": 0,
        "optional": 0,
        "missing": 108,
        "first": 4,
    }


def test_published_experiment_and_database_report_match(study):
    body = json.dumps(study, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    assert cli.OUTPUT.read_bytes() == f"window.SHARED_REVIEW={body};\n".encode()
    data = (ROOT / "results/shared-review-v1/postgresql.json").read_bytes()
    assert hashlib.sha256(data).hexdigest() == (
        "796cb285d07369da8e951d3f9e88d047b0e3f8e228c6c4403eb46240bbe2a143"
    )
    report = json.loads(data)
    assert report["study_sha256"] == digest(study)
    assert report["postgres"] == "17.12" and report["days"] == [1, 3, 4, 30]
    assert report["totals"]["person_days"] == 768
    assert report["totals"]["cells"] == 768 * 21 + 44 * 21
    for c, observed in zip(study["cases"], report["cases"], strict=True):
        assert c["fingerprint"] == observed["fingerprint"]
        assert c["plans"].keys() == observed["plans"].keys()
        for name, plan in c["plans"].items():
            item = observed["plans"][name]
            if not plan:
                assert item is None
                continue
            assert item["projected"] == {
                k: plan[k] for k in ("outside", "missing", "optional", "first")
            }
            for point, day in zip(item["days"], report["days"], strict=True):
                column = "start" if day < 4 else "end"
                masks = {row["id"]: row[column] for row in plan["rows"]}
                assert point["day"] == day and point["south_visible"] == 6
                if "E901" in masks:
                    assert point["dispatcher_export"] == (4 if masks["E901"] & 4 else 0)
                assert point["east_visible"] == sum(
                    size
                    for mask in masks.values()
                    for bit, size in ((1, 6), (2, 3), (4, 4), (8, 2))
                    if mask & bit
                )


@pytest.mark.parametrize(
    "break_input",
    [
        lambda c: c["people"].pop("E103"),
        lambda c: c["people"]["E105"]["grants"].clear(),
        lambda c: c["people"]["E105"]["effective"][0]["sources"].clear(),
        lambda c: c["people"]["E108"]["grants"].pop(),
        lambda c: c["people"]["E108"]["grants"][1].update(areas=["east"]),
        lambda c: c["people"]["E106"].update(status="left"),
        lambda c: c["people"]["E110"].update(duty="close"),
        lambda c: c["people"]["E111"]["grants"][0].update(end=29, until="2027-01-11"),
        lambda c: c["people"]["E109"]["grants"][1].update(active=False),
        lambda c: c["roles"]["order_admin"]["actions"].remove("order_export"),
        lambda c: c["roles"]["board"]["includes"].append("order_admin"),
        lambda c: c["actions"]["order_lookup"]["fields"].__setitem__(1, "customer.phone"),
        lambda c: c["actions"]["order_summary"].update(complete=False),
        lambda c: c["protection"]["order_export"].append("changed"),
        lambda c: c["duties"]["track"].update(optional=[]),
        lambda c: c["people"].update(E901=c["people"]["E103"] | {"id": "E901"}),
    ],
)
def test_do_not_recommend_when_the_experiment_cannot_represent_input(company, break_input):
    changed = deepcopy(company)
    break_input(changed)
    with pytest.raises((RuntimeError, ValueError)):
        build_study(changed)


def test_revision_bound_to_whole_input_and_case(company, study):
    before = deepcopy(company)
    fp = [c["fingerprint"] for c in study["cases"]]
    assert len(set(fp)) == 4
    with pytest.raises(StaleReview):
        check_plan(company, case="split", selection="least", fingerprint=fp[1])
    updated = deepcopy(company)
    updated["policy_revision"] += "-new"
    with pytest.raises(StaleReview):
        check_plan(updated, case="expiry", selection="least", fingerprint=fp[3])
    assert before == company


def test_cli_write_requires_explicit_build_and_check_never_repairs(tmp_path, monkeypatch):
    target = tmp_path / "demo.js"
    monkeypatch.setattr(cli, "OUTPUT", target)
    assert cli.main([]) == 0
    assert cli.main(["--check"]) == 1 and not target.exists()
    assert cli.main(["--build"]) == 0 and cli.main(["--check"]) == 0
    changed = target.read_bytes().replace(b'"missing":108', b'"missing":107', 1)
    target.write_bytes(changed)
    assert cli.main(["--check"]) == 1 and target.read_bytes() == changed
    monkeypatch.setattr(cli, "build_study", lambda: build_study({}))
    assert cli.main(["--build"]) == 1 and target.read_bytes() == changed
