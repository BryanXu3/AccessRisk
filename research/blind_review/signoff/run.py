"""Check the four signing desks or prepare fresh, separate packets for a replication."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.term_review import check, identifier
from research.blind_review.design import digest, export_json, strict_json
from research.blind_review.panel import require_private
from research.blind_review.signoff.packets import DESIGN, HOME, SEATS, checked
from research.blind_review.signoff.scoring import score, votes

LOCKED = "516b92302600758ac1daccbabe9d05ff64a9637c"
SEAL = HOME / "ballots.json"
PUBLISHED = HOME / "comparison.json"
SUBMISSIONS = HOME / "submissions"


def load_files(files, layout, *, archived=False):
    check(len(files) == len(SEATS), "Submit all four packets in K, L, M, N order")
    ballots = {}
    binding = {}
    for s, file in zip(SEATS, files, strict=True):
        raw = file.read_bytes() if archived else None
        ballot = strict_json(file)
        if archived:
            check(file.read_bytes() == raw, "Submission changed while reading")
        votes(layout["seats"][s], ballot)
        ballots[s] = ballot
        if archived:
            binding[s] = {"packet": layout["packets"][s], "ballot": digest(raw)}
    return ballots, binding


def seal(layout):
    ballots, binding = load_files(
        [SUBMISSIONS / (s + ".json") for s in SEATS], layout, archived=True
    )
    return ballots, {
        "schema": "accessrisk.signoff-seal.v1",
        "collection": "Separate simulated reviewer contexts from the same model family",
        "design_commit": LOCKED,
        "design_sha256": digest(DESIGN.read_bytes()),
        "assignments": binding,
    }


def report():
    cases, design, _ = checked()
    answers, record = seal(design)
    check(SEAL.read_bytes() == export_json(record), "Ballot manifest changed")
    return score(cases, design["seats"], answers)


def verified():
    result = report()
    check(PUBLISHED.read_bytes() == export_json(result), "Comparison has changed")
    return result


def main():
    from research.blind_review.run import fresh, write_packet

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--case", help="Print an original proposal and four decisions")
    mode.add_argument(
        "--prepare", type=Path, metavar="NEW_DIR", help="Make four independent Markdown packets"
    )
    mode.add_argument("--compare", type=Path, nargs=4, metavar=("K", "L", "M", "N"))
    parser.add_argument("--out", type=Path, help="New private result file for --compare")
    args = parser.parse_args()
    if bool(args.compare) != bool(args.out):
        parser.error("--out belongs to --compare")
    if args.prepare or args.compare:
        cases, layout, forms = checked()
        if args.prepare:
            write_packet(args.prepare, {s + ".md": raw for s, raw in forms.items()})
            print("Give one file per desk. Retain the mapping privately.")
            return
        require_private(args.out)
        answers, _ = load_files(args.compare, layout)
        result = score(cases, layout["seats"], answers)
        result["study"] = "Unverified local submissions on the published synthetic proposals"
        for item in result["cases"].values():
            for v in item["votes"].values():
                del v["reason"]
        fresh(args.out, export_json(result))
        print("Wrote the separate comparison without reviewer prose.")
        return
    result = verified()
    if args.case:
        key = identifier(args.case)
        check(key in result["cases"], "No proposal at this desk")
        row, card = checked()[0][key]
        print(
            export_json(
                {
                    "id": key,
                    "before": card["before"]["rights"],
                    "steps": card["export"]["steps"],
                    "receipts": row["receipts"],
                    **result["cases"][key],
                }
            ).decode(),
            end="",
        )
        return
    for pair, report_data in result["replications"].items():
        for arm in ("snapshot", "supplemented"):
            r = report_data["all"][arm]
            print(
                pair,
                arm,
                "unsafe signed",
                len(r["signed_unsafe"]),
                "/",
                r["unsafe"],
                "eligible delayed",
                len(r["delayed"]),
                "/",
                r["eligible"],
                "exact",
                r["exact"],
                "/",
                r["total"],
            )


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError) as exc:
        sys.exit(f"Cannot complete review: {exc}")
