"""Offline, script-free HTML for freshly computed schedule decisions.

No HTML is accepted from the two input tables. The CLI calls this module only
after schedule_intake or schedule_explanation has validated and solved them.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from html import escape
from itertools import groupby
from pathlib import Path

from .enterprise_fixture import REGIONS
from .schedule_intake import ScheduleError

_STYLE = Path(__file__).with_name("schedule_view.css")
_UNITS = (
    "outside_removed_item_days",
    "lost_item_days",
    "optional_lost_item_days",
    "remaining_conflict_region_days",
)
_METRICS = (
    ("减少越界", "Excess removed"),
    ("新增必需缺口", "Required loss"),
    ("损失可选", "Optional loss"),
    ("剩余冲突", "Conflicts left"),
)
_ACTION = {
    "order_lookup": "订单查询",
    "order_export": "订单导出",
    "order_summary": "经营看板",
    "cash_reconcile": "对账",
    "pay_submit": "付款经办",
    "pay_approve": "付款复核",
    "phone_plain": "明文回拨",
    "contact_masked": "客户核对",
    "contact_export": "客户导出",
    "audit_view": "审计查询",
}
_REASON = {
    "unknown": (
        "存在未映射的角色，无法确认完整权限。",
        "An unmapped role leaves coverage unknown.",
    ),
    "left": ("人员已离职，应按离职流程处理。", "Use the offboarding process for this departure."),
    "no_task": ("没有在审核期内的有效任务。", "There is no duty in the review period."),
    "no_grant": ("没有与任务期相交的授权。", "No grant intersects the duty period."),
    "fixed": ("该来源的保留状态已经锁定。", "This source is fixed by policy."),
    "held_for_future": (
        "该来源还覆盖审核期后的安排。撤回会一并影响以后排班，已锁定保留。",
        "The assignment extends beyond the review window. Withdrawal would also cancel later work.",
    ),
    "outside_horizon": (
        "该来源在审核期外，未纳入试算。",
        "This source falls outside the review window.",
    ),
}


def _e(value):
    return escape(str(value), quote=True)


def _codes(ids):
    """Compress contiguous source numbers without relabeling or rounding any ID."""
    ranges = []
    for _, group in groupby(enumerate(sorted(ids)), key=lambda x: x[1] - x[0]):
        nums = [item for _, item in group]
        tail = f"–G{nums[-1]}" if len(nums) > 1 else ""
        ranges.append(f"G{nums[0]}{tail}")
    return _e(", ".join(ranges) or "—")


def _range(start, stop):
    if not stop:
        return _e(start)
    final = (date.fromisoformat(stop) - timedelta(days=1)).isoformat()
    return _e(start) if final == start else f"{_e(start)} – {final}"


def _details(title, content, *, opened=False, css=""):
    opened = " open" if opened else ""
    return f'<details{opened} class="{css}"><summary>{title}</summary>{content}</details>'


def _item(label, value, kind=""):
    return f'<div><dt>{label}</dt><dd class="{kind}">{value}</dd></div>'


def _pairs(items):
    lines = "".join(f"<dt>{key}</dt><dd>{value}</dd>" for key, value in items if value is not None)
    return f'<dl class="picks">{lines}</dl>' if lines else ""


class _View:
    def __init__(self, lang):
        if lang not in ("zh", "en"):
            raise ScheduleError("language")
        self.zh = lang == "zh"

    def t(self, zh, en):
        return zh if self.zh else en

    def _region(self, key):
        return _e(REGIONS.get(key, key) if self.zh else key.title())

    def windows(self, evidence):
        rows = []
        for window in sorted(evidence, key=lambda w: w["from"]):
            span = _range(window["from"], window["until_exclusive"])
            if "atoms" not in window:
                body = f"<b>{self._region(window['region'])}</b> · " + self.t(
                    "付款经办与复核同时可用", "Payment submission and approval overlap"
                )
            else:
                items = defaultdict(list)
                for action, field, region in window["atoms"]:
                    items[(action, region)].append(field)
                parts = []
                for (action, region), fields in items.items():
                    label = _ACTION.get(action, action) if self.zh else action.replace("_", " ")
                    parts.append(
                        f"<p><b>{self._region(region)} · {_e(label)}</b>"
                        f"<code>{_e(', '.join(fields))}</code></p>"
                    )
                body = "".join(parts)
            rows.append(
                f'<div class="evidence"><span class="date">{span}</span><div>{body}</div></div>'
            )
        return "".join(rows)

    def pause(self, record):
        t = self.t
        if record["status"] == "limit":
            unit = {
                "states": ("状态数", "states"),
                "sources": ("来源数", "sources"),
                "spans": ("区间数", "intervals"),
            }.get(record["reason"], ("计算预算", "budget"))
            what = t(*unit)
            cap, found = _e(record["limit"]), _e(record["observed"])
            stop = t(
                f"{what}上限为 {cap}，本次达到 {found}。",
                f"Search stopped at {found} {what} with a limit of {cap}. ",
            )
            if record.get("stage") == "alternative":
                # The opposite choice with every other source retained already
                # passed the loss checks before the second search started.
                return stop + t(
                    "其余来源全部保留时，反向选择可行。最优替代方案尚未确定。",
                    "The opposite choice is feasible if all other sources stay. The best alternative is unknown.",
                )
            return stop + t(
                "最优方案尚未确定。计算超限不能说明无解。",
                "No optimum established. The limit does not rule out a feasible plan.",
            )
        return t(*_REASON[record["reason"]])

    def prior(self, row):
        n = row.get("prior_item_days", 0)
        if not n:
            return ""
        title = self.t(f"原有缺口 · {_e(n)} 项天", f"Pre-existing gaps · {_e(n)} item-days")
        return _details(
            title,
            '<p class="subtle">'
            + self.t(
                "以下必需权限在试撤前就已缺失，单独列账。",
                "These required items were missing before any withdrawal.",
            )
            + "</p>"
            + self.windows(row["prior"]),
            opened=True,
        )

    def metrics(self, trial):
        pieces = []
        for (zh, en), key in zip(_METRICS, _UNITS, strict=True):
            value = trial[key]
            unit = (
                self.t("区天", "region-days") if key == _UNITS[-1] else self.t("项天", "item-days")
            )
            kind = ("ok" if key == _UNITS[0] else "risk") if value else ""
            suffix = f"<small>{unit}</small>"
            pieces.append(_item(self.t(zh, en), _e(value) + suffix, kind))
        mode = ' class="metrics"'
        return f"<dl{mode}>{''.join(pieces)}</dl>"

    def original(self, row):
        t = self.t
        parts, plan = [], row.get("recommended")
        if plan is not None:
            parts.extend(
                [
                    (t("建议撤回", "Withdraw"), _codes(plan["remove"])),
                    (t("保留来源", "Keep"), _codes(plan["keep"])),
                ]
            )
        for key, name in (
            ("fixed", t("固定保留", "Fixed")),
            ("held_for_future", t("其中涉及后续排班", "Fixed for later duties")),
            ("excluded", t("期外排除", "Outside period")),
        ):
            if row[key]:
                parts.append((name, _codes(row[key])))
        summary = _pairs(parts)
        if plan is not None:
            good, best = _e(row["feasible_count"]), _e(row["optimal_count"])
            summary += (
                '<p class="subtle">'
                + t(
                    f"共 {good} 种可行组合，{best} 种达到最优。固定来源已计入保留。",
                    f"{good} feasible, {best} optimal. Fixed sources are included in the retained set.",
                )
                + "</p>"
            )
            for key, title in [
                ("remaining_conflicts", t("剩余职责冲突", "Outstanding duty conflicts")),
                ("optional_lost", t("失去的可选权限", "Optional coverage lost")),
                ("outside_removed", t("减少的越界权限", "Excess permissions removed")),
            ]:
                if plan[key]:
                    summary += _details(title, self.windows(plan[key]))
        return summary

    def identity(self, row, anchor, source=None):
        code = _e(row["id"]) + (" · G" + _e(source) if source is not None else "")
        period = _range(anchor, row["until_exclusive"])
        return (
            f'<div class="label"><span class="id">{code}</span>'
            f'<span class="date">{period}</span></div>'
        )

    def person(self, row, anchor):
        t = self.t
        exact = row["status"] == "exact"
        if exact:
            plan = row["recommended"]
            n, k = len(plan["remove"]), len(plan["keep"])
            title = t(f"建议撤回 {n} 份，保留 {k} 份", f"Withdraw {n} and retain {k}")
            badge = t("无新增必需缺口", "No new required gap")
            body = self.metrics(plan) + self.original(row) + self.prior(row)
        else:
            title = t("暂不建议撤回", "No plan issued")
            badge = t("待复核", "Review")
            body = f'<p class="lead">{self.pause(row)}</p>' + self.original(row) + self.prior(row)
        return (
            f'<article id="{_e(row["id"])}">{self.identity(row, anchor)}'
            f'<div class="row"><h2>{title}</h2><span class="badge {"" if exact else "hold"}">'
            f"{badge}</span></div>{body}</article>"
        )

    def verdict(self, report):
        t = self.t
        status, source = report["status"], "G" + _e(report["source"])
        alt = report["alternative"]
        force = t("保留", "keep") if report["opposite"] == "keep" else t("撤回", "withdraw")
        if status == "tie":
            return (
                t(f"也可以{force} {source}", f"An equal plan can {force} {source}"),
                t("同样最优", "Equal optimum"),
                "",
                t(
                    "允许其余来源一起调整时，存在同样好的方案。核对需要一并改动的来源后再做决定。",
                    "A joint adjustment ties on every policy objective. Check the companion changes below.",
                ),
            )
        if status == "worse":
            key = alt["difference"]
            delta = alt["delta"]
            why = {
                "outside": ("fewer excess item-days removed", _UNITS[0]),
                "count": ("fewer withdrawals", "remove_count"),
                "optional": ("more optional item-days lost", _UNITS[2]),
                "conflicts": ("more region-days in conflict", _UNITS[3]),
            }[key]
            n = abs(delta[why[1]])
            msg = {
                "outside": f"替代方案最少也会多保留 {n} 项天越界权限。",
                "count": f"最好的替代方案会少撤回 {n} 份授权。",
                "optional": f"最好的替代方案会多损失 {n} 项天可选权限。",
                "conflicts": f"最好的替代方案会多留下 {n} 区天职责冲突。",
            }[key]
            return (
                t(f"可以{force} {source}，但有代价", f"A plan can {force} {source} at a cost"),
                t("可行但较差", "Lower rank"),
                "hold",
                t(msg, f"The first difference in policy order is {n} {why[0]}."),
            )
        if status == "infeasible":
            alone = report["alone"]
            if report["reason"] == "protected_optional":
                loss = _e(alone[_UNITS[2]])
                return (
                    t(f"{source} 保护了可选工作", f"{source} protects optional work"),
                    t("当前策略下保留", "Keep under policy"),
                    "hold",
                    t(
                        f"其余来源全部保留时，不会新增必需缺口，但仍会损失 {loss} 项天可选权限。当前策略要求保全这些权限。",
                        f"Keeping all other sources adds no new required gaps but loses {loss} optional item-days. The policy protects them.",
                    ),
                )
            loss = _e(alone[_UNITS[1]])
            return (
                t(f"{source} 仍是必需来源", f"{source} is required"),
                t("无法替代", "Irreplaceable"),
                "hold",
                t(
                    f"即使保留全部其他来源，单独撤回 {source} 也会新增 {loss} 项天必需缺口。",
                    f"With all other sources retained, withdrawing {source} alone still loses {loss} required item-days.",
                ),
            )
        title = {
            "protected": (f"{source} 已锁定保留", f"{source} is protected"),
            "excluded": (f"{source} 不在本期", f"{source} falls outside this period"),
            "unavailable": ("无法给出建议", "No plan issued"),
            "limit": (
                "尚未确定最优替代方案"
                if report.get("stage") == "alternative"
                else "原方案尚未算出",
                "Best alternative unresolved"
                if report.get("stage") == "alternative"
                else "Baseline unresolved",
            ),
        }[status]
        return t(*title), t("未比较", "Not compared"), "dim", self.pause(report)

    def compare_table(self, plans):
        t = self.t
        if len(plans) < 3:
            plans.append((t("联动调整", "Replan"), t("计算超限", "Limit"), None))
        head = "".join(
            f'<th scope="col">{label}<small>{hint}</small></th>' for label, hint, _ in plans
        )
        rows = []
        metrics = (*_METRICS, ("撤回份数", "Withdrawals"))
        for (zh, en), key in zip(metrics, (*_UNITS, "remove_count"), strict=True):
            values = [
                None
                if trial is None
                else len(trial["remove"])
                if key == "remove_count"
                else trial[key]
                for _, _, trial in plans
            ]
            known = [n for n in values if n is not None]
            peak = max(known)
            tone = "ok" if key in (_UNITS[0], "remove_count") else "risk"
            cells = []
            for n in values:
                if n is None:
                    cells.append('<td class="subtle">—</td>')
                    continue
                # Compare only like measures. Flat rows need no second encoding.
                bar = ""
                if peak and peak != min(known):
                    bar = (
                        '<span aria-hidden="true" class="track"><span '
                        f'style="width:{n * 100 / peak:.2f}%"></span></span>'
                    )
                color = tone if n else ""
                cells.append(f'<td class="{color}"><div>{_e(n)}{bar}</div></td>')
            rows.append(f'<tr><th scope="row">{t(zh, en)}</th>{"".join(cells)}</tr>')
        title = t("试撤影响", "Impact")
        return (
            f'<div class="frame"><table aria-label="{title}"><thead><tr><th scope="col">{title}</th>'
            f"{head}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
        )

    def comparison(self, report):
        t = self.t
        direct, alt = report["direct"], report["alternative"]
        if not direct:
            return ""
        keep = report["decision"] == "keep"
        source = "G" + _e(report["source"])
        chosen = report["original"]["recommended"]
        verdict = t("保留", "Keep") if keep else t("撤回", "Withdraw")
        change = t("撤回", "Withdraw") if keep else t("保留", "Keep")
        plans = [
            (t("原方案", "Proposal"), f"{verdict} {source}", chosen),
            (t("单独改动", "Flip"), f"{change} {source}", direct["trial"]),
        ]
        if alt:
            plans.append(
                (
                    t("联动调整", "Replan"),
                    t("其余可调", "Others open"),
                    alt["recommended"],
                )
            )
        elif "alone" in report:
            plans.append(
                (
                    t("仅撤此项", "Alone"),
                    t("保留其余", "Keep rest"),
                    report["alone"],
                )
            )
        body = self.compare_table(plans)
        body += (
            '<p class="note">'
            + t(
                "前三项按项天计算，冲突按区天计算。横条只比较同一行。原有缺口另列。",
                "The first three measures use item-days. Conflicts use region-days. Compare bars within a row only. Prior gaps are separate.",
            )
            + "</p>"
        )
        if alt:
            rec = alt["recommended"]
            old, new = set(chosen["remove"]), set(rec["remove"])
            body += _pairs(
                [
                    (t("改为撤回", "Withdraw instead"), _codes(new - old)),
                    (t("改为保留", "Keep instead"), _codes(old - new)),
                ]
            )
            body += _details(
                t("核对替代方案", "Inspect alternative"),
                _pairs(
                    [
                        (t("完整撤回清单", "Withdraw all listed"), _codes(new)),
                        (t("完整保留清单", "Retain all listed"), _codes(rec["keep"])),
                        (t("可行组合", "Feasible plans"), _e(alt["feasible_count"])),
                        (t("其中最优", "Conditional optima"), _e(alt["optimal_count"])),
                    ]
                )
                + (
                    (
                        "<h3>"
                        + t("可选权限损失", "Optional loss")
                        + "</h3>"
                        + self.windows(rec["optional_lost"])
                    )
                    if rec["optional_lost"]
                    else ""
                )
                + self.windows(rec["remaining_conflicts"]),
            )
        if report.get("alone"):
            alone = report["alone"]
            reason = report["reason"]
            title, key = (
                (t("无法替代的必需权限", "Required work with no substitute"), "impact")
                if reason == "required"
                else (t("无法替代的可选权限", "Optional work with no substitute"), "optional_lost")
            )
            body += f"<h3>{title}</h3>" + self.windows(alone[key])
        change = direct["marginal"]
        evidence = ""
        for key, label in (
            ("impact", t("必需权限", "Required items")),
            ("optional_lost", t("可选权限", "Optional items")),
            ("outside_removed", t("越界权限", "Excess items")),
        ):
            if change[key]:
                evidence += f"<h3>{label}</h3>" + self.windows(change[key])
        if evidence:
            label = (
                t("只改这一项，哪些权限会消失？", "What disappears with this change alone?")
                if change["direction"] == "lost"
                else t("只改这一项，哪些权限会恢复？", "What returns with this change alone?")
            )
            body += _details(label, evidence, opened=report["status"] == "tie")
        return body

    def explanation(self, report, demo=False):
        t = self.t
        row, name = report["original"], _anchor(report)
        title, badge, kind, text = self.verdict(report)
        body = self.identity(row, report["as_of"], report["source"])
        body += (
            f'<div class="row"><h2>{title}</h2><span class="badge {kind}">{badge}</span></div>'
            f'<p class="lead">{text}</p>'
        )
        body += self.comparison(report)
        body += self.prior(row)
        if row.get("recommended"):
            body += _details(
                t("核对原方案", "Inspect proposal"), self.original(row), opened=not report["direct"]
            )
        if demo:
            command = (
                "python3.12 -ISB scripts/explain_schedule.py examples/schedule-review/csv "
                f"--as-of {report['as_of']} --subject {report['subject']} "
                f"--source {report['source']} --html zh"
            )
            body += _details(
                "用同一份样表在本机复算",
                '<p class="subtle">在仓库根目录运行，将标准输出保存为本地 HTML。</p>'
                f'<code class="command">{_e(command)}</code>',
                css="demo-command",
            )
        return f'<article id="{name}" tabindex="-1">{body}</article>'

    def shell(self, report, title, intro, nav, body, demo=False):
        t = self.t
        policy = report["policy"]
        terms = [
            t("保护可选权限", "Protect optional work")
            if policy["preserve_optional"]
            else t("允许损失可选权限", "Optional loss allowed"),
            t("优先消除冲突", "Conflicts first")
            if policy["conflicts_first"]
            else t("优先减少越界", "Excess first"),
            t("状态上限 ", "State cap ") + _e(policy["max_states"]),
            t("按有效区间排序", "Interval order")
            if policy["order"] == "min_open"
            else t("按来源编号排序", "Source order"),
        ]
        labels = "".join(f"<span><i></i>{term}</span>" for term in terms)
        logo = (
            '<svg aria-hidden="true" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#183455"/>'
            '<path fill="#87ebdb" d="M16 5 29 12 16 19 3 12Z"/>'
            '<path fill="#fff" d="m3 17 3-1.6L16 21l10-5.6 3 1.6-13 7Z"/></svg>'
        )
        action = (
            '<a class="back" href="governance.html#joint/calendar~scale~D08~10">返回组合试撤</a>'
            if demo
            else t("本地复核 · 只读", "Local review · Read only")
        )
        disclosure = (
            "使用随仓库提供的合成排班，未连接任何企业系统。"
            if demo
            else t(
                "仅供本地复核。报告含代号和排班，请妥善保管。",
                "For local review only. Protect the aliases and schedules in this report.",
            )
        )
        limits = t(
            "显示日期包含首尾两天。一个操作、字段和区域的组合持续一天计一项天，同一区域同一天发生冲突计一区天。试算只覆盖已提供的任务与授权，不会更改权限。",
            "Displayed dates include both endpoints. One action, field and region for one day is an item-day. Conflicts count once per region and day. Only supplied duties and grants are evaluated. No access is changed.",
        )
        digest = _e(report["input_sha256"])
        lang = t("zh-CN", "en")
        style = _STYLE.read_text(encoding="utf-8")
        return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>{title} · AccessRisk</title><style>{style}</style></head>
<body><header><div class="top"><div class="brand">{logo}AccessRisk</div>{action}</div></header>
<main><h1>{title}</h1><p class="intro">{intro}</p>
<div class="policy">{labels}</div>{nav}{body}</main>
<footer><p>{disclosure}</p><p>{limits}</p><code class="digest">SHA-256 · {digest}</code></footer>
</body></html>
"""


