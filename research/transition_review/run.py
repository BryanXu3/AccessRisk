"""Prepare a local staff review, a blind evidence sheet, or a dated reconciliation."""

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from research.role_transition.build_web import summarize
from research.transition_review.office import (
    ACTIONS,
    SHEETS,
    as_csv,
    issue,
    review,
    sample,
    worklist,
    write_new,
)
from research.transition_review.receipt import blank, reconcile


def private_view(bundle, web):
    """Only trusted checkout assets execute. The report is escaped data, never JS."""
    payload = json.dumps(
        bundle, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).replace("<", r"\u003c")
    styles = (web / "governance-transition.css").read_text()
    script = (web / "governance-transition.js").read_text()
    if "</script" in script.lower() or "</style" in styles.lower():
        raise ValueError("Unexpected closing tag in static assets")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<title>调岗与兼岗复核 · AccessRisk</title>
<style>{styles}</style></head><body class="tr-offline">
<header class="tr-top"><b>AccessRisk</b><span>调岗与兼岗复核</span><span>本机报告 · 只读</span></header>
<main id="work"><p>此报告只在本机运行。请在浏览器中启用 JavaScript。</p></main>
<script type="application/json" id="tr-bundle">{payload}</script>
<script>{script}</script>
<script>
const root=document.getElementById("work");
function show() {{
  try {{
    window.renderTransition(root, JSON.parse(document.getElementById("tr-bundle").textContent),
      location.hash.replace(/^#transition\\/?/, ""), value=>history.replaceState(null,"",value));
  }} catch {{root.textContent="报告无法读取，请核对文件版本，重新生成本地报告。";}}
}}
window.addEventListener("hashchange",show);show();
</script></body></html>
"""


def render(bundle, web=ROOT / "web"):
    return {
        "report.json": json.dumps(bundle, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        "worklist.csv": as_csv(ACTIONS, worklist(bundle)),
        "review.html": private_view(bundle, web),
    }


def parser():
    ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = ap.add_subparsers(dest="cmd", required=True)
    for name, help_text in (
        ("example", "create synthetic inputs in a new directory"),
        ("review", "recompute and write a local, self-contained review"),
        ("sheet", "create a blank evidence form for one subject on one day"),
        ("check", "compare an independently completed form with the recomputed plan"),
    ):
        cmd = commands.add_parser(name, help=help_text, allow_abbrev=False)
        if name != "example":
            cmd.add_argument("directory", type=Path)
        if name in ("sheet", "check"):
            cmd.add_argument("--subject", required=True)
            cmd.add_argument("--on", required=True)
        if name == "check":
            cmd.add_argument("--evidence", required=True, type=Path)
            cmd.add_argument("--out", type=Path, help="save an individual offline report")
        else:
            cmd.add_argument("--out", type=Path, required=True)
    cmd = commands.add_parser(
        "manifest",
        help="create review.json at export using independent row counts",
        allow_abbrev=False,
    )
    cmd.add_argument("directory", type=Path)
    cmd.add_argument("--as-of", required=True)
    for name in SHEETS:
        cmd.add_argument("--" + name, required=True, type=int)
    return ap


def main():
    args = parser().parse_args()
    try:
        if args.cmd == "example":
            write_new(args.out, sample())
            print("Synthetic inputs prepared. Dates use exclusive end boundaries.")
            return 0
        if args.cmd == "manifest":
            issue(args.directory, args.as_of, {name: getattr(args, name) for name in SHEETS})
            print("Export manifest created. Keep it with the approved snapshot.")
            return 0
        bundle = review(args.directory)
        if args.cmd == "review":
            write_new(args.out, render(bundle))
            summary = bundle["summary"]
            print(
                json.dumps(
                    {k: summary[k] for k in ("cases", "optimal", "infeasible", "unknown", "limit")}
                )
            )
            return 0
        if args.cmd == "sheet":
            write_new(args.out, {"observations.csv": blank(bundle, args.subject, args.on)})
            print(
                "Blank sheet prepared. Record independent observations; do not assume absent rows are denied."
            )
            return 0
        result = reconcile(bundle, args.subject, args.on, args.evidence)
        text = json.dumps(result, ensure_ascii=False, indent=2)
        if args.out:
            rows = [case for case in bundle["cases"] if case["subject"] == args.subject]
            view = bundle | {"cases": rows, "summary": summarize(rows), "readback": result}
            write_new(
                args.out,
                {"result.json": text + "\n", "review.html": private_view(view, ROOT / "web")},
            )
        print(text)
        return {"matched": 0, "drift": 1, "incomplete": 3}[result["verdict"]]
    except FileExistsError:
        print("Destination already exists. Use a new output directory.", file=sys.stderr)
    except (OSError, UnicodeError, csv.Error, RecursionError, TypeError, KeyError, OverflowError):
        print(
            "Cannot read input or create local report. Check the documented schema and file access.",
            file=sys.stderr,
        )
    except ValueError as error:
        print(f"Review rejected: {error}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
