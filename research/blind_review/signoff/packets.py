"""Render four proposal-only, counterbalanced packets from the sealed first study."""

from pathlib import Path

from accessrisk.term_review import check
from research.blind_review.assessment import RAW, run_data
from research.blind_review.design import (
    HERE,
    LOCK,
    RUBRIC,
    digest,
    export_json,
    work_order,
)

HOME = Path(__file__).resolve().parent
PAIRS = ("KL", "MN")
SEATS = "".join(PAIRS)
ARMS = ("snapshot", "supplemented")
DESIGN = HOME / "assignment.json"
PIN = "90c052589a8a0d358f87c9de60f3f2ab29a25a38"


def token(salt, uid):
    return digest(("signoff-v1/" + salt + "/" + uid).encode())


def selected():
    rows, observed, *_ = run_data()
    cases = {}
    for row, card in zip(rows, observed, strict=True):
        check(row["id"] == card["id"], "Mismatched identity")
        if card["export"]["status"] in ("plan", "match"):
            cases[row["id"]] = row, card
    check(len(cases) == 25, "Proposal cohort changed")
    check(sum(bool(row["receipts"]) for row, _ in cases.values()) == 9, "Stratum changed")
    check(sum(bool(c["export"]["steps"]) for _, c in cases.values()) == 12, "Actions changed")
    return cases


def assignment(cases):
    desks = {seat: [] for seat in SEATS}
    for block, pair in enumerate(PAIRS):
        for has_notes in (False, True):
            ids = [uid for uid, (row, _) in cases.items() if bool(row["receipts"]) == has_notes]
            for i, uid in enumerate(sorted(ids, key=lambda k: token(pair, k))):
                for offset, seat in enumerate(pair):
                    desks[seat].append(
                        {
                            "id": uid,
                            "ref": "D" + token("ref-" + seat, uid)[:6].upper(),
                            "arm": ARMS[(i + offset + block) % 2],
                        }
                    )
    for seat, desk in desks.items():
        desk.sort(key=lambda x: token("order-" + seat, x["id"]))
    check(
        len({c["ref"] for desk in desks.values() for c in desk}) == len(SEATS) * len(cases),
        "Alias collision",
    )
    return desks


def form(cases, desk):
    rules = RUBRIC.read_text().split("## 认定资料\n", 1)[1].split("## 提交判断", 1)[0]
    parts = [(HOME / "GUIDE.md").read_text().strip(), "\n## 认定资料", rules.strip()]
    for item in desk:
        row, card = cases[item["id"]]
        facts = work_order(row)
        parts.append(f"\n### {item['ref']} · {facts['department']} · {facts['job']}")
        parts.append(
            "清单签章 "
            + facts["confirmed_on"]
            + ("，完整" if facts["complete"] else "，资料不完整")
            + ("，另有财务职责。" if facts["joint_finance"] else "，无财务兼岗。")
        )
        parts.append(facts["memo"])
        parts.extend("- 工单 " + x for x in facts["tickets"])
        if item["arm"] == "supplemented":
            parts.extend("- 回执 " + x for x in facts["receipts"])
        parts.append("- 起点可用 " + ("、".join(card["before"]["rights"]) or "无"))
        steps = card["export"]["steps"]
        if not steps:
            parts.append("- 提案 确认并保留起点全部权限。")
        for i, step in enumerate(steps, 1):
            rights = "、".join(step["rights"]) or "无"
            parts.append(f"- 提案 第 {i} 步 {step['system']} {step['change']}。该步后可用 {rights}")
    return ("\n".join(parts) + "\n").encode("utf-8")


def prepare():
    cases = selected()
    seats = assignment(cases)
    forms = {seat: form(cases, desk) for seat, desk in seats.items()}
    frozen = [
        HOME / "PROTOCOL.md",
        HOME / "GUIDE.md",
        HOME / "packets.py",
        HOME / "scoring.py",
        LOCK,
        RUBRIC,
        *RAW,
        HERE / "results.json",
        HERE / "panel/record.json",
    ]
    record = {
        "schema": "accessrisk.signoff-design.v1",
        "parent": PIN,
        "sources": {p.relative_to(HERE).as_posix(): digest(p.read_bytes()) for p in frozen},
        "packets": {seat: digest(data) for seat, data in forms.items()},
        "seats": seats,
    }
    return cases, record, forms


def checked():
    cases, record, forms = prepare()
    check(export_json(record) == DESIGN.read_bytes(), "Sign-off inputs or packet layout changed")
    return cases, record, forms
