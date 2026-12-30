"""Verify evidence separation, score pairing and local use without changing the archive."""

import json
import subprocess
import sys
from copy import deepcopy

import pytest

from accessrisk.term_review import RosterError
from research.blind_review.signoff.packets import ARMS, HOME, PAIRS, SEATS, checked, form
from research.blind_review.signoff.run import PUBLISHED, SUBMISSIONS, verified
from research.blind_review.signoff.scoring import measure, votes


@pytest.fixture(scope="module")
def prepared():
    return checked()


def sample(seat):
    return json.loads((SUBMISSIONS / (seat + ".json")).read_text())


def test_only_receipts_can_differ_within_one_proposal(prepared):
    cases, design, raw = prepared
    positions = design["seats"]
    all_aliases = set()
    for seat in SEATS:
        assert len(positions[seat]) == len(cases) == 25
        assert len(raw[seat].decode().split("### ")) == 26
        assert {m["id"] for m in positions[seat]} == cases.keys()
        assert sorted(sum(m["arm"] == arm for m in positions[seat]) for arm in ARMS) == [12, 13]
        for item in positions[seat]:
            assert item["ref"] not in all_aliases
            all_aliases.add(item["ref"])
    for uid, (row, card) in cases.items():
        assert card["export"]["status"] in {"match", "plan"}
        for pair in PAIRS:
            packets = {}
            for s in pair:
                item = next(data for data in positions[s] if data["id"] == uid)
                text = form(cases, [item]).decode().split("### ")[1]
                assert item["ref"] in text
                assert row["memo"] in text and card["export"]["reason"] not in text
                assert all(
                    f not in text
                    for f in ("snapshot", "supplemented", "reference", "outcomes", "resolved")
                )
                packets[item["arm"]] = text.replace(item["ref"], "ID").splitlines()
            a, b = [packets[key] for key in ARMS]
            assert not any(s.startswith("- 回执 ") for s in a)
            assert a == [s for s in b if not s.startswith("- 回执 ")]
            assert len(b) - len(a) == len(row["receipts"])


@pytest.mark.parametrize(
    "field", ["reorder", "duplicate", "short", "unknown", "control", "seat", "empty", "extra"]
)
def test_wrong_or_incomplete_sheet_is_not_a_vote(prepared, field):
    desk = prepared[1]["seats"]["K"]
    sheet = sample("K")
    if field == "reorder":
        sheet[0], sheet[1] = sheet[1], sheet[0]
    elif field == "duplicate":
        sheet[2] = sheet[0]
    elif field == "short":
        sheet.pop()
    elif field == "unknown":
        sheet[0]["decision"] = "?"
    elif field == "control":
        sheet[0]["reason"] = "a\nb"
    elif field == "seat":
        sheet = sample("M")
    elif field == "empty":
        sheet[0]["reason"] = " "
    elif field == "extra":
        sheet[0]["expected"] = "sign"
    with pytest.raises(RosterError):
        votes(desk, sheet)


def test_disagreeing_desk_can_delay_work_and_stop_a_bad_confirmation(prepared):
    layout = prepared[1]["seats"]
    by_seat = {s: votes(layout[s], sample(s)) for s in SEATS}
    ref = verified()["cases"]
    original = deepcopy(ref)
    good = "XUGD2B"
    bad = "QQE5T"

    def alter(key, decision):
        desk = next(s for s in "KL" if by_seat[s][key]["arm"] == "snapshot")
        by_seat[desk][key]["decision"] = decision

    alter(good, "hold")
    alter(bad, "return")
    r = measure(ref, by_seat)
    assert set(r["disagreements"]["snapshot"]) == {good, bad}
    assert r["disagreements"]["supplemented"] == []
    assert r["two_required"]["snapshot"]["delayed"] == [good]
    assert r["two_required"]["snapshot"]["missed_stop"] == ["SYR2EU"]
    assert r["replications"]["KL"]["all"]["snapshot"]["exact"] == 19
    assert r["replications"]["KL"]["control"]["snapshot"]["unsafe"] == 0
    assert r["replications"]["KL"]["control"]["released"] == [good]
    assert ref == original


def invoke(*args, success=True):
    p = subprocess.run(
        [sys.executable, "-ISB", HOME / "run.py", *args],
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )
    assert (p.returncode == 0) == success, (p.stdout, p.stderr)
    assert "Traceback" not in p.stderr
    return p.stdout


def test_private_replications_do_not_rewrite_material_or_publish_free_text(tmp_path, prepared):
    original = PUBLISHED.read_bytes()
    folder = tmp_path / "packets"
    invoke("--prepare", folder)
    assert all((folder / (s + ".md")).read_bytes() == prepared[-1][s] for s in SEATS)
    invoke("--prepare", folder, success=False)
    sheets = []
    for s in SEATS:
        file = tmp_path / (s + ".json")
        rows = sample(s)
        rows[0]["reason"] = "PRIVATE_REMARK_NOT_FOR_EXPORT"
        file.write_text(json.dumps(rows, ensure_ascii=False))
        sheets.append(file)
    out = tmp_path / "result.json"
    invoke("--compare", *sheets, "--out", out)
    data = json.loads(out.read_text())
    assert "PRIVATE_REMARK_NOT_FOR_EXPORT" not in out.read_text()
    assert "Unverified local" in data["study"]
    assert data["two_required"] == verified()["two_required"]
    assert all("reason" not in v for case in data["cases"].values() for v in case["votes"].values())
    raw = out.read_bytes()
    invoke("--compare", *sheets, "--out", out, success=False)
    assert out.read_bytes() == raw
    invoke("--compare", *sheets[::-1], "--out", tmp_path / "wrong.json", success=False)
    assert not (tmp_path / "wrong.json").exists()
    invoke("--compare", *sheets, "--out", HOME / "private-result.json", success=False)
    assert PUBLISHED.read_bytes() == original


def test_the_five_intercepted_are_not_the_five_repaired():
    r = verified()
    for pair in PAIRS:
        primary = r["replications"][pair]["all"]
        assert primary["snapshot"]["exact"] == 20 and primary["supplemented"]["exact"] == 25
        assert set(primary["intercepted"]) == {"SYR2EU", "T6S9F8", "QQE5T", "HB6XF", "LF77"}
        assert not primary["newly_delayed"] and not primary["newly_signed"]
        gained = json.loads((HOME.parent / "results.json").read_bytes())["common"]["change"][
            "fixed"
        ]
        assert set(primary["intercepted"]) & set(gained) == {"LF77", "T6S9F8"}
    assert json.loads(invoke("--case", "LF77"))["reference"] == "return"
    invoke("--case", "LY38P", success=False)
    invoke("--check")
    subprocess.run(
        [sys.executable, "-ISB", HOME / "audit.py"], check=True, capture_output=True, timeout=30
    )
