"""Unsigned preview replay at the boundary between the local download and Python CLI."""

import json
import os
import shutil
import subprocess
import sys

import pytest

from scripts import verify_joint_preview as preview


def _example(employee="S02375", ids=(1, 2), preserve=False, conflicts=False):
    return preview._replay(employee, ids, preserve, conflicts)


def _json(obj):
    return json.dumps(obj, ensure_ascii=False).encode()


@pytest.mark.skipif(not shutil.which("node"), reason="Optional parity test uses the local JS model")
def test_unsigned_files_from_the_shipped_model_including_both_policy_switches(tmp_path):
    selections = [example[:4] for example in preview.EXAMPLES]
    script = """
    globalThis.window = globalThis;
    require('./web/governance-batch-data.js');
    require('./web/joint-data.js');
    require('./web/joint-model.js');
    const batch = GOVERNANCE_BATCH;
    for (const [id, ids, preserve, conflict] of JSON.parse(process.argv[1])) {
      const report = JointReview.inspect(batch, JOINT_REVIEW, id);
      const trial = report.trials.find(t => t.remove.join() === ids.join());
      const plan = JointReview.choose(report, ids,
        {preserveOptional: preserve, conflictsFirst: conflict});
      console.log(JSON.stringify({
        schema:'accessrisk/joint-preview/1', synthetic:true, as_of:batch.as_of,
        input_sha256:batch.input_sha256, employee:id, days:report.horizon, prior:report.prior,
        prior_item_days:report.prior_item_days, source_items:report.sources,
        policy_atoms:batch.policy_atoms, requested:trial, preserve_optional:preserve,
        conflicts_first:conflict, recommended:plan
      }));
    }
    """
    process = subprocess.run(
        ["node", "-e", script, json.dumps(selections)],
        cwd=preview.ROOT,
        check=True,
        capture_output=True,
        timeout=30,
    )
    for n, (line, spec) in enumerate(zip(process.stdout.splitlines(), selections, strict=True)):
        path = tmp_path / f"joint-preview-{n}.json"
        path.write_bytes(json.dumps(json.loads(line), indent=2).encode() + b"\n")
        actual = preview.verify(preview._read(path))
        assert actual == json.loads(line)
        assert actual["employee"] == spec[0] and actual["requested"]["remove"] == list(spec[1])


