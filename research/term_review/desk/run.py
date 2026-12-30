"""Generate an offline, single-file review queue. No connection to a live directory."""

import argparse
import base64
import hashlib
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.term_intake import read_roster, strict_json
from accessrisk.term_queue import build_queue
from accessrisk.term_review import MAX_BYTES, RosterError, check, identifier
from research.term_review.observations import HERE as TERM
from research.term_review.observations import ROSTER, model

HERE = Path(__file__).resolve().parent
WEB = ROOT / "web/queue.html"


def handoffs(folder, prior):
    """Only intake one regular, bounded file per pending employee. Do not infer missing trails."""
    check(folder.is_dir() and not folder.is_symlink(), "Expected a handoff directory")
    result = {}
    remaining = MAX_BYTES
    for path in folder.iterdir():
        if path.name == ".DS_Store" or path == prior or path.is_dir() and not path.is_symlink():
            continue
        check(
            path.suffix == ".json" and path.is_file() and not path.is_symlink(),
            "Unexpected handoff file",
        )
        key = identifier(path.stem)
        remaining -= path.stat().st_size
        check(remaining >= 0 and len(result) < 100, "Too many or too large handoff files")
        result[key] = strict_json(path)
    return result


def project(fresh, prior=None, folder=None):
    check((prior is None) == (folder is None), "Supply both previous inventory and handoff folder")
    if prior is None:
        return build_queue(read_roster(fresh), model())
    return build_queue(
        read_roster(fresh), model(), approved=read_roster(prior), proofs=handoffs(folder, prior)
    )


def reference():
    data = project(TERM / "exports", TERM / "handoffs/approved.json", TERM / "handoffs")
    check(
        project(ROSTER, TERM / "handoffs/approved.json", TERM / "handoffs") == data,
        "The controlled file exports disagree with the reference roster",
    )
    check(
        data["summary"]
        == {
            "people": 14,
            "known": 13,
            "extra": 7,
            "pending_extra": 5,
            "missing": 0,
            "by_status": {
                "resume": 1,
                "renew": 2,
                "submit": 1,
                "hold": 1,
                "manual": 1,
                "match": 8,
                "closed": 0,
            },
        },
        "Unexpected reference counts",
    )
    # Only the repository's synthetic roster contributes display titles. Locally supplied
    # titles are omitted from both the private HTML and its machine-readable counterpart.
    labels = {person["id"]: person["title"] for person in read_roster(ROSTER)["people"]}
    for row in data["rows"]:
        row["cue"] = labels[row["id"]]
    data["demo"] = True
    return data


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def embedded(data):
    # The JSON is inert data even if a department label contains an HTML closing tag.
    return (
        encode(data)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def render(data):
    template = (HERE / "template.html").read_text(encoding="utf-8")
    # Only synthetic pages link to anything, including the inlined application icon.
    icon = ""
    if data["demo"]:
        svg = (WEB.parent / "access-risk.svg").read_text(encoding="utf-8").strip()
        icon = f'  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,{quote(svg, safe="")}">\n'
    template = template.replace("__QUEUE_FAVICON__", icon)
    template = template.replace("__QUEUE_IMG__", "img-src data:; " if icon else "")
    for label in ("CSS", "JS"):
        body = (HERE / ("queue." + label.lower())).read_text(encoding="utf-8")
        digest = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode("ascii")
        for mark, value in (
            (f"__QUEUE_{label}_SHA256__", digest),
            (f"/*QUEUE_{label}*/", body),
        ):
            check(template.count(mark) == 1, "Check the HTML build template")
            template = template.replace(mark, value)
    check(template.count("__QUEUE_JSON__") == 1, "Missing queue data slot")
    return template.replace("__QUEUE_JSON__", embedded(data))


def write(data, path):
    check(not data["demo"], "Cannot export a built-in demonstration as a private report")
    check(not path.is_symlink(), "No symbolic link outputs")
    dest = path.resolve()
    check(
        not dest.is_relative_to(ROOT) or dest.is_relative_to(ROOT / "private"),
        "Inside this checkout use private/ for reports",
    )
    check(dest.suffix.lower() in {".json", ".html"}, "Choose an HTML or JSON file")
    body = render(data) if dest.suffix.lower() == ".html" else encode(data) + "\n"
    raw = body.encode()
    check(len(raw) <= MAX_BYTES, "Output exceeds 3 MiB")
    with os.fdopen(os.open(dest, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600), "wb") as f:
        f.write(raw)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    kind = parser.add_mutually_exclusive_group(required=True)
    kind.add_argument("--check", action="store_true", help="Validate the bundled public report")
    kind.add_argument("--build", action="store_true", help="Rebuild only from synthetic fixtures")
    kind.add_argument("--input", type=Path, help="Current controlled CSV folder or roster JSON")
    parser.add_argument("--approved", type=Path, help="Original roster of pending changes only")
    parser.add_argument("--handoffs", type=Path, help="Folder of ID.json handoff records")
    parser.add_argument("--output", type=Path, help="New private .html or .json output")
    args = parser.parse_args()
    if args.input is not None:
        if not args.output or bool(args.approved) != bool(args.handoffs):
            parser.error("Require --output. Use --approved and --handoffs together.")
        data = project(args.input, args.approved, args.handoffs)
        write(data, args.output)
        print("Local review written. No permissions were changed.")
        return
    if args.approved or args.handoffs or args.output:
        parser.error("The demonstration cannot use private inputs or outputs.")
    data = reference()
    body = render(data).encode()
    if args.build:
        check(not WEB.is_symlink(), "Refusing a symbolic link")
        WEB.write_bytes(body)
    else:
        check(WEB.read_bytes() == body, "Stale review queue")
    print(encode(data["summary"]))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, OSError, RecursionError, OverflowError) as err:
        if isinstance(err, FileExistsError):
            print("Choose a new output file", file=sys.stderr)
        elif isinstance(err, RosterError):
            print(err, file=sys.stderr)
        else:
            print(
                "Cannot build queue. Check the local paths, input format and permissions.",
                file=sys.stderr,
            )
        sys.exit(2)
