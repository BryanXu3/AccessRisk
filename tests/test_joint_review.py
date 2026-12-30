"""Independent ballot fixtures, paired bounds and private file handling for the joint review."""

import json
import stat
import subprocess
import sys
from itertools import product
from pathlib import Path

import pytest

from accessrisk.term_review import RosterError
from research.blind_review.design import HERE, PANELS, digest, export_json, packet, strict_json
from research.blind_review.panel import FORM, ordered_ids
from research.blind_review.signoff import joint
from research.blind_review.signoff.packets import ARMS, HOME, SEATS

PRIVATE = "PRIVATE_BALLOT_TEXT"


@pytest.fixture(scope="module")
def design():
    return joint.design_inputs()


def requirement(uid, seat):
    """Deliberately disagree at each level, including on a person without a proposal."""
    must, may = [], []
    if uid == "XUGD2B" and seat == "A":
        must = ["B.view"]
    if uid == "N35RRS":
        must = ["B.view"] if seat == "A" else ["A.self", "A.pool", "A.peer"]
    if uid in {"SYR2EU", "PVF4FV"} and seat == "A":
        must = ["B.view"]
    if uid == "T6S9F8":
        must = ["A.view"]
        if seat == "B":
            may = ["B.view"]
    if uid == "LF77" and seat == "A":
        must = ["A.self", "A.pool", "A.view"]
    if uid == "Z98L8":
        must = ["A.self", "B.self", "A.pool", "B.pool"]
        if seat == "B":
            must.reverse()
    return {
        "id": uid,
        "verdict": "assess" if must else "defer",
        "must": must,
        "may": may,
        "reason": PRIVATE + seat,
    }


@pytest.fixture
def files(tmp_path, design):
    rows, _, seats = design
    # One withheld signature suffices. Use both replications, including a veto on the export.
    vetoes = {
        "XUGD2B": ("KL", "supplemented"),
        "N35RRS": ("MN", "supplemented"),
        "SYR2EU": ("MN", "supplemented"),
        "T6S9F8": ("KL", "snapshot"),
    }
    result = []
    for seat in (*PANELS, *SEATS):
        if seat in PANELS:
            data = {
                "schema": FORM,
                "seat": seat,
                "packet_sha256": digest(packet(rows, seat)),
                "answers": [requirement(uid, seat) for uid in ordered_ids(rows, seat)],
            }
        else:
            data = []
            for item in seats[seat]:
                pair, arm = vetoes.get(item["id"], ("", None))
                veto = seat in pair and arm == item["arm"]
                choice = ("hold" if seat in "KL" else "return") if veto else "sign"
                data.append({"ref": item["ref"], "decision": choice, "reason": PRIVATE + seat})
        path = tmp_path / f"{PRIVATE}-{seat}.json"
        path.write_bytes(export_json(data))
        result.append(path)
    return result


