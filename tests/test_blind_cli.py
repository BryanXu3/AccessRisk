"""The review desk must not leak its answer key or send local reports to the public tree."""

import json
import subprocess
import sys
from copy import deepcopy
from hashlib import sha256

import pytest

from research.blind_review.design import (
    DAY,
    HERE,
    LOCK,
    PANELS,
    ROOT,
    digest,
    export_json,
    load_design,
    strict_json,
)
from research.blind_review.panel import FORM, local_sheet, ordered_ids, original, require_private

RUN = HERE / "run.py"


def run(*args, success=True):
    result = subprocess.run(
        [sys.executable, "-ISB", RUN, *args],
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert (result.returncode == 0) == success, (result.stdout, result.stderr)
    assert "Traceback" not in result.stderr
    return result.stdout


def file(folder, name, data):
    dest = folder / name
    dest.write_bytes(export_json(data))
    return dest


def sample(tmp_path):
    rows, _ = load_design()
    sheets = original(rows)
    paths = []
    for seat, sheet in zip(PANELS, sheets, strict=True):
        answers = [{**item, "reason": "TEST_ONLY_PRIVATE_FREE_TEXT"} for item in sheet]
        packet = {
            "seat": seat,
            "schema": FORM,
            "packet_sha256": strict_json(LOCK)["packets"][seat],
            "answers": answers,
        }
        paths.append(file(tmp_path, seat + ".json", packet))
    return paths


def test_packet_standalone_and_simulation_disjoint(tmp_path):
    folder = tmp_path / "packet"
    run("--prepare", folder)
    assert {x.name for x in folder.iterdir()} == {"review-A.html", "review-B.html"}
    rows, _ = load_design()
    for seat in PANELS:
        path = folder / f"review-{seat}.html"
        raw = path.read_text(encoding="utf-8")
        assert "default-src 'none'" in raw and "sha256-" in raw
        assert strict_json(LOCK)["packets"][seat] in raw
        assert all(uid in raw for uid in ordered_ids(rows, seat))
        assert not any(
            word in raw
            for word in (
                "window.BLIND_REVIEW",
                "last_login",
                "idle90",
                "omissions",
                "held_required",
                "http://localhost",
                "Grafana",
                "Odoo",
                "TEST_ONLY_PRIVATE_FREE_TEXT",
            )
        )
        if sys.platform != "win32":
            assert path.stat().st_mode & 0o077 == 0
    run("--prepare", folder, success=False)


def test_reviewer_output_is_fresh_separate_and_never_contains_prose(tmp_path):
    paths = sample(tmp_path)
    report = tmp_path / "comparison.json"
    changed = strict_json(paths[1])
    case = next(x for x in changed["answers"] if x["verdict"] == "assess")
    case.update(verdict="defer", must=[], may=[])
    file(tmp_path, paths[1].name, changed)
    public = [HERE / "results.json", ROOT / "web/blind-data.js"]
    signature = [digest(x.read_bytes()) for x in public]
    page = tmp_path / "comparison.html"
    run("--panel", *paths, "--out", report, "--html", page)
    html = page.read_text()
    assert "TEST_ONLY_PRIVATE_FREE_TEXT" not in html
    assert html.count('data-kind="disputed"') == 1
    assert html.count("<article ") == 48
    other = tmp_path / "unwritten.json"
    for path in (page, other, ROOT / "web" / "private-result.html"):
        run("--panel", *paths, "--out", other, "--html", path, success=False)
        assert not other.exists()
    assert page.read_text() == html
    result = strict_json(report)
    assert result["agreement"]["exact"] == 47
    assert result["agreement"]["disputed"] == [case["id"]]
    assert result["common"]["policies"]["receipts"]["assessed"] == 36
    assert result["first"]["policies"]["receipts"]["assessed"] == 37
    assert result["second"]["policies"]["receipts"]["assessed"] == 36
    assert "TEST_ONLY_PRIVATE_FREE_TEXT" not in report.read_text()
    assert result["submissions"] == [sha256(p.read_bytes()).hexdigest() for p in paths]
    run("--panel", *paths, "--out", report, success=False)
    run("--panel", *paths[::-1], "--out", tmp_path / "swapped.json", success=False)
    assert not (tmp_path / "swapped.json").exists()
    assert [digest(x.read_bytes()) for x in public] == signature


@pytest.mark.parametrize(
    "defect", ["duplicate", "wrong-seat", "draft", "reordered", "version", "missing", "extra"]
)
def test_bad_sheet_never_counts(tmp_path, defect):
    rows, _ = load_design()
    path = sample(tmp_path)[0]
    payload = deepcopy(strict_json(path))
    if defect == "duplicate":
        path.write_bytes(b'{"seat":"A",' + path.read_bytes()[1:])
    else:
        if defect == "wrong-seat":
            payload["seat"] = "B"
        if defect == "draft":
            payload["schema"] = "accessrisk.draft.v1"
        if defect == "reordered":
            payload["answers"].reverse()
        if defect == "version":
            payload["packet_sha256"] = "e" * 64
        if defect == "missing":
            payload["answers"].pop()
        if defect == "extra":
            payload["reviewer"] = "anonymous"
        file(tmp_path, path.name, payload)
    with pytest.raises(ValueError):
        local_sheet(rows, "A", path)


def test_no_overwrite_or_public_output(tmp_path):
    with pytest.raises(ValueError):
        require_private(ROOT / "web/secret-example-file.json")
    demo = tmp_path / "example"
    run("--example", demo)
    source, manifest = demo / "book.json", demo / "receipts.json"
    path = tmp_path / "plan.json"
    run("--review", source, manifest, "--as-of", DAY, "--out", path)
    initial = strict_json(path)
    assert len(initial["review"]) == 48 and len(initial["open_reductions"]) == 12
    rows = strict_json(source)
    edited = next(r for r in rows if r["id"] == "LF77")
    edited["receipts"].pop(1)
    file(demo, source.name, rows)
    changed = tmp_path / "with-gap.json"
    run("--review", source, manifest, "--as-of", DAY, "--out", changed)
    check = strict_json(changed)
    before = {r["id"]: r for r in initial["review"]}
    after = {r["id"]: r for r in check["review"]}
    assert after["LF77"]["receipts"]["status"] == "hold"
    assert [i for i in before if before[i] != after[i]] == ["LF77"]
    run("--review", source, manifest, "--as-of", DAY, "--out", path, success=False)
    assert strict_json(path) == initial
    run(
        "--review",
        source,
        manifest,
        "--as-of",
        "2027-04-01",
        "--out",
        tmp_path / "bad",
        success=False,
    )
    assert not (tmp_path / "bad").exists()


def test_both_captures_and_an_individual_readback():
    case = json.loads(run("--case", "LF77"))
    assert case["outcomes"]["export"]["lost"] == ["B.self", "B.pool"]
    assert case["outcomes"]["receipts"]["resolved"]
    for command, filenames, count in (
        ("--compare", ("observed", "repeat"), 136),
        ("--compare-relief", ("relief-forward", "relief-reverse"), 41),
    ):
        for i, basename in enumerate(filenames):
            out = json.loads(run(command, HERE / (basename + ".json")))
            assert out["checkpoints"] == count and out["reverse"] is bool(i)
    run("--case", "unknown", success=False)
