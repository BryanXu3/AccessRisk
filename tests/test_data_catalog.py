from pathlib import Path

from accessrisk.data_catalog import Asset, compare_catalog, inspect_catalog


def _find(report, key):
    return next(check for check in report["assets"][0]["checks"] if check["id"] == key)


def test_schema_drift_produces_evidence_and_keeps_event_values_out(tmp_path):
    source = tmp_path / "events.csv"
    source.write_text("actor,action\n<user:4>,sample action\n")
    inventory = (
        Asset(
            "sample", "Event schema", "events.csv", "local", "source", "Demo", ("actor", "action")
        ),
    )
    baseline = inspect_catalog(tmp_path, inventory)
    assert baseline["totals"]["findings"] == 0
    assert "<user:4>" not in str(baseline)
    source.write_text("actor,raw_secret\n<user:4>,sensitive value\n")
    current = inspect_catalog(tmp_path, inventory)
    assert _find(current, "schema")["status"] == "finding"
    assert current["assets"][0]["fields"][1]["classification"] == "unclassified"
    assert "sensitive value" not in str(current)
    assert compare_catalog(baseline, current) == [
        {
            "asset": "sample",
            "status": "changed",
            "content_changed": True,
            "fields": {"added": ["raw_secret"], "removed": ["action"], "changed": []},
        },
    ]


def test_missing_registry_input_is_a_lineage_finding(tmp_path: Path):
    (tmp_path / "events.csv").write_text("actor\n<user:4>\n")
    derived = Asset(
        "sample",
        "Event schema",
        "events.csv",
        "",
        "derived",
        "Demo",
        ("actor",),
        upstream=("unknown",),
    )
    outcome = inspect_catalog(tmp_path, (derived,))
    assert _find(outcome, "owner")["status"] == "finding"
    assert _find(outcome, "lineage")["status"] == "missing"
