"""Check the sealed study, print one case or run a separate local review."""

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.business_panel import compare
from accessrisk.receipt_review import review_batch
from accessrisk.residual_review import triage
from accessrisk.term_review import RosterError, check, identifier
from research.blind_review.assessment import (
    RESULT,
    check_replay,
    run_data,
    summary,
)
from research.blind_review.audit_relief import REPORT, verify_relief
from research.blind_review.design import (
    BOOK,
    DAY,
    MANIFEST,
    PANELS,
    digest,
    export_json,
    load_design,
    model,
    strict_json,
)
from research.blind_review.panel import local_sheet, require_private
from research.blind_review.relief import scenarios, unpack
from research.blind_review.web_data import WEB, build


def fresh(path, raw):
    require_private(path)
    handle = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
    with os.fdopen(handle, "wb") as out:
        out.write(raw)


def write_packet(directory, files):
    require_private(directory)
    directory.mkdir(mode=0o700)
    for name, content in files.items():
        fresh(directory / name, content)


def forms(directory):
    from research.blind_review.form import render

    rows, _ = load_design()
    files = {"review-" + seat + ".html": render(rows, seat) for seat in PANELS}
    write_packet(directory, files)
    print("Created two separate business-only forms. Give each reviewer their own file.")


def field_panel(paths, destination, html=None):
    require_private(destination)
    if html is not None:
        require_private(html)
        check(html.resolve() != destination.resolve(), "Use different output files")
        check(html.suffix.lower() == ".html", "Use an .html report filename")
        check(html.parent.is_dir(), "Create the report folder first")
    rows, cards = load_design()
    answers = [local_sheet(rows, seat, path) for seat, path in zip(PANELS, paths, strict=True)]
    data = {
        "schema": "accessrisk.offline-comparison.v1",
        "source": "unverified local submissions, not part of the public simulation",
        "submissions": [digest(path.read_bytes()) for path in paths],
        **compare(cards, *answers),
    }
    report = None
    if html is not None:
        from research.blind_review.organizer import render

        report = render(rows, cards, *answers)
    fresh(destination, export_json(data))
    if html is not None:
        fresh(html, report)
    print("Wrote a separate comparison without reviewer text. Public results unchanged.")


def new_batch(paths, as_of, destination):
    roster, inventory = (strict_json(p) for p in paths)
    catalog = model()
    decisions = review_batch(roster, inventory, catalog, as_of=as_of)
    data = {
        "schema": "accessrisk.receipt-proposals.v1",
        "as_of": as_of,
        "mode": "offline proposal only",
        "review": decisions,
        "open_reductions": triage(decisions, catalog),
    }
    fresh(destination, export_json(data))
    print(f"Prepared {len(decisions)} offline comparisons. No service was contacted.")


def checked():
    rows, cards, captures, checks = run_data()
    result = summary(rows, cards, captures, checks)
    post = verify_relief(rows, cards)
    check(export_json(result) == RESULT.read_bytes(), "Primary report changed")
    check(export_json(post) == REPORT.read_bytes(), "Exploratory report changed")
    payload = build(rows, cards, captures, result, post)
    return cards, result, post, payload


def cli():
    command = argparse.ArgumentParser(description=__doc__)
    mode = command.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Verify both studies and web payload")
    mode.add_argument(
        "--build-web", action="store_true", help="Refresh only the bundled synthetic data"
    )
    mode.add_argument("--case", help="Print one archived comparison with ordinary-user evidence")
    mode.add_argument(
        "--prepare", type=Path, metavar="NEW_DIR", help="Export separate offline A/B forms"
    )
    mode.add_argument(
        "--panel", nargs=2, type=Path, metavar=("A", "B"), help="Compare two completed forms"
    )
    mode.add_argument(
        "--example", type=Path, metavar="NEW_DIR", help="Copy the demonstration intake"
    )
    mode.add_argument(
        "--review", nargs=2, type=Path, metavar=("BOOK", "MANIFEST"), help="Plan a separate intake"
    )
    mode.add_argument("--compare", type=Path, help="Verify a fresh native run")
    mode.add_argument("--compare-relief", type=Path, help="Verify a fresh exploratory run")
    command.add_argument("--html", type=Path, help="Optional private comparison for --panel")
    command.add_argument("--out", type=Path, help="New private JSON output")
    command.add_argument("--as-of", help="Date bound to a new intake")
    args = command.parse_args()
    if args.html is not None and not args.panel:
        command.error("Use --html only with --panel")
    if (args.out is not None) != bool(args.panel or args.review):
        command.error("Use --out only and always with --panel or --review")
    if (args.as_of is not None) != bool(args.review):
        command.error("--review requires --as-of and other commands do not accept it")
    if args.prepare:
        return forms(args.prepare)
    if args.panel:
        return field_panel(args.panel, args.out, args.html)
    if args.review:
        return new_batch(args.review, args.as_of, args.out)
    if args.example:
        load_design()
        write_packet(args.example, {p.name: p.read_bytes() for p in (BOOK, MANIFEST)})
        print("Created a synthetic intake for", DAY)
        return

    cards, r, post, payload = checked()
    if args.build_web:
        WEB.write_bytes(payload)
        print("Refreshed", WEB.name, digest(payload))
        return
    check(WEB.read_bytes() == payload, "Rendered evidence differs")
    if args.compare or args.compare_relief:
        target = r if args.compare else post
        incoming = strict_json(args.compare or args.compare_relief)
        if args.compare_relief:
            cards, _ = scenarios(cards)
            incoming = unpack(incoming, cards)
        observed = check_replay(incoming, cards, target["measurements"][0]["readback_sha256"])
        print(export_json(observed).decode(), end="")
        return
    if args.case is not None:
        uid = identifier(args.case)
        data = json.loads(
            payload.decode().removeprefix("window.BLIND_REVIEW = ").removesuffix(";\n")
        )
        entry = next((row for row in data["cases"] if row["id"] == uid), None)
        check(entry is not None, "No such subject")
        print(export_json(entry).decode(), end="")
        return
    agree = r["agreement"]
    print("Simulated panel", agree["exact"], "/", agree["cases"], "complete agreements")
    for name in ("export", "receipts"):
        p = r["common"]["policies"][name]
        print(
            name,
            p["people"]["resolved"],
            "/",
            p["assessed"],
            "safe resolutions,",
            p["pairs"]["pending_excess"],
            "residual person-right pairs",
        )
    print(
        "Verified two fresh runs per study,",
        r["measurements"][0]["checkpoints"],
        "primary and",
        post["measurements"][0]["checkpoints"],
        "exploratory checkpoints each",
    )
    print("All", post["open_after"], "exploratory cases remain open")


if __name__ == "__main__":
    try:
        cli()
    except (OSError, RosterError, ValueError, RuntimeError) as exc:
        raise SystemExit("Stopped. " + str(exc)) from None
