import pandas as pd

from accessrisk.cases import SAMPLE_REFS, review_queue
from accessrisk.ranking import COUNTS


def test_review_queue_has_evidence_without_label_fields():
    day = pd.Timestamp("2026-01-01")
    scores = pd.DataFrame(
        [
            {
                "day": day,
                "account": name,
                "label": label,
                "iforest_context": 0.8,
                "history_ready": True,
                **dict.fromkeys(COUNTS, 5),
                **{f"history_{key}_median": 2.5 for key in COUNTS},
            }
            for name, label in (("b", True), ("a", False))
        ]
    )
    refs = pd.DataFrame(
        [
            {
                "day": day,
                "account": name,
                **dict.fromkeys(SAMPLE_REFS),
                "file_first_id": f"file-{name}",
            }
            for name in ("b", "a")
        ]
    )
    (case,) = review_queue(scores, refs, "2026-01-01", "iforest_context", 1)
    assert case["account"] == "a"
    assert case["representative_event_ids"] == {"file_first_id": "file-a"}
    assert "label" not in case
