"""The exploratory fallback may reduce exposure, never declare a blocked case solved."""

from itertools import pairwise, product

import pytest

from accessrisk.residual_review import certificate, review_residuals, route, triage
from accessrisk.term_intake import strict_json
from accessrisk.term_review import RosterError
from research.blind_review.audit_relief import REPORT, audit_path, verify_relief
from research.blind_review.design import DAY, MANIFEST, load_design
from research.blind_review.measure import verify
from research.blind_review.relief import CAPTURES, scenarios, unpack
from research.term_review.observations import model

CATALOG = model()
ROLES = ("none", "own", "all")


def test_role_certificate_distinguishes_forced_excess_from_approved_optional_rights():
    # B quotes require AB company access and "own" always includes the unassigned queue.
    need = {"B.self"}
    proof = certificate(CATALOG, need, need)
    assert proof == {
        "catalog_size": 192,
        "covering": 64,
        "feasible": 0,
        "minimum_excess": 3,
        "forced": ["A.self", "A.pool", "B.pool"],
    }
    backup = certificate(CATALOG, need, need | {"B.pool"})
    assert backup["minimum_excess"] == 2 and backup["forced"] == ["A.self", "A.pool"]
    feasible = certificate(CATALOG, {"A.self"}, {"A.self", "A.pool"})
    assert feasible["feasible"] == 1 and feasible["minimum_excess"] == 0
    incomplete = CATALOG.copy()
    del incomplete["none", "none", "A", 0]
    with pytest.raises(RosterError):
        certificate(incomplete, need, need)


def endpoints(start, allowed, mode):
    """Enumerate possible end configurations directly, independently of the route search.

    A newly added viewer can be installed first while the old editor still covers its view.
    Every other board change is a deletion. A sales group can be downgraded in one operation.
    These bounds give the exact minimum number of edits for each admissible end configuration.
    """
    sales, finance, company, mask = start
    keep = CATALOG[start] & allowed
    eligible = ROLES[: ROLES.index(sales) + 1] if mode == "sales" else [sales]
    addable = (1 if mask & 4 and "A.view" in keep else 0) | (
        2 if mask & 8 and "B.view" in keep else 0
    )
    for role, board in product(eligible, range(32)):
        if board & ~(mask | addable):
            continue
        state = role, finance, company, board
        if keep <= CATALOG[state] <= CATALOG[start]:
            yield state, (mask ^ board).bit_count() + (sales != role)


def objective(rights, allowed, count):
    conflicts = sum({zone + ".peer", zone + ".edit"} <= rights for zone in "AB")
    return conflicts, len(rights - allowed), count


@pytest.mark.parametrize("mode", ["boards", "sales"])
@pytest.mark.parametrize(
    "allowed",
    [
        {"A.self", "B.self", "B.pool"},
        {"A.view", "B.view"},
        {"A.self", "A.view", "A.edit", "B.view"},
    ],
)
def test_every_start_reaches_the_best_permitted_endpoint_without_temporary_loss(mode, allowed):
    for start in product(ROLES, ["none"], ["A", "AB"], range(32)):
        path, count = route(CATALOG, start, mode, allowed)
        candidates = dict(endpoints(start, allowed, mode))
        best = min(objective(CATALOG[state], allowed, n) for state, n in candidates.items())
        assert path[0] == start and count == len(candidates)
        assert objective(CATALOG[path[-1]], allowed, len(path) - 1) == best
        keep = CATALOG[start] & allowed
        for prev, nxt in pairwise(path):
            assert nxt in candidates and prev[1:3] == nxt[1:3]
            assert keep <= CATALOG[nxt] <= CATALOG[prev]
            assert (prev[3] ^ nxt[3]).bit_count() + (prev[0] != nxt[0]) == 1
            if prev[0] != nxt[0]:
                assert mode == "sales" and ROLES.index(nxt[0]) < ROLES.index(prev[0])
            if nxt[3] > prev[3]:
                assert (nxt[3] - prev[3] == 1 and prev[3] & 4 and "A.view" in keep) or (
                    nxt[3] - prev[3] == 2 and prev[3] & 8 and "B.view" in keep
                )