def invoke(*args, success=True):
    p = subprocess.run(
        [sys.executable, "-ISB", HOME / "joint.py", *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert (p.returncode == 0) == success, (p.stdout, p.stderr)
    for token in ("Traceback", PRIVATE, str(HOME), *(str(p) for p in args if isinstance(p, Path))):
        assert token not in p.stdout + p.stderr
    return p.stdout


def test_local_review_preserves_all_disagreements_and_pairs_both_arms(files, tmp_path, design):
    out = tmp_path / "new.json"
    invoke("--compare", *files, "--out", out)
    data = strict_json(out)
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert all(t not in out.read_text() for t in (PRIVATE, "reason", str(tmp_path)))
    assert data["source"] == "local" and data["schema"] == "accessrisk.joint-review.v1"
    assert (data["subjects"], data["proposals"]) == (48, 25)
    assert data["cases"].keys() == design[1].keys()
    assert set(data["excluded"]) == {r["id"] for r in design[0]} - design[1].keys()
    assert data["disagreements"] == {
        "all_scope": ["LF77", "N35RRS", "PVF4FV", "SYR2EU", "T6S9F8", "XUGD2B"],
        "proposal_scope": ["LF77", "N35RRS", "SYR2EU", "T6S9F8", "XUGD2B"],
        "target": ["LF77", "N35RRS", "SYR2EU", "XUGD2B"],
        "boundary": ["LF77", "N35RRS", "XUGD2B"],
    }
    cases = data["cases"]
    assert cases["SYR2EU"]["targets"] == {"A": "return", "B": "hold"}
    assert cases["LF77"]["targets"] == {"A": "sign", "B": "hold"}
    assert cases["LF77"]["changed"] and all(cases["LF77"]["approved"].values())
    assert not cases["T6S9F8"]["changed"]
    assert cases["T6S9F8"]["approved"] == {"snapshot": False, "supplemented": True}
    assert all(
        set(vote) == {"arm", "decision"}
        for case in cases.values()
        for vote in case["votes"].values()
    )
    for seat, count, delayed in (("A", 4, "XUGD2B"), ("B", 3, "N35RRS")):
        r = data["reviewers"][seat]
        before, after = (r[arm] for arm in ARMS)
        assert before["acceptable"] == after["acceptable"] == count
        assert before["unsafe"] == after["unsafe"] == 25 - count
        assert len(before["unsafe_approved"]) == 25 - count
        assert len(after["unsafe_approved"]) == 23 - count
        assert before["acceptable_blocked"] == ["T6S9F8"]
        assert after["acceptable_blocked"] == [delayed]
        assert (before["correct"], after["correct"]) == (count - 1, count + 1)
        assert r["gain"] == 2 and r["worst_gain"] == [2, 0, -2] + [-4] * 23
    # Neither whole reviewer attains either endpoint.
    assert data["gain_bounds"] == {"min": 0, "max": 4}


def test_local_command_never_opens_historical_judgments(files, tmp_path, monkeypatch):
    forbidden = {
        HERE / "results.json",
        HERE / "post_panel.json",
        HOME / "comparison.json",
        HOME / "ballots.json",
    }
    original = Path.open

    def guard(path, *args, **kwargs):
        assert path not in forbidden
        assert not path.is_relative_to(HERE / "panel")
        assert not path.is_relative_to(HOME / "submissions")
        return original(path, *args, **kwargs)

    out = tmp_path / "report.json"
    monkeypatch.setattr(Path, "open", guard)
    monkeypatch.setattr(sys, "argv", ["joint.py", "--compare", *map(str, files), "--out", str(out)])
    joint.main()
    assert strict_json(out)["reviewers"]["B"]["gain"] == 2


def test_archived_example_is_a_distinct_demonstration():
    data = joint.simulation()
    assert data["source"] == "simulation" and not any(data["disagreements"].values())
    assert data["gain_bounds"] == {"min": 5, "max": 5}
    for r in data["reviewers"].values():
        assert r["snapshot"]["unsafe_approved"] == ["HB6XF", "LF77", "QQE5T", "SYR2EU", "T6S9F8"]
        assert r["supplemented"]["unsafe_approved"] == []
        for arm in ARMS:
            assert (r[arm]["unsafe"], r[arm]["acceptable"]) == (5, 20)
            assert not r[arm]["acceptable_blocked"]
        assert r["worst_gain"] == [5, 3, 1, -1, -3] + [-5] * 21
    assert "+5  +3  +1  -1" in invoke("--check")


def test_paired_bounds_and_flip_budgets_match_exhaustive_relabeling():
    choices = [
        ("sign", "hold", True, False),
        ("return", "sign", True, False),
        ("hold", "hold", True, False),
        ("sign", "return", True, True),
        ("hold", "return", False, False),
        ("sign", "sign", False, True),
        ("hold", "hold", False, True),
    ]
    cases = {
        i: {"targets": {"A": a, "B": b}, "approved": {"snapshot": x, "supplemented": y}}
        for i, (a, b, x, y) in enumerate(choices)
    }
    reviewers, bounds = joint.sensitivity(cases)

    def difference(labels):
        scores = [sum(r[arm] == labels[i] for i, r in enumerate(choices)) for arm in (2, 3)]
        return scores[1] - scores[0]

    mixtures = [
        difference([r[j] == "sign" for r, j in zip(choices, pick, strict=True)])
        for pick in product((0, 1), repeat=len(choices))
    ]
    assert bounds == {"min": min(mixtures), "max": max(mixtures)}
    for index, seat in enumerate(PANELS):
        baseline = [r[index] == "sign" for r in choices]
        possible = [
            (sum(x != y for x, y in zip(baseline, labels, strict=True)), difference(labels))
            for labels in product((False, True), repeat=len(choices))
        ]
        for k in range(len(choices) + 1):
            assert reviewers[seat]["worst_gain"][k] == min(g for flips, g in possible if flips <= k)


def test_zero_denominators_and_negative_gain_are_allowed():
    cases = {
        "one": {
            "targets": {"A": "sign", "B": "return"},
            "approved": {"snapshot": True, "supplemented": False},
        }
    }
    reviewers, bounds = joint.sensitivity(cases)
    assert reviewers["A"]["snapshot"]["unsafe"] == reviewers["B"]["snapshot"]["acceptable"] == 0
    assert reviewers["A"]["worst_gain"] == [-1, -1]
    assert reviewers["B"]["worst_gain"] == [1, -1]
    assert bounds == {"min": -1, "max": 1}


@pytest.mark.parametrize(
    "problem",
    (
        "wrong_panel",
        "wrong_signer",
        "panel_draft",
        "signer_draft",
        "stale_packet",
        "panel_order",
        "signer_order",
        "duplicate_id",
        "duplicate_ref",
        "missing_vote",
        "duplicate_key",
        "bad_reason",
    ),
)
def test_incomplete_or_ambiguous_ballots_fail_closed(files, tmp_path, problem):
    a, _, k, *_ = files
    wrapper, answers = strict_json(a), strict_json(k)
    if problem == "wrong_panel":
        files[0], files[1] = files[1], files[0]
    elif problem == "wrong_signer":
        files[2], files[3] = files[3], files[2]
    elif problem == "panel_draft":
        wrapper["schema"] = "accessrisk.draft.v1"
    elif problem == "signer_draft":
        answers = {"schema": "accessrisk.signoff-draft.v1", "entries": answers}
    elif problem == "stale_packet":
        wrapper["packet_sha256"] = "0" * 64
    elif problem == "panel_order":
        wrapper["answers"].reverse()
    elif problem == "signer_order":
        answers.reverse()
    elif problem == "duplicate_id":
        wrapper["answers"][1] = wrapper["answers"][0]
    elif problem == "duplicate_ref":
        answers[1] = answers[0]
    elif problem == "missing_vote":
        answers.pop()
    elif problem == "bad_reason":
        answers[0]["reason"] += "\n" + PRIVATE
    a.write_bytes(export_json(wrapper))
    k.write_bytes(export_json(answers))
    if problem == "duplicate_key":
        raw = a.read_text().replace('"seat": "A"', '"seat": "A", "seat": "A"')
        assert json.loads(raw) == wrapper
        a.write_text(raw)
    out = tmp_path / "result.json"
    invoke("--compare", *files, "--out", out, success=False)
    assert not out.exists()


def test_private_paths_and_cli_errors_do_not_echo_arguments(files, tmp_path):
    alias = tmp_path / "study"
    alias.symlink_to(HOME, target_is_directory=True)
    out = tmp_path / "out.json"
    out.write_bytes(b"earlier private run")
    link = tmp_path / "link"
    link.symlink_to(tmp_path / "missing.json")
    for target in (out, link, alias / "new-local-output.json", tmp_path / PRIVATE / "out.json"):
        invoke("--compare", *files, "--out", target, success=False)
    assert out.read_bytes() == b"earlier private run"
    assert not link.exists() and not (alias / "new-local-output.json").exists()
    invoke("--compare", *files, success=False)
    invoke("--check", "--out", out, success=False)
    invoke("--check", "--" + PRIVATE, success=False)

    hardlink = tmp_path / "other"
    hardlink.hardlink_to(files[0])
    ballot_link = tmp_path / "alias"
    ballot_link.symlink_to(files[0])
    for path in (hardlink, files[0], tmp_path, alias / "submissions/K.json"):
        with pytest.raises(RosterError):
            joint.input_paths([files[0], path, *files[2:]])
    with pytest.raises(RosterError):
        joint.input_paths([ballot_link, *files[1:]])
    parent_link = tmp_path / "selected-folder"
    parent_link.symlink_to(tmp_path, target_is_directory=True)
    assert joint.input_paths([parent_link / path.name for path in files]) == tuple(
        path.resolve() for path in files
    )


def test_local_review_rechecks_the_rendered_signing_packets(files, monkeypatch):
    render = joint.form
    monkeypatch.setattr(joint, "form", lambda *args: render(*args) + b"drift")
    with pytest.raises(RosterError, match="Different signing packets"):
        joint.compare(files)
