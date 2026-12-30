"""Test two business references against the same four signing desks and 25 proposals."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.business_panel import read_answers, same_choice, score_path
from accessrisk.term_review import check
from research.blind_review.assessment import RAW
from research.blind_review.design import (
    HERE,
    LOCK,
    PANELS,
    RUBRIC,
    digest,
    export_json,
    load_design,
    strict_json,
)
from research.blind_review.panel import SCORER, local_sheet, require_private
from research.blind_review.signoff.packets import (
    ARMS,
    DESIGN,
    HOME,
    PAIRS,
    SEATS,
    assignment,
    form,
    selected,
)
from research.blind_review.signoff.scoring import votes

SCHEMA = "accessrisk.joint-review.v1"
ASSIGNMENT_SHA256 = "a3d0385698f0a43f4ae6f2a31e7325fb374bcf3510b74b368359fb3e03e4890b"
SCORER_SHA256 = "e8213d183a0e924b4d0e62d9f2dca96a368a763e473734f87130b08204cb2cb0"


def design_inputs():
    """Use only frozen design files and measured paths. No previous judgments are needed."""
    layout = strict_json(DESIGN)
    raw = DESIGN.read_bytes()
    check(raw == export_json(layout) and digest(raw) == ASSIGNMENT_SHA256, "Assignment changed")
    check(digest(SCORER.read_bytes()) == SCORER_SHA256, "Business scorer changed")
    # packets.checked() additionally reads the earlier panel record and results.
    sources = (HOME / name for name in ("PROTOCOL.md", "GUIDE.md", "packets.py", "scoring.py"))
    for file in (*sources, LOCK, RUBRIC, *RAW):
        expected = layout["sources"][file.relative_to(HERE).as_posix()]
        check(digest(file.read_bytes()) == expected, "Evidence or signing rules changed")
    rows, _ = load_design()
    cases = selected()
    seats = assignment(cases)
    packets = {s: digest(form(cases, desk)) for s, desk in seats.items()}
    check(seats == layout["seats"] and packets == layout["packets"], "Different signing packets")
    return rows, cases, seats


def input_paths(files):
    """Keep local imports separate from the published study, including through aliases."""
    check(len(files) == len(PANELS) + len(SEATS), "Provide six submissions")
    check(not any(p.is_symlink() for p in files), "Use ordinary ballot files")
    paths = tuple(p.resolve(strict=True) for p in files)
    check(all(p.is_file() and not p.is_relative_to(HERE) for p in paths), "Use local ballots")
    check(len({(s.st_dev, s.st_ino) for s in map(Path.stat, paths)}) == len(paths), "Repeated file")
    return paths


def _target(card, label):
    path = score_path(card["before"]["rights"], card["export"], label)
    if path["verdict"] != "assess":
        return "hold"
    return "sign" if path["resolved"] else "return"


def _proposal(uid, row, card, labels, ballots):
    # Allowlist all released vote fields. A single veto in either pair stops that arm.
    decisions = {s: {key: ballots[s][uid][key] for key in ("arm", "decision")} for s in SEATS}
    for pair in PAIRS:
        check({decisions[s]["arm"] for s in pair} == set(ARMS), "Unpaired signing decision")
    return {
        "targets": {s: _target(card, labels[s][uid]) for s in PANELS},
        "approved": {
            arm: all(v["decision"] == "sign" for v in decisions.values() if v["arm"] == arm)
            for arm in ARMS
        },
        "votes": decisions,
        "receipts": len(row["receipts"]),
        "changed": bool(card["export"]["steps"]),
    }


def _reviewer(cases, seat):
    acceptable = {uid for uid, case in cases.items() if case["targets"][seat] == "sign"}
    report = {}
    correct = {}
    for arm in ARMS:
        approved = {uid for uid, case in cases.items() if case["approved"][arm]}
        correct[arm] = cases.keys() - (approved ^ acceptable)
        report[arm] = {
            "unsafe": len(cases) - len(acceptable),
            "unsafe_approved": sorted(approved - acceptable),
            "acceptable": len(acceptable),
            "acceptable_blocked": sorted(acceptable - approved),
            "correct": len(correct[arm]),
        }
    before, after = (correct[arm] for arm in ARMS)
    gains = {uid: int(uid in after) - int(uid in before) for uid in cases}
    report["gain"] = sum(gains.values())
    # A flip can hurt only on a +1 case, where the same new label applies to both arms.
    wins = len(after - before)
    report["worst_gain"] = [report["gain"] - 2 * min(k, wins) for k in range(len(cases) + 1)]
    return report, gains


def sensitivity(cases):
    """Return two scorecards and sharp bounds for a per-person choice of reference.

    Cases are keyed by subject. Each gives the two three-way business targets
    and the two binary approval outcomes under the same signature rule.
    """
    reviewers, gains = {}, {}
    for seat in PANELS:
        reviewers[seat], gains[seat] = _reviewer(cases, seat)
    bounds = {
        name: sum(extreme(gains["A"][uid], gains["B"][uid]) for uid in cases)
        for name, extreme in (("min", min), ("max", max))
    }
    return reviewers, bounds


def _score(rows, proposals, seats, sheets, submissions, source):
    ids = [r["id"] for r in rows]
    labels = {s: read_answers(sheets[s], ids) for s in PANELS}
    ballots = {s: votes(seats[s], submissions[s]) for s in SEATS}
    cases = {
        uid: _proposal(uid, row, card, labels, ballots)
        for uid, (row, card) in sorted(proposals.items())
    }
    disputes = sorted(uid for uid in ids if not same_choice(labels["A"][uid], labels["B"][uid]))
    targets = {uid: case["targets"] for uid, case in cases.items()}
    reviewers, bounds = sensitivity(cases)
    return {
        "schema": SCHEMA,
        "source": source,
        "subjects": len(ids),
        "proposals": len(cases),
        "excluded": sorted(set(ids) - cases.keys()),
        "disagreements": {
            "all_scope": disputes,
            "proposal_scope": [uid for uid in disputes if uid in cases],
            "target": [uid for uid, t in targets.items() if t["A"] != t["B"]],
            "boundary": [
                uid for uid, t in targets.items() if (t["A"] == "sign") != (t["B"] == "sign")
            ],
        },
        "reviewers": reviewers,
        "gain_bounds": bounds,
        "cases": cases,
    }


def compare(files):
    """Evaluate only the six supplied submissions in A, B, K, L, M, N order."""
    a, b, *signers = input_paths(files)
    rows, cases, seats = design_inputs()
    sheets = {s: local_sheet(rows, s, p) for s, p in zip(PANELS, (a, b), strict=True)}
    ballots = {s: strict_json(p) for s, p in zip(SEATS, signers, strict=True)}
    return _score(rows, cases, seats, sheets, ballots, "local")


def simulation():
    """Replay the sealed submissions only on the separate demonstration path."""
    from research.blind_review.panel import original
    from research.blind_review.signoff.run import SEAL, seal

    rows, cases, seats = design_inputs()
    sheets = dict(zip(PANELS, original(rows), strict=True))
    ballots, record = seal(strict_json(DESIGN))
    check(SEAL.read_bytes() == export_json(record), "Archived signing submissions changed")
    return _score(rows, cases, seats, sheets, ballots, "simulation")


def _check_simulation():
    data = simulation()
    bounds = data["gain_bounds"]
    check(not any(data["disagreements"].values()), "Unexpected simulated disagreement")
    check(bounds == {"min": 5, "max": 5}, "Unexpected simulation range")
    for r in data["reviewers"].values():
        check(r["worst_gain"][:4] == [5, 3, 1, -1], "Unexpected simulated sensitivity")
    print(
        f"Simulated A and B on {data['proposals']} fixed proposals. "
        f"Paired gain range [{bounds['min']:+}, {bounds['max']:+}]."
    )
    print("Worst gain with up to 0, 1, 2, 3 binary reference flips for either reviewer")
    print("  ".join(f"{n:+}" for n in data["reviewers"]["A"]["worst_gain"][:4]))


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse can otherwise echo a file name from an invalid invocation.
        raise SystemExit("Use --check or --compare A B K L M N --out NEW.json.")


def main():
    parser = _Parser(prog="joint.py", description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Verify the published simulation")
    mode.add_argument("--compare", action="append", type=Path, nargs=6, metavar=(*PANELS, *SEATS))
    parser.add_argument("--out", action="append", type=Path, help="New private comparison file")
    args = parser.parse_args()
    if args.check and not args.out:
        return _check_simulation()
    if len(args.compare or []) != 1 or len(args.out or []) != 1:
        parser.error("Expected one set of ballots and one destination")

    from research.blind_review.run import fresh

    destination = args.out[0]
    require_private(destination)
    fresh(destination, export_json(compare(args.compare[0])))
    print("Wrote a separate local comparison. Reviewer identities and independence are unverified.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, IndexError, ArithmeticError):
        sys.exit(
            "Comparison stopped. Check the study files, final ballots and new output location."
        )