def _anchor(report):
    return _e(report["subject"]) + "-G" + _e(report["source"])


def _bytes(value):
    data = value.encode("utf-8")
    if len(data) > 6 * 1024 * 1024:
        raise ScheduleError("report_size")
    return data


def render(report, lang):
    """Present a single in-memory result. No file, network or user template input."""
    view = _View(lang)
    t = view.t
    if report["schema"] == "schedule-review/1":
        records = report["employees"]
        summary = report["totals"]
        n, m = _e(summary["employees"]), _e(summary["exact"])
        title = t("排班与权限复核", "Scheduled access review")
        intro = t(
            f"共 {n} 人，其中 {m} 人得到精确方案。复核时请同时检查原有缺口和剩余冲突。",
            f"Exact recommendations for {m} of {n} people. Review prior gaps and remaining conflicts separately.",
        )
        links = []
        for row in records:
            label = t("有方案", "Plan") if row["status"] == "exact" else t("待复核", "Review")
            key = _e(row["id"])
            links.append(f'<a href="#{key}">{key} <small>{label}</small></a>')
        menu = f'<nav class="menu">{"".join(links)}</nav>'
        body = "".join(view.person(row, report["as_of"]) for row in records)
    elif report["schema"] == "schedule-explanation/1":
        title = t("单项撤权复核", "Review one assignment")
        intro = t(
            "固定一条相反的选择，再检查能否调整其他来源，维持同一份排班。",
            "Reverse one decision and check whether other assignments can cover the same duties.",
        )
        menu = ""
        body = view.explanation(report)
    else:
        raise ScheduleError("schema")
    return _bytes(view.shell(report, title, intro, menu, body))


def render_samples(examples):
    """Render the checked-in comparison from the synthetic roster only."""
    view = _View("zh")
    reports = tuple(examples.values())
    if any(
        r["input_sha256"] != reports[0]["input_sha256"]
        or r["policy"] != reports[0]["policy"]
        or r["as_of"] != reports[0]["as_of"]
        for r in reports
    ):
        raise ScheduleError("example_mismatch")
    links = "".join(
        f'<a href="#{_anchor(r)}">{_e(r["subject"])} · G{_e(r["source"])} <small>{_e(title)}</small></a>'
        for title, r in examples.items()
    )
    menu = f'<nav class="menu" aria-label="选择复核问题">{links}</nav>'
    body = "".join(view.explanation(r, demo=True) for r in reports)
    return _bytes(
        view.shell(
            reports[0],
            "这份权限一定要留吗？",
            "从同一份合成排班里挑一条授权，先看只改一项的影响，再试其他来源能否接替。",
            menu,
            '<div class="samples">' + body + "</div>",
            True,
        )
    )