def test_replacing_editor_must_keep_the_approved_view_live_and_cannot_add_direct_access():
    start = ("own", "none", "AB", 8)
    path, _ = route(CATALOG, start, "boards", {"B.view", "B.self", "B.pool"})
    assert [s[3] for s in path] == [8, 10, 2]
    assert all("B.view" in CATALOG[s] for s in path)
    with pytest.raises(RosterError):
        route(CATALOG, start, "company", {"B.view"})


def test_only_active_nonconflicting_blocks_enter_and_any_unmet_duty_halts_both_modes():
    rows, cards = load_design()
    pending = review_residuals(rows, strict_json(MANIFEST), CATALOG, as_of=DAY)
    assert pending == triage(cards, CATALOG)
    by_id = {item["id"]: item for item in pending}
    assert len(by_id) == 12
    assert not ({"QK7Y", "W5QA9", "W6ELY", "SYR2EU", "QQE5T"} & by_id.keys())
    assert all(
        item["status"] == "open" and item["certificate"]["feasible"] == 0 for item in pending
    )
    gap = by_id["HB6XF"]
    assert gap["gap"] == ["B.self", "B.pool", "B.view"]
    for mode in ("boards", "sales"):
        assert gap[mode]["reason"] == "work_gap" and not gap[mode]["steps"]
        assert by_id["HG6M"][mode]["reason"] == "no_safe_reduction"
        assert by_id["PVF4FV"][mode]["steps"][0]["removed"] == []
        assert by_id["PVF4FV"][mode]["removed"] == ["B.view"]
    assert by_id["LY38P"]["boards"]["removed"] == ["B.view"]
    assert by_id["LY38P"]["sales"]["removed"] == ["A.peer", "B.peer", "B.view"]
    # An untrusted precomputed block cannot override the measured starting configuration.
    card = next(c for c in cards if c["id"] == "LY38P")
    card["before"]["rights"] = []
    with pytest.raises(RosterError):
        triage([card], CATALOG)


def test_no_credit_for_unnecessary_steps_or_stopping_at_an_inferior_safe_state():
    _, cards = load_design()
    cases, pending = scenarios(cards)
    case = next(c for c in cases if c["id"] == "PVF4FV")
    result = next(r for r in pending if r["id"] == case["id"])["boards"]
    start = tuple(case["before"]["state"])
    label = {"must": ["B.self"], "may": []}
    assert len(result["steps"]) == 2
    partial = {
        **result,
        "steps": result["steps"][:1],
        "removed": [],
        "remaining": ["A.self", "A.pool", "B.pool", "B.view"],
    }
    with pytest.raises(RosterError, match="Better restricted endpoint"):
        audit_path(start, partial, CATALOG, "boards", label)


def test_exploratory_captures_require_the_correct_schedule_arm_and_account():
    _, cards = load_design()
    cases, _ = scenarios(cards)
    raw = strict_json(CAPTURES[0])
    for bad in ({"roles": {"E": "sales", "R": "boards"}}, {"schedule_sha256": "0" * 64}):
        with pytest.raises(RosterError):
            unpack({**raw, **bad}, cases)
    capture = unpack(raw, cases)
    first, second = capture["observed"][:2]
    first["accounts"] = second["accounts"]
    with pytest.raises(ValueError, match="Different subject"):
        verify(capture, cases)


def test_separate_experiment_keeps_all_cases_open_and_does_not_count_repeats_as_people():
    rows, cards = load_design()
    report = verify_relief(rows, cards)
    assert report == strict_json(REPORT)
    assert report["exploratory"] and report["cases"] == report["open_after"] == 12
    assert report["before"] == 35
    assert [(x["accounts_per_system"], x["checkpoints"]) for x in report["measurements"]] == [
        (24, 41)
    ] * 2
    for mode, dropped, edits in (("boards", 8, 8), ("sales", 10, 9)):
        assert report["options"][mode] == {
            "benefits": 7,
            "changes": edits,
            "removed": dropped,
            "remaining": 35 - dropped,
            "unmet": 3,
            "lost_required_or_optional": 0,
            "cleared_conflicts": 1,
        }
