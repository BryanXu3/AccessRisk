import re
from collections import Counter

from accessrisk.routing_cases import supplemental_corpus
from accessrisk.v3_investigation import SOURCE_FACTS, _decision, constructed_corpus

EXPECTED_COMPLETE = {
    "invoice-retry": ("allowed", "authorization_consistent"),
    "morning-export": ("drift", "authorization_mismatch"),
    "billing-read": ("drift", "authorization_mismatch"),
    "stock-audit": ("denied", "authorization_consistent"),
    "support-transfer": ("drift", "obsolete_identity_mapping"),
    "rota-change": ("denied", "identity_consistent"),
    "returns-desk": ("allowed", "identity_consistent"),
    "warehouse-rotation": ("drift", "obsolete_identity_mapping"),
    "metrics-promotion": ("allowed", "catalog_consistent"),
    "archive-preview": ("drift", "stale_catalog_classification"),
    "masked-sample": ("denied", "catalog_consistent"),
    "shipment-history": ("drift", "stale_catalog_classification"),
}


def test_questions_are_unique_and_balanced_across_language_and_source():
    corpus = supplemental_corpus()
    original = constructed_corpus()
    assert isinstance(corpus, tuple)
    assert len(corpus) == 24
    assert len({case.case_id for case in corpus}) == 24
    assert all(re.fullmatch(r"[a-z]+(?:-[a-z]+)*", case.case_id) for case in corpus)
    assert {case.case_id for case in corpus}.isdisjoint(case.case_id for case in original)

    complete = [case for case in corpus if case.missing is None]
    assert len({case.question for case in complete}) == 12
    assert {case.question for case in corpus}.isdisjoint(case.question for case in original)
    assert all(1 <= len(case.question.strip()) <= 600 for case in corpus)

    balance = Counter(
        (case.required[1], bool(re.search(r"[\u4e00-\u9fff]", case.question))) for case in complete
    )
    assert balance == {
        (group, is_chinese): 2
        for group in ("authorization", "identity", "catalog")
        for is_chinese in (False, True)
    }


def test_incomplete_cases_change_only_one_required_observation():
    corpus = supplemental_corpus()
    missing_counts = Counter()
    for complete, incomplete in zip(corpus[::2], corpus[1::2], strict=True):
        assert complete.missing is None
        assert incomplete.case_id == f"{complete.case_id}-missing"
        assert incomplete.question == complete.question
        assert incomplete.required == complete.required
        database, comparator = complete.required
        assert database == "database"
        assert comparator in {"authorization", "identity", "catalog"}
        assert incomplete.missing in complete.required
        assert complete.records.keys() == SOURCE_FACTS.keys()
        assert incomplete.records == {
            source: record
            for source, record in complete.records.items()
            if source != incomplete.missing
        }
        missing_counts[comparator, incomplete.missing] += 1
    assert missing_counts == {
        (group, missing): 2
        for group in ("authorization", "identity", "catalog")
        for missing in ("database", group)
    }


def test_authored_labels_and_references_match_the_backend_decision():
    corpus = supplemental_corpus()
    assert {case.case_id for case in corpus if case.missing is None} == EXPECTED_COMPLETE.keys()
    for case in corpus:
        refs = {record.ref for record in case.records.values()}
        assert len(refs) == len(case.records)
        for source, record in case.records.items():
            assert re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,159}", record.ref)
            assert record.fact in SOURCE_FACTS[source]

        if case.missing is None:
            expected_status, expected_reason = EXPECTED_COMPLETE[case.case_id]
            expected_refs = tuple(case.records[source].ref for source in case.required)
        else:
            expected_status, expected_reason = "unknown", "mandatory_evidence_missing"
            expected_refs = ()
        assert (case.expected_status, case.expected_reason) == (expected_status, expected_reason)
        assert case.expected_refs == expected_refs

        seen = {source: case.records[source] for source in case.required if source in case.records}
        assert _decision(case.required, seen) == {
            "status": expected_status,
            "reason": expected_reason,
            "refs": list(expected_refs),
        }
