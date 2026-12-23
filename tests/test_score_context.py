import json

import duckdb
import pandas as pd
import pytest

from accessrisk.device_ablation import fit_and_score
from accessrisk.device_review import ARM
from accessrisk.queue_workspace import QueueWorkspace
from accessrisk.score_context import FEATURES, generate

DAY = "2011-04-12"


@pytest.fixture
def local_queue(tmp_path):
    queue = QueueWorkspace(tmp_path)
    queue.scores.parent.mkdir(parents=True)
    queue.staged.mkdir(parents=True)
    queue.score_context.parent.mkdir(parents=True)
    rows = [
        (day, f"acct-{index:02}", index % 2, *features)
        for day, feature_rows in (
            ("2010-10-27", [(1, 1, 0, 0, 0, 0)] * 8 + [(4, 2, 3, 2, 3, 2)] * 5),
            (DAY, [(index + 2, 2, 2, 1, 3, 2) for index in range(21)]),
        )
        for index, features in enumerate(feature_rows)
    ]
    frame = pd.DataFrame(rows, columns=["day", "account", "label", *FEATURES])
    frame["day"] = pd.to_datetime(frame["day"])
    scores = fit_and_score(frame, FEATURES).assign(arm=ARM)
    with duckdb.connect() as db:
        db.from_df(scores).write_parquet(str(queue.scores))
        db.from_df(frame).write_parquet(str(queue.staged / "user_day.parquet"))
        db.execute(
            """
            COPY (
                SELECT day, account, 'l' AS logon_first_id, 'l' AS logon_last_id,
                       'f' AS file_first_id, 'f' AS file_last_id,
                       'd' AS connect_first_id, 'd' AS connect_last_id
                FROM frame
            ) TO ? (FORMAT PARQUET)
            """,
            [str(queue.staged / "evidence.parquet")],
        )
    return queue


def test_frozen_context_is_label_free_and_keeps_queue_order(local_queue):
    queue = local_queue
    original = queue.queue(DAY)["cases"]
    artifact = generate(queue.scores, queue.staged / "user_day.parquet")
    assert artifact["verified_cases"] == 20
    assert artifact["max_abs_score_error"] == 0
    assert artifact["fit_candidates"] == 13
    assert artifact["references"] == {
        "logon": {"logon_count": 1, "logon_hosts": 1},
        "file": {"file_count": 0, "file_hosts": 0},
        "connect": {"connect_count": 0, "connect_hosts": 0},
    }
    raw = json.dumps(artifact)
    assert '"label"' not in raw
    queue.score_context.write_text(raw)
    updated = queue.queue(DAY)["cases"]
    for old, new in zip(original, updated, strict=True):
        assert new["representative_event_ids"]["connect_first_id"] == "d"
        context = new["score_context"]
        assert context["fit_candidates"] == 13
        assert [group["group"] for group in context["sensitivity"]] == ["logon", "file", "connect"]
        assert any(group["score"] != old["score"] for group in context["sensitivity"])
        assert {key: new[key] for key in old} == old


def test_bad_context_for_any_case_hides_context_for_entire_day(local_queue):
    queue = local_queue
    user_days = queue.staged / "user_day.parquet"
    original = queue.queue(DAY)
    artifact = generate(queue.scores, user_days)
    valid_report = json.dumps(artifact)
    artifact["days"][DAY][-1]["score"] += 0.01
    queue.score_context.write_text(json.dumps(artifact))
    assert queue.queue(DAY) == original
    queue.score_context.write_text("{malformed")
    assert queue.queue(DAY) == original

    queue.score_context.write_text(valid_report)
    with duckdb.connect() as db:
        scores = db.read_parquet(str(queue.scores)).df()
        scores["score"] += 0.01
        db.from_df(scores).write_parquet(str(queue.scores))
    assert not any("score_context" in case for case in queue.queue(DAY)["cases"])
    with pytest.raises(ValueError, match="Frozen top-20 score mismatch"):
        generate(queue.scores, user_days)
