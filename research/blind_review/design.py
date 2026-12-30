"""Freeze a business-only packet and a separate prediction file before collecting labels."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.receipt_review import TASKS, receipt_index, review_batch
from accessrisk.term_intake import strict_json
from accessrisk.term_review import check
from research.term_review.observations import model

DAY = "2027-03-31"
BOOK = HERE / "book.json"
MANIFEST = HERE / "receipts.json"
LOCK = HERE / "lock.json"
RUBRIC = HERE / "RUBRIC.md"
PANELS = ("A", "B")
POLICIES = ("keep", "idle30", "idle90", "idle180", "export", "receipts")
ARMS = ("export", "receipts")
ORDER = {"A": "华东", "B": "华南"}
APPROVAL = {"approved": "已批准", "pending": "待审批", "declined": "已拒绝"}
KIND = {
    "cancel": "撤回",
    "add": "加单",
    "renew": "续期",
    "identity": "账号归属争议",
    "conflict": "签核冲突",
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(data):
    return (
        json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        + "\n"
    ).encode()


def export_json(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def ticket_text(t):
    return f"{t['id']} · {ORDER[t['area']]}{TASKS[t['task']][0]} · {t['start']} 至 {t['end']} · {APPROVAL[t['state']]}"


def note_text(n):
    kind = n["kind"]
    body = n.get("ticket", "")
    if kind == "renew":
        body += " 新截止 " + n["end"]
    elif kind == "add":
        body = ticket_text(n["entry"])
    return " · ".join(
        x
        for x in [n["id"], KIND[kind], body, "已签署" if n["signed"] else "未签署", n["note"]]
        if x
    )


def work_order(r):
    """Allowlist the facts the business desk is entitled to use."""
    return {
        **{k: r[k] for k in ("id", "department", "job", "memo", "confirmed_on", "complete")},
        "joint_finance": r["odoo"][1] != "none",
        "tickets": [ticket_text(t) for t in r["tickets"]],
        "receipts": [note_text(n) for n in r["receipts"]],
    }


def ordered_cases(rows, panel):
    check(panel in PANELS, "Unknown packet")
    return sorted(rows, key=lambda r: digest((panel + "/" + r["id"]).encode()))


def packet(rows, panel):
    header = RUBRIC.read_text(encoding="utf-8").strip() + "\n\n## 待审资料\n"
    pieces = [header]
    for row in ordered_cases(rows, panel):
        item = work_order(row)
        pieces.append(f"\n### {item['id']} / {item['department']} / {item['job']}\n")
        pieces.append(
            "清单签章 "
            + item["confirmed_on"]
            + "，"
            + ("完整" if item["complete"] else "资料不完整")
            + "，"
            + ("另有财务职责" if item["joint_finance"] else "无财务兼岗")
            + "。\n"
        )
        pieces.append(item["memo"] + "\n")
        pieces.extend("- 工单 " + s + "\n" for s in item["tickets"])
        pieces.extend("- 回执 " + s + "\n" for s in item["receipts"])
    return "".join(pieces).encode()


def controls(row, before):
    """Dormancy is a per-application counterfactual. It does not attempt to grant missing work."""
    gated = row["confirmed_on"] != DAY or not row["complete"] or row["odoo"][1] != "none"
    out = {"keep": {"status": "noop", "steps": []}}
    for limit in (30, 90, 180):
        apps = [
            name
            for name in ("odoo", "grafana")
            if row["last"][name] is not None and row["last"][name] >= limit
        ]
        result = {"status": "hold" if gated else "noop", "steps": []}
        if not gated and apps:
            rights = list(before["rights"])
            for name in apps:
                only_boards = name == "odoo"
                smaller = [k for k in rights if k.endswith((".view", ".edit")) == only_boards]
                if smaller != rights:
                    result["steps"].append({"system": name, "rights": smaller})
                    result["status"] = "disable"
                    rights = smaller
        out["idle" + str(limit)] = result
    return out


def projections(rows, inventory, calibration):
    check(receipt_index(rows, DAY) == inventory, "Fixture control mismatch")
    results = review_batch(rows, inventory, calibration, as_of=DAY)
    cards = []
    for row, pair in zip(rows, results, strict=True):
        check(row["id"] == pair["id"], "Subject binding")
        drop = []
        for n, receipt in enumerate(row["receipts"]):
            # Omit just one record. Keep the owner-side manifest intact in the guarded arm.
            uid = row["id"]
            omitted = [{**row, "receipts": row["receipts"][:n] + row["receipts"][n + 1 :]}]
            control = {**inventory, "subjects": {uid: inventory["subjects"][uid]}}
            blocked = review_batch(omitted, control, calibration, as_of=DAY)[0]["receipts"]
            shared = review_batch(omitted, receipt_index(omitted, DAY), calibration, as_of=DAY)[0][
                "receipts"
            ]
            check(blocked["status"] == "hold" and not blocked["steps"], "Omission not held")
            drop.append({"id": receipt["id"], "guarded": blocked, "silent": shared})
        cards.append({**pair, **controls(row, pair["before"]), "omissions": drop})
    return cards


def freeze_record(rows, inventory, cards):
    check(len(rows) == 48 and len({r["id"] for r in rows}) == 48, "Expected 48 synthetic subjects")
    check(receipt_index(rows, DAY) == inventory, "Input manifest changed")
    check(len(cards) == len(rows), "Wrong number of recommendations")
    return {
        "schema": "accessrisk.blind-lock.v1",
        "subjects": len(rows),
        "as_of": DAY,
        "baseline": "9c67aa53ea26f407b69e97b0c6d2d1b1bd0bb721",
        "files": {
            file.relative_to(ROOT).as_posix(): digest(file.read_bytes())
            for file in (
                HERE / "PROTOCOL.md",
                RUBRIC,
                BOOK,
                MANIFEST,
                HERE / "design.py",
                ROOT / "src/accessrisk/receipt_review.py",
                ROOT / "src/accessrisk/term_review.py",
                ROOT / "src/accessrisk/cross_review.py",
                ROOT / "src/accessrisk/term_intake.py",
                ROOT / "research/paired_review/results.json",
                ROOT / "research/odoo_sales/results.json",
            )
        },
        "packets": {p: digest(packet(rows, p)) for p in PANELS},
        "recommendations": digest(encoded(cards)),
        "cases": {item["id"]: digest(encoded(item)) for item in cards},
    }


def load_design():
    rows = strict_json(BOOK)
    inventory = strict_json(MANIFEST)
    cards = projections(rows, inventory, model())
    check(
        export_json(freeze_record(rows, inventory, cards)) == LOCK.read_bytes(),
        "Frozen evidence differs",
    )
    return rows, cards


def export_packet(output, panel):
    rows, _ = load_design()
    check(not output.is_symlink() and not output.exists(), "Choose a new output")
    check(
        not output.resolve().is_relative_to(ROOT)
        or output.resolve().is_relative_to(ROOT / "private"),
        "Inside the repository export only under private/",
    )
    payload = packet(rows, panel)
    with output.open("xb") as dest:
        dest.write(payload)
    return digest(payload)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--packet", choices=PANELS)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    if bool(args.packet) != (args.out is not None):
        cli.error("--packet requires --out")
    if args.packet:
        print("Business packet", args.packet, export_packet(args.out, args.packet))
    else:
        inputs, planned = load_design()
        print(
            "Matched", len(inputs), "fixed cases and all proposal paths.", digest(encoded(planned))
        )