def test_pinned_examples_and_standalone_cli_with_no_site_packages(tmp_path):
    preview.self_check()
    example = tmp_path / "preview.json"
    data = _json(_example())
    example.write_bytes(data)
    process = subprocess.run(
        [sys.executable, "-ISB", preview.__file__, str(example)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert process.stdout.startswith("复核一致，S02375")
    assert "45 项天" in process.stdout and "建议试撤 G1" in process.stdout
    assert preview.LIMIT in process.stdout and not process.stderr
    assert example.read_bytes() == data
    assert list(tmp_path.iterdir()) == [example]


@pytest.mark.parametrize(
    "employee",
    [
        "S00009",
        "S00026",
        "S00341",
        "S05001",
        "S00000",
        "s02375",
        "S０２３７５",
        2375,
    ],
)
def test_excluded_unknown_and_invalid_subjects_are_refused(employee):
    with pytest.raises(ValueError):
        preview.verify(_json(_example() | {"employee": employee}))


@pytest.mark.parametrize(
    "selection",
    [
        [2, 1],
        [1, 1],
        [0],
        [-1],
        [True, 2],
        ["1", 2],
        [99],
        [1.0, 2],
        None,
        {},
        [1, 2, 3, 4, 5, 6, 7],
    ],
)
def test_only_sorted_active_integer_sources(selection):
    obj = _example()
    obj["requested"]["remove"] = selection
    with pytest.raises(ValueError):
        preview.verify(_json(obj))


def test_inactive_assignment_cannot_be_used_even_when_numbered_between_live_assignments():
    obj = _example("S01303", (1, 3))
    assert [row["source"] for row in obj["source_items"]] == [1, 3]
    obj["requested"]["remove"] = [1, 2, 3]
    with pytest.raises(ValueError):
        preview.verify(_json(obj))


def test_duplicate_keys_noninteger_tokens_malformed_documents_and_size_limit():
    raw = _json(_example())
    for invalid in [
        b"",
        b"[]",
        b"null",
        b"\xff",
        raw[:-1],
        raw + b"{}",
        raw + b" " * preview.MAX_BYTES,
        raw.replace(b'"employee":', b'"employee": "S02375", "employee":'),
        raw.replace(b'"lost_item_days":', b'"lost_item_days": 0, "lost_item_days":', 1),
        raw.replace(b'"source":', rb'"sour\u0063e": 1, "source":', 1),
        *(
            raw.replace(b'"prior_item_days": 0', b'"prior_item_days": ' + token)
            for token in (b"-0", b"0.0", b"0e0", b"NaN", b"Infinity", b"-Infinity", b"1" * 5000)
        ),
    ]:
        assert invalid != raw
        with pytest.raises(ValueError):
            preview.verify(invalid)
    padded = raw.ljust(preview.MAX_BYTES, b" ")
    assert preview.verify(padded)["employee"] == "S02375"
    with pytest.raises(ValueError):
        preview.verify(padded + b" ")


def test_same_count_does_not_excuse_changed_fields_dates_or_policy():
    original = _example()
    for key, value in [
        ("synthetic", 1),
        ("as_of", "2026-12-14"),
        ("input_sha256", "0" * 64),
        ("schema", "accessrisk/joint-preview/2"),
        ("days", 61),
        ("prior_item_days", False),
        ("preserve_optional", 0),
        ("conflicts_first", 0),
        ("extra", True),
    ]:
        with pytest.raises(ValueError):
            preview.verify(_json(original | {key: value}))

    def changes():
        doc = _example()
        doc["requested"]["impact"][0]["start"] -= 1
        yield doc
        doc = _example()
        doc["requested"]["impact"][0]["items"][0] -= 1
        yield doc
        doc = _example()
        doc["source_items"].reverse()
        yield doc
        doc = _example()
        doc["source_items"][0]["source"] = True
        yield doc
        doc = _example()
        doc["source_items"][0]["items"].reverse()
        yield doc
        doc = _example()
        doc["policy_atoms"][0][0] = "unknown"
        yield doc
        doc = _example()
        doc["recommended"]["unverified"] = True
        yield doc
        doc = _example()
        del doc["recommended"]["remaining_conflicts"]
        yield doc
        doc = _example()
        del doc["recommended"]
        yield doc
        doc = _example("S00014", (2, 3))
        doc["prior"][0]["items"].pop()
        yield doc
        doc = _example("S00411", (2,))
        doc["requested"]["outside_removed"][0]["end"] -= 1
        yield doc
        doc = _example("S00411", (2,))
        doc["recommended"]["optional_lost"] = []
        yield doc
        doc = _example("S00059", (3,))
        doc["recommended"]["remaining_conflicts"][0]["region"] = "west"
        yield doc
        doc = _example("S00411", (2,))
        doc["preserve_optional"] = True
        yield doc
        doc = _example("S00059", (3,))
        doc["conflicts_first"] = True
        yield doc
        doc = _example()
        doc["recommended"]["remove"] = [2]  # Same effect, wrong deterministic tie break.
        yield doc

    for doc in changes():
        with pytest.raises(ValueError):
            preview.verify(_json(doc))


def test_unsigned_conditions_can_be_replaced_if_the_new_claim_is_consistent():
    obj = _example("S00022", (1, 2))
    obj["preserve_optional"] = True  # This employee has no optional items.
    assert preview.verify(_json(obj))["preserve_optional"] is True


def test_errors_do_not_echo_filenames_inputs_or_tracebacks(tmp_path, capsys):
    private = "DO-NOT-PRINT"
    source = tmp_path / private
    alias = tmp_path / f"{private}-link"

    def refused(path):
        assert preview.main([str(path)]) == 1
        output = capsys.readouterr()
        assert not output.out and output.err.startswith("复核未通过")
        assert private not in output.err and str(tmp_path) not in output.err
        assert "Traceback" not in output.err

    refused(source)
    refused(tmp_path)
    for raw in (
        b"",
        _json({"employee": private}),
        b"[" * 3000,
        private.encode(),
        b" " * (preview.MAX_BYTES + 1),
    ):
        source.write_bytes(raw)
        refused(source)
    source.write_bytes(_json(_example()))
    alias.symlink_to(source)
    refused(alias)
    if hasattr(os, "mkfifo"):
        fifo = tmp_path / "pipe"
        os.mkfifo(fifo)
        refused(fifo)
    assert preview.main(["--" + private]) == 2
    assert private not in capsys.readouterr().err
