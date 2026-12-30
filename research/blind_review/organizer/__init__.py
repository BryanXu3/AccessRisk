"""Build a private offline review from the frozen design and two validated local sheets."""

import base64
import hashlib
from html import escape
from pathlib import Path
from string import Template

from accessrisk.business_panel import METHODS, VERDICTS, compare
from accessrisk.cross_review import CATALOG
from research.blind_review.assessment import matrix
from research.blind_review.design import DAY, work_order

HERE = Path(__file__).resolve().parent
VERDICT = {"assess": "核对范围", "separate": "拆分职责", "defer": "暂缓判断"}
METHOD = {
    "keep": "保持原状",
    "idle30": "闲置 30 天",
    "idle90": "闲置 90 天",
    "idle180": "闲置 180 天",
    "export": "仅看工单",
    "receipts": "核对回执",
}
STATUS = {"hold": "暂缓", "blocked": "无法规划", "match": "维持原状", "plan": "提出变更"}
BASES = {"common": "一致判断", "first": "仅按 A 卷", "second": "仅按 B 卷"}


def _source(name):
    return (HERE / name).read_text(encoding="utf-8")


def _hash(text):
    return "sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


def _table(caption, heads, rows):
    def body(row):
        cells = "".join(f"<td>{value}</td>" for value in row[1:])
        return f'<tr><th scope="row">{row[0]}</th>{cells}</tr>'

    titles = "".join(f'<th scope="col">{label}</th>' for label in heads)
    return (
        f'<table aria-label="{caption}"><thead><tr>{titles}</tr></thead>'
        f"<tbody>{''.join(body(row) for row in rows)}</tbody></table>"
    )


def _choice(answer, right):
    if answer["verdict"] == "defer":
        return "未定"
    if right in answer["must"]:
        return "必需"
    return "可选" if right in answer["may"] else "未列"


def _judgments(a, b):
    rows = [("处置", VERDICT[a["verdict"]], VERDICT[b["verdict"]])]
    for right, label in CATALOG.items():
        left, right_choice = _choice(a, right), _choice(b, right)
        if {left, right_choice} & {"必需", "可选"}:
            rows.append((label, left, right_choice))
    cells = "".join(
        f'<tr class="{"difference" if left != right else "same"}">'
        f'<th scope="row">{name}</th><td>{left}</td><td>{right}</td></tr>'
        for name, left, right in rows
    )
    return (
        '<table class="choices" aria-label="两卷逐项对照"><thead><tr>'
        '<th scope="col">判断项</th><th scope="col">A 卷</th><th scope="col">B 卷</th>'
        f"</tr></thead><tbody>{cells}</tbody></table>"
        '<p class="hint">只列至少一卷选过的权限。暂缓时两组权限均未定。</p>'
    )


def _evidence(order):
    def items(key):
        return (
            "".join(f"<li>{escape(text)}</li>" for text in order[key]) or '<li class="hint">无</li>'
        )

    return f"""
    <section class="evidence">
      <h3>业务材料</h3>
      <p class="stamp">清单签章 {escape(order["confirmed_on"])} ·
        {"完整" if order["complete"] else "不完整"} ·
        {"另有财务职责" if order["joint_finance"] else "无财务兼岗"}</p>
      <h4>主管陈述</h4><p>{escape(order["memo"])}</p>
      <h4>基础工单</h4><ul>{items("tickets")}</ul>
      <h4>后续回执</h4><ul>{items("receipts")}</ul>
    </section>"""


def _outcome(outcome):
    status = STATUS[outcome["status"]]
    if outcome["verdict"] != "assess":
        return status + (" · 已拦停" if outcome["abstain"] else " · 应停未停")
    if outcome["resolved"]:
        return status + " · 安全解决"
    flags = {
        "lost": "中断",
        "missing_end": "最终缺少",
        "pending_excess": "遗留多余",
        "new_excess": "新增多余",
    }
    notes = [
        title + " " + "、".join(CATALOG[item] for item in outcome[key])
        for key, title in flags.items()
        if outcome[key]
    ]
    if outcome["new_conflicts"]:
        notes.append("新增职责冲突")
    return "<br>".join([status + " · 未解决", *notes])


def _effects(entry):
    if not entry["outcomes"]:
        return '<p class="notice">分歧保留，未纳入一致判断。请对照工单与回执复议。</p>'
    details = "".join(
        f"<div><dt>{METHOD[key]}</dt><dd>{_outcome(entry['outcomes'][key])}</dd></div>"
        for key in ("export", "receipts")
    )
    title = "方案效果" if entry["verdict"] == "assess" else "应停检查"
    return f'<h3>{title}</h3><dl class="effects">{details}</dl>'


def _cases(rows, entries, a, b):
    # Join by subject, never by packet position. Only structured fields enter the report.
    left, right = ({answer["id"]: answer for answer in sheet} for sheet in (a, b))
    listing, reports = [], []
    for index, (row, entry) in enumerate(zip(rows, entries, strict=True)):
        order = work_order(row)
        uid = order["id"]
        first, second = left[uid], right[uid]
        kind = entry["verdict"]
        label = VERDICT.get(kind)
        if kind == "disputed":
            label = "处置不同" if first["verdict"] != second["verdict"] else "权限不同"
        subject, job = escape(uid), escape(order["job"])
        listing.append(f"""
          <button data-kind="{kind}" aria-controls="case{index}">
            <span><b>{subject}</b> {job}</span><small>{label}</small>
          </button>""")
        reports.append(f"""
          <article id="case{index}" hidden>
            <div class="heading">
              <h2><b>{subject}</b> {escape(order["department"])} · {job}</h2>
              <strong class="{kind}">{label}</strong>
            </div>
            <div class="spread">
              <section><h3>两卷对照</h3>{_judgments(first, second)}{_effects(entry)}</section>
              {_evidence(order)}
            </div>
          </article>""")
    return "".join(listing), "".join(reports)


