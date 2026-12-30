"""Keep the public simulation and later offline submissions on separate paths."""

from pathlib import Path

from accessrisk.business_panel import read_answers
from accessrisk.term_intake import strict_json
from accessrisk.term_review import check, keys
from research.blind_review.design import (
    HERE,
    LOCK,
    PANELS,
    ROOT,
    digest,
    export_json,
    ordered_cases,
    packet,
)

BALLOTS = HERE / "panel"
SEAL = BALLOTS / "record.json"
SCORER = ROOT / "src/accessrisk/business_panel.py"
FROZEN = "aad8ec2794195858f997ef1047d96bcb5b078e28"
SCORE_REV = "1199af576bc6fb449c3f549e04a9299b1ebdd6cf"
FORM = "accessrisk.ballot.v1"


def ordered_ids(rows, seat):
    return [r["id"] for r in ordered_cases(rows, seat)]


def record(rows, folder):
    """Bind each unedited submission to its packet, order and scoring rule."""
    ballots = {}
    for seat in PANELS:
        filename = folder / (seat + ".json")
        answers = strict_json(filename)
        ids = ordered_ids(rows, seat)
        check(list(read_answers(answers, ids)) == ids, "Unexpected ballot order")
        ballots[seat] = {
            "answers_sha256": digest(filename.read_bytes()),
            "packet_sha256": digest(packet(rows, seat)),
            "count": len(ids),
        }
    return {
        "schema": "accessrisk.simulated-panel.v1",
        "proposal_commit": FROZEN,
        "lock_sha256": digest(LOCK.read_bytes()),
        "scorer_commit": SCORE_REV,
        "score_sha256": digest(SCORER.read_bytes()),
        "design": "Two separate contexts of the same model family, simulated business review",
        "ballots": ballots,
    }


def original(rows):
    check(SEAL.read_bytes() == export_json(record(rows, BALLOTS)), "Changed panel or scorer")
    return [strict_json(BALLOTS / (seat + ".json")) for seat in PANELS]


def local_sheet(rows, seat, file):
    """Accept only the final export of the designated form. No private free text is reported."""
    check(seat in PANELS, "Unknown seat")
    check(type(file) is not str and isinstance(file, Path), "Expected a local file")
    payload = strict_json(file)
    keys(payload, "schema seat packet_sha256 answers")
    check(
        payload["schema"] == FORM
        and payload["seat"] == seat
        and payload["packet_sha256"] == digest(packet(rows, seat)),
        "Wrong sheet, packet version or unfinished draft",
    )
    ids = ordered_ids(rows, seat)
    check(list(read_answers(payload["answers"], ids)) == ids, "Unexpected answer order")
    return payload["answers"]


def require_private(path):
    """Do not place ballots or user results in the public source tree."""
    target = path.resolve()
    check(
        not path.is_symlink()
        and (not target.is_relative_to(ROOT) or target.is_relative_to(ROOT / "private")),
        "Use a private output directory outside the checkout or under private/",
    )
    check(not path.exists(), "Use a fresh path to preserve earlier reviews")