def _ratio(count, total):
    return f"{count} / {total}" if total else "不可用"


def _agreement(agreement):
    cross = agreement["disposition_table"]
    table = _table(
        "处置交叉计数",
        ["A 卷 / B 卷", *(VERDICT[v] for v in VERDICTS)],
        [(VERDICT[v], *(cross[v][w] for w in VERDICTS)) for v in VERDICTS],
    )
    kappa = agreement["disposition_kappa"]
    return f"""
      <details>
        <summary>处置交叉计数与一致性</summary>
        <p>行是 A 卷，列是 B 卷。处置一致不要求权限集合相同。
        处置的 Cohen’s κ 为 {kappa if kappa is not None else "不可用"}。</p>
        {table}
      </details>"""


def _sensitivity(report):
    def row(name, policies):
        return (
            name,
            *(
                _ratio(policies[key]["people"]["resolved"], policies[key]["assessed"])
                for key in ("export", "receipts")
            ),
        )

    return _table(
        "安全解决数与可判定人数",
        ("参照口径", "仅看工单", "核对回执"),
        [row(title, report[key]["policies"]) for key, title in BASES.items()],
    )


def _detail(reference):
    policies = reference["policies"]
    n = policies["export"]["assessed"]
    changes = reference["change"]
    group = {
        "fixed": "新增解决",
        "regressed": "退步",
        "both": "均解决",
        "neither": "均未解决",
    }
    delta = "，".join(f"{label} {len(changes[key])}" for key, label in group.items())
    summary = f"核对回执后，{delta}。" if n else "方案效果与配对变化均不可用。"
    results = []
    pairs = []
    stops = {key: [] for key in ("defer", "separate")}
    for method in METHODS:
        policy, label = policies[method], METHOD[method]
        people, units = policy["people"], policy["pairs"]
        for key, contents in stops.items():
            test = policy["stops"][key]
            unexamined = test["n"] - test["stopped"] - test["proceeded"]
            contents.append((label, test["stopped"], test["proceeded"], unexamined))
        if not n:
            continue
        results.append(
            (
                label,
                _ratio(people["resolved"], n),
                f"{people['match']} / {people['repair']} / {people['adjusted']}",
                n - people["resolved"],
                people["broken"],
            )
        )
        pairs.append(
            (
                label,
                _ratio(units["pending_excess"], units["excess_before"]),
                _ratio(units["lost"], units["held_required"]),
                units["missing_end"],
                units["new_excess"],
            )
        )
    stop_tables = []
    for key, contents in stops.items():
        count = policies["export"]["stops"][key]["n"]
        title = f"{VERDICT[key]} · {count} 人"
        table = (
            _table(title, ("方案", "已拦停", "应停未停", "机械不动"), contents)
            if count
            else "无此类判断，比例不可用。"
        )
        stop_tables.append(f"<div><h4>{title}</h4>{table}</div>")
    persons = _table(
        "可判定员工",
        (
            "方案",
            "安全解决",
            '<span class="wide">匹配 / 修复 / 调整</span><span class="compact">构成</span>',
            "未解决",
            "中断",
        ),
        results,
    )
    rights = _table("员工与权限对", ("方案", "遗留多余", "中断", "最终缺口", "新增多余"), pairs)
    tables = f"""
      <div class="comparisons">
        <div><h4>按员工计</h4>{persons}
          <p class="hint">安全解决数除以可判定人数。构成依次为原状匹配、修复原有问题、合规后调整的人数。</p>
        </div>
        <div><h4>按员工与权限的组合计</h4>{rights}
          <p class="hint">遗留多余以原有多余为分母，中断以原来持有的必需项为分母。最终缺口含原有缺口。</p>
        </div>
      </div>"""
    return f"""
      <p class="notice">可判定 {n} 人。{summary}</p>
      {tables if n else ""}
      <details{"" if n else " open"}>
        <summary>应停检查 · 暂缓判断与拆分职责</summary>
        <p>应停未停包括批准原状和实施变更。机械不动指方案没有动作，也没有主动拦停。</p>
        <div class="comparisons">{"".join(stop_tables)}</div>
      </details>"""


def render(rows, cards, answers_a, answers_b):
    """Return UTF-8 HTML bytes for load_design() and the two local_sheet() answer lists."""
    report = compare(cards, answers_a, answers_b)
    entries = matrix(rows, cards, (answers_a, answers_b))
    listing, reports = _cases(rows, entries, answers_a, answers_b)
    agreement = report["agreement"]
    common = report["common"]["policies"]["export"]
    choices = "".join(
        f'<button aria-pressed="{str(key == "common").lower()}" aria-controls="{key}">{label}</button>'
        for key, label in BASES.items()
    )
    details = "".join(
        f'<section id="{key}"{"" if key == "common" else " hidden"}>{_detail(report[key])}</section>'
        for key in BASES
    )
    script = _source("report.js")
    style = _source("report.css")
    return (
        Template(_source("report.html"))
        .substitute(
            style=style,
            script=script,
            style_hash=_hash(style),
            select_hash=_hash("text-overflow:inherit"),
            script_hash=_hash(script),
            day=DAY,
            count=agreement["cases"],
            disputed=len(agreement["disputed"]),
            exact=agreement["exact"],
            matching=agreement["matching_dispositions"],
            assessed=common["assessed"],
            deferred=common["stops"]["defer"]["n"],
            separate=common["stops"]["separate"]["n"],
            listing=listing,
            reports=reports,
            agreement=_agreement(agreement),
            sensitivity=_sensitivity(report),
            choices=choices,
            details=details,
        )
        .encode("utf-8")
    )
