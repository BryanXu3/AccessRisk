"""Exercise the local read-only planner, including each measured PostgreSQL interleaving."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research.joint_withdrawal.verify_web import _fingerprint

URI = (ROOT / "web/governance.html").as_uri() + "#joint/"
OBS = json.loads((ROOT / "research/review_commit/observations.json").read_bytes())
CALENDAR = json.loads((ROOT / "research/withdrawal_calendar/results.json").read_bytes())


def check_stamps():
    """Pin the UI to the reviewed compact exports, including the exact fixture pairs."""
    script = (ROOT / "web/governance-joint.js").read_text(encoding="utf-8")
    for name in ("commit", "transfer"):
        asset = (ROOT / f"web/joint-{name}-data.js").read_text(encoding="utf-8")
        payload = asset.removeprefix(f"globalThis.JOINT_{name.upper()} = ").removesuffix(";\n")
        marker = f"{name}Stamp = {_fingerprint(payload)}"
        assert marker in script, f"Review the changed {name} projection before setting {marker}"


def fits(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.url
    # Only labelled evidence tables may have horizontal scrolling.
    bad = page.locator(".jr :is(input,button,summary,a,select,h2)").evaluate_all(
        """nodes => nodes.filter(n => !n.closest('.jr-scroll') && n.getBoundingClientRect().width)
           .filter(n => n.getBoundingClientRect().left < -1 || n.getBoundingClientRect().right>innerWidth+1)
           .map(n => [n.tagName,n.innerText.slice(0,24)])"""
    )
    assert not bad, (page.url, bad)


def scenario(page):
    page.goto(URI + "S02375")
    expect(page.locator("#jr-impact-title")).to_contain_text("45 天后")
    expect(page.locator(".jr-verdict")).to_contain_text("2027-01-27")
    expect(page.locator(".jr-fields").first).to_contain_text("华北")
    fits(page)
    page.locator('[data-action="proposal"]').click()
    expect(page.locator("#jr-impact-title")).to_have_text("没有新增必需权限缺口")
    assert page.url.endswith("/S02375~1~00")
    page.reload()
    expect(page.locator('[name="remove"]:checked')).to_have_count(1)
    expect(page.locator('[name="remove"][value="1"]')).to_be_checked()
    page.locator('[name="remove"][value="2"]').check()
    assert page.url.endswith("/S02375")
    page.locator('[data-action="all"]').click()
    expect(page.locator(".jr-net small")).to_have_text("210 项天")
    page.locator('[data-action="clear"]').click()
    expect(page.locator('[name="remove"]:checked')).to_have_count(0)
    expect(page.locator(".jr-net small")).to_have_text("0 项天")
    page.locator('[data-action="candidates"]').click()
    expect(page.locator(".jr-net small")).to_have_text("45 项天")
    with TemporaryDirectory() as folder:
        with page.expect_download() as result:
            page.locator('[data-action="download"]').click()
        download = result.value
        assert download.suggested_filename == "joint-preview-S02375.json"
        path = Path(folder) / "receipt.json"
        download.save_as(path)
        check = subprocess.run(
            [sys.executable, "-ISB", ROOT / "scripts/verify_joint_preview.py", path],
            check=True,
            capture_output=True,
            encoding="utf-8",
            cwd=folder,
            timeout=15,
        )
        assert check.stdout.startswith("复核一致") and "S02375" in check.stdout
        report = json.loads(path.read_bytes())
        assert report["synthetic"] is True
        assert report["requested"]["lost_item_days"] == 45
        assert report["recommended"]["remove"] == [1]
        assert report["requested"]["impact"] == [{"start": 45, "end": 60, "items": [113, 117, 121]}]
        assert all(report["policy_atoms"][i][0] == "order_summary" for i in [113, 117, 121])
    page.get_by_role("link", name="盘点详情", exact=True).click()
    expect(page.locator(".gb-name h2")).to_have_text("S02375")
    page.locator(".gb-joint").click()
    expect(page.locator("#jr-impact-title")).to_contain_text("45 天后")


def choices(page):
    page.locator('[name="employee"]').fill("411")
    page.locator('[name="employee"]').press("Enter")
    expect(page.locator(".jr-suggestion strong")).to_have_text("建议试撤 G2")
    page.locator('[name="preserve"]').check()
    expect(page.locator(".jr-suggestion strong")).to_have_text("建议试撤 G1")
    page.reload()
    expect(page.locator('[name="preserve"]')).to_be_checked()
    expect(page.locator(".jr-suggestion strong")).to_have_text("建议试撤 G1")
    page.get_by_role("link", name="职责冲突", exact=True).click()
    expect(page.locator(".jr-jobs div > span:first-child")).to_have_text(
        ["主岗 · 华北 · 独立复核任务", "临时代班 · 华东 · 经营概览"]
    )
    expect(page.locator(".jr-jobs div > span:last-child")).to_have_text(["7 天", "4 天"])
    fits(page)
    expect(page.locator(".jr-suggestion strong")).to_have_text("建议保留所选来源")
    page.locator('[name="conflict"]').check()
    expect(page.locator(".jr-suggestion strong")).to_have_text("建议试撤 G3")
    expect(page.locator(".jr-suggestion p")).to_contain_text("失去 21")
    page.locator('[name="preserve"]').check()
    expect(page.locator(".jr-suggestion strong")).to_have_text("建议保留所选来源")
    page.get_by_role("link", name="原有缺口", exact=True).click()
    expect(page.locator(".jr-metrics strong")).to_have_text(["120", "60", "240", "0"])
    page.get_by_role("link", name="撤销顺序", exact=True).click()
    expect(page.locator(".jr-suggestion strong")).to_contain_text("G2、G3")
    page.locator('[data-action="proposal"]').click()
    expect(page.locator(".jr-metrics strong")).to_have_text(["0", "0", "720", "0"])
    fits(page)
    page.locator('[name="employee"]').fill("S99999")
    page.locator('[name="employee"]').press("Enter")
    expect(page.locator(".jr-error")).to_be_visible()
    assert page.url.endswith("S02000~2.3~00")
    page.goto(URI + "S00037")
    expect(page.locator(".jr-jobs div > span:first-child")).to_have_text(
        ["主岗 · 全国 · 跨区审计抽检", "临时代班 · 华东 · 临时客户回拨"]
    )
    fits(page)
    page.goto(URI + "S00012~3~01")
    expect(page.locator('[name="conflict"]')).to_be_checked()
    expect(page.locator(".jr-metrics strong")).to_have_text(["0", "0", "0", "90"])
    expect(page.locator(".jr-suggestion strong")).to_have_text("建议保留所选来源")
    expect(page.locator(".jr-plan .jr-note")).to_contain_text("收益相同时优先保留可选权限")
    for fragment, answer in [
        ("S00009", "离职"),
        ("S00026", "没有当前有效"),
        ("S00341", "目录缺失"),
        ("S02375~9~01", "链接无效"),
        ("S02375~1.1~00", "链接无效"),
        ("S02375~1~22", "链接无效"),
        ("S02375/unexpected", "编号无效"),
        ("__proto__", "编号无效"),
        ("race~bad", "没有这组"),
    ]:
        page.goto(URI + fragment)
        expect(page.locator(".jr-empty")).to_contain_text(answer)
        expect(page.locator(".jr-suggestion")).to_have_count(0)
        fits(page)


def two_sessions(page, exhaustive):
    page.goto(URI + "race")
    expect(page.locator(".jr-final h3")).to_have_text("45 天后出现缺口")
    expect(page.locator(".jr-event").first).to_contain_text("同一名单")
    expect(page.locator(".jr-benchmark .jr-note")).to_contain_text("两种版本策略各重查了 10 次")
    fits(page)
    page.locator('[data-policy="revision_term"]').click()
    expect(page.locator(".jr-final h3")).to_contain_text("暂缓第二笔")
    page.locator('[name="fixture"]').select_option("optional")
    costs = ["A 先提交 · 剩余越界 180 · 失去可选 0", "B 先提交 · 剩余越界 0 · 失去可选 90"]
    for order in ("AB", "BA"):
        page.locator('[name="order"]').select_option(order)
        expect(page.locator(".jr-final > p").first).to_contain_text("PostgreSQL 实测")
        expect(page.locator(".jr-final strong")).to_have_text("0 新增必需缺口项天")
        expect(page.locator(".jr-derived small")).to_contain_text("本地模型按实测最终名单另算")
        expect(page.locator(".jr-derived p")).to_have_text(costs if order == "AB" else costs[::-1])
        fits(page)
    for row in OBS["trials"]:
        if not exhaustive and row["case"] != "delayed":
            continue
        for key, field in (("case", "fixture"), ("order", "order"), ("method", "method")):
            page.locator(f'[name="{field}"]').select_option(row[key])
        expect(page.locator(".jr-final strong")).to_have_text(f"{row['lost']} 新增必需缺口项天")
        subject = "不同员工" if row["case"] == "separate" else "同一名单"
        scope = "当天" if row["method"] == "revision_today" else "全期"
        expect(page.locator(".jr-event").first).to_contain_text(subject)
        expect(page.locator(".jr-event").first).to_contain_text("检查" + scope)
        expect(page.locator(".jr-event").nth(1)).to_contain_text(row["order"][0] + " 先提交")
        expect(page.locator(".jr-event").nth(2)).to_contain_text(
            "已暂缓" if len(row["committed"]) < 2 else "已提交"
        )
        if exhaustive:
            assert page.url.endswith("race~{case}~{order}~{method}".format(**row))
    page.reload()
    expect(page.locator('[name="order"]')).to_have_value("BA")
    expect(page.locator('[name="method"]')).to_have_value("revision_term")
    fits(page)


def study(page):
    page.get_by_role("link", name="全员对照", exact=True).click()
    expect(page.locator(".jr-steps strong")).to_have_text(["5,000", "4,501", "880", "813"])
    expect(page.locator(".jr-panel-result strong")).to_have_text(["240", "0"])
    page.locator('[data-variant="exact"]').click()
    expect(page.locator(".jr-panel-result strong")).to_have_text(["360", "0"])
    page.locator('[name="panel-source"][value="3"]').check()
    expect(page.locator(".jr-panel-result strong")).to_have_text(["960", "180"])
    page.locator('[name="panel-source"][value="1"]').uncheck()
    expect(page.locator(".jr-panel-result strong")).to_have_text(["600", "90"])
    fits(page)


def calendar_trial(page, case, trial):
    """Check the DOM against the saved Python intervals, including every date cell."""
    selected = page.locator("[data-source]:checked").evaluate_all(
        "boxes => boxes.map(b => +b.dataset.source)"
    )
    for source in sorted(set(selected) ^ set(trial["remove"])):
        page.locator(f'[data-source="{source}"]').click()
    expect(page.locator(".wc-result .wc-score strong")).to_have_text(
        [str(trial[k]) for k in ("today_lost_items", "last_end_lost_item_days", "lost_item_days")]
    )
    totals = (
        f"原有缺口 {case['prior_item_days']} · 收窄越界 {trial['outside_removed_item_days']} · "
        f"失去可选 {trial['optional_lost_item_days']}"
    )
    expect(page.locator(".wc-totals")).to_contain_text(totals)
    ids = " ".join(map(str, trial["remove"]))
    expect(page.locator(".wc-command code")).to_have_text(
        f"python3.12 -ISB research/withdrawal_calendar/run.py --example {case['id']} --remove {ids}".strip()
    )

    def count(windows, day):
        return sum(len(w["items"]) for w in windows if w["start"] <= day < w["end"])

    expected = []
    for day in range(case["horizon"]):
        if n := count(trial["impact"], day):
            expected.append(["gap", str(n)])
        elif n := count(case["prior"], day):
            expected.append(["prior", str(n)])
        else:
            working = any(p["start"] <= day < p["end"] for p in case["posts"])
            expected.append(["kept" if working else "off", ""])
    actual = page.locator(".wc-axis .wc-line:last-child .wc-cell").evaluate_all(
        "cells => cells.map(c => [c.classList[1], c.textContent])"
    )
    assert actual == expected, (page.url, actual, expected)


def custom_calendar(page, exhaustive):
    page.get_by_role("link", name="自定五天", exact=True).click()
    scores = page.locator(".wc-custom .wc-score strong")
    expect(scores).to_have_text(["0", "0", "6"])
    expect(page.locator('[data-pos="1-0"]')).to_be_disabled()
    page.locator(".wc-command summary").click()
    for mask, values in (
        ("11111.11111.11000", ["0", "9", "9"]),
        ("00111.11000.00000", ["0", "6", "0"]),
        ("11111.11111.11111", ["0", "0", "0"]),
        ("11111.11111.10101", ["0", "0", "6"]),
    ):
        page.locator(f'[data-preset="{mask}"]').click()
        expect(scores).to_have_text(values)
        expect(page.locator(".wc-command code")).to_be_visible()
        assert page.url.endswith("calendar~custom~" + mask)
    expect(page.locator(".wc-judgment .wc-detail > div")).to_have_text(["12/14、12/16", "无", "无"])
    page.locator('[data-pos="2-1"]').click()
    expect(scores).to_have_text(["0", "0", "3"])
    page.locator('[data-pos="1-3"]').click()
    expect(scores).to_have_text(["0", "0", "0"])
    values = ["11111", "11101", "11101"]
    assert page.url.endswith("calendar~custom~" + ".".join(values))
    page.reload()
    expect(page.locator(".wc-judgment .wc-detail > div")).to_have_text(["无", "12/16", "无"])
    expect(page.locator('[data-pos="2-1"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator('[data-pos="1-3"]')).to_have_attribute("aria-pressed", "false")
    page.locator(".wc-command summary").click()
    cli = ["-ISB", "research/withdrawal_calendar/run.py", "--schedule", *values]
    expect(page.locator(".wc-command code")).to_have_text("python3.12 " + " ".join(cli))
    if exhaustive:
        check = subprocess.run(
            [sys.executable, *cli], cwd=ROOT, check=True, capture_output=True, timeout=15
        )
        report = json.loads(check.stdout)
        assert report["prior_item_days"] == 3 and report["prior"][0]["from"] == "2026-12-16"
        assert report["lost_item_days"] == 0 and report["group"] == "split"
    fits(page)
    for i in range(4):
        page.locator(f'[data-pos="0-{i}"]').click()
    expect(page.locator('[data-pos="0-4"]')).to_be_disabled()
    page.locator('[data-group="delayed"] a').click()
    expect(page.locator(".wc-data tr.jr-current")).to_have_attribute("data-group", "delayed")
    fits(page)


def calendar_options(page):
    plan = page.locator(".wo-summary [data-plan]")
    metrics = page.locator(".wo-stats b")
    preserve = page.locator('[data-policy="preserve"]')
    conflict = page.locator('[data-policy="priority"]')
    back = page.locator("[data-back]")
    name = URI + "calendar~"
    page.goto(name + "renewal_gap")
    expect(plan).to_have_attribute("data-plan", "1")
    expect(page.locator(".wo-alt")).to_contain_text("效果相同")
    page.goto(name + "optional_trade~1.2.3~0")
    expect(plan).to_have_attribute("data-plan", "2.3")
    expect(metrics).to_have_text(["48", "24", "0"])
    expect(conflict).to_have_count(0)
    expect(page.locator(".wo-alt")).to_contain_text("少消除 48 个越界项天")
    expect(page.locator(".wc-command code")).to_contain_text(
        "options/run.py --example C05 --remove 1 2 3"
    )
    page.locator(".wo-command summary").click()
    preserve.check()
    expect(page.locator(".wo-command code")).to_contain_text(
        "options/run.py --example C05 --candidates 1 2 3 --preserve-optional"
    )
    assert page.url.endswith("optional_trade~1.2.3~0~10")
    page.reload()
    expect(preserve).to_be_checked()
    expect(plan).to_have_attribute("data-plan", "1")
    expect(metrics).to_have_text(["0", "0", "0"])
    expect(page.locator(".wo-summary")).to_contain_text("2 个同等最优方案")
    expect(page.locator('[data-keep="2"]')).to_contain_text("保护可选权限")
    expect(page.locator('[data-keep="3"]')).to_contain_text("可以互换")
    fits(page)
    # Simulate a browser refusing a burst of History API edits.
    page.evaluate(
        """() => {
            history.replaceState = () => { throw new DOMException("Busy", "SecurityError"); };
        }"""
    )
    length = page.evaluate("history.length")
    page.locator('[data-keep="3"] [data-inspect-day]').click()
    expect(page).to_have_url(name + "optional_trade~1.3~4~10")
    assert page.evaluate("history.length") == length
    expect(page.locator(".wc-inspect h3")).to_contain_text("12/17")
    back.click()
    assert page.url.endswith("optional_trade~1.2.3~0~10")
    page.locator(".wo-alt button").click()
    expect(plan).to_have_attribute("data-plan", "3")
    expect(page.locator(".wc-result h2")).to_contain_text("没有新增缺口")
    back.click()
    expect(plan).to_have_attribute("data-plan", "1")
    page.locator('[data-keep="2"] [data-inspect-day]').click()
    expect(page.locator(".wc-inspect")).to_contain_text("失去可选")
    expect(back).to_be_visible()
    page.locator("[data-restart]").click()
    expect(back).to_have_count(0)
    expect(preserve).not_to_be_checked()
    page.reload()
    page.goto(name + "conflict_trade~1.2~0")
    expect(plan).to_have_attribute("data-plan", "")
    expect(metrics).to_have_text(["0", "0", "4"])
    expect(page.locator(".wo-alt")).to_contain_text("多失去 12 个可选项天")
    conflict.check()
    expect(plan).to_have_attribute("data-plan", "2")
    expect(metrics).to_have_text(["0", "12", "0"])
    assert page.url.endswith("conflict_trade~1.2~0~01")
    preserve.check()
    expect(metrics).to_have_text(["0", "0", "4"])
    assert page.url.endswith("conflict_trade~1.2~0~11")
    page.reload()
    expect(preserve).to_be_checked()
    expect(conflict).to_be_checked()
    expect(plan).to_have_attribute("data-plan", "")
    expect(page.locator(".wo-command code")).to_contain_text(
        "C06 --candidates 1 2 --preserve-optional --conflicts-first"
    )
    page.locator(".wo-summary [data-combination]").click()
    expect(page.locator(".wo-summary")).to_contain_text("没有勾选候选来源")
    expect(page.locator(".wc-selection :checked")).to_have_count(0)
    expect(page.locator(".wo-command code")).to_contain_text("--candidates --preserve-optional")
    back.click()
    fits(page)


def scale_options(page, exhaustive):
    parent = ROOT / "research/withdrawal_calendar/compact/order"
    cases = json.loads((parent / "results.json").read_bytes())["examples"]
    mixed = json.loads((parent / "mixed.json").read_bytes())["panels"]
    page.locator('.wc-nav a[href="#joint/calendar~scale"]').click()
    select = page.locator("[data-design]")
    expect(select).to_have_value("D08")
    expect(page.locator(".ws-days button")).to_have_count(14)
    expect(page.locator(".ws-specific")).to_contain_text("再撤 G16")
    page.locator('[data-daycheck="0"]').click()
    expect(page.locator(".ws-specific")).to_contain_text("12/13")
    page.locator(".ws-panel summary").click()
    for i, budget in enumerate(mixed[0]["budgets"]):
        cap = budget["cap"]
        page.locator(f'.ws-paired [data-scale="{cap}"]').click()
        keys = ["both", "source_only", "ordered_only", "neither"]
        expected = [f"{sum(row['budgets'][i][k] for row in mixed):,}次" for k in keys]
        expect(page.locator(".ws-paired dd")).to_have_text(expected)
        fits(page)
    for case in cases:
        select.select_option(case["id"])
        expect(page.locator(".ws-id")).to_contain_text(case["id"])
        for p in case["plans"]:
            if not exhaustive and p["preserve_optional"] and case["id"] not in ("D03", "D08"):
                continue
            page.locator("[data-keep]").set_checked(p["preserve_optional"])
            page.locator("[data-first]").set_checked(p["conflicts_first"])
            cells = page.locator(".ws-totals dd")
            c = p["choice"]
            counts = [f"{int(case['subsets']):,}"]
            if c:
                counts += [f"{int(c[k]):,}" for k in ("feasible_count", "optimal_count")]
                expect(page.locator(".ws-result .jr-row h3")).to_contain_text(
                    f"撤回 {c['remove_count']} 份" if c["remove_count"] else "全部保留"
                )
                expected = [
                    str(c["outside_removed_item_days"]) + "项天",
                    str(c["optional_lost_item_days"]) + "项天",
                    str(c["remaining_conflict_region_days"]) + "区天",
                    str(case["prior_item_days"]) + "项天",
                ]
                expect(page.locator(".ws-result .ws-stats dd")).to_have_text(expected)
            else:
                counts += ["未知", "未知"]
                expect(page.locator(".ws-refuse")).to_contain_text("无法给出建议")
                expect(page.locator(".ws-result")).to_have_count(0)
            expect(cells).to_have_text(counts)
            for i, order in enumerate(("source", "min_open")):
                m = p[order]
                label = f"{m['peak_states']:,}" if m["status"] == "exact" else "超过 8,192"
                expect(page.locator(".ws-method b").nth(i)).to_have_text(label)
                cli = (
                    "python3.12 -ISB research/withdrawal_calendar/compact/order/run.py "
                    f"--example {case['id']} --order {order} --max-states 8192"
                    + (" --preserve-optional" if p["preserve_optional"] else "")
                    + (" --conflicts-first" if p["conflicts_first"] else "")
                )
                assert page.locator(".ws-evidence code").nth(i).text_content() == cli
                if exhaustive and case["id"] in ("D06", "D07", "D08") and not i:
                    replay = subprocess.run(
                        [sys.executable, *cli.split()[1:]],
                        check=False,
                        cwd=ROOT,
                        capture_output=True,
                        timeout=30,
                    )
                    assert replay.returncode == (0 if m["status"] == "exact" else 2)
                    actual = json.loads(replay.stdout)
                    if m["status"] == "exact":
                        assert actual["recommended"]["remove"] == c["remove"]
                    else:
                        assert actual == m
            fits(page)
    select.select_option("D05")
    expect(page.locator(".ws-specific")).to_contain_text("连续覆盖 33 天")
    page.locator("[data-example]").click()
    expect(page.locator(".ws-specific")).to_contain_text("缺少 8 天覆盖")
    assert page.url.endswith("~D05~00~8192~11.19")
    page.reload()
    expect(page.locator(".ws-specific")).to_contain_text("12/24 至 12/31")
    page.locator('[data-edge="end"]').select_option("21")
    expect(page.locator(".ws-specific")).to_contain_text("重叠 2 天")
    page.locator('[data-edge="start"]').select_option("21")
    expect(page.locator(".ws-specific")).to_contain_text("次日接手")
    page.locator('.ws-cap [data-scale="8"]').click()
    expect(page.locator(".ws-result")).to_have_count(0)
    expect(page.locator(".ws-totals dd").last).to_have_text("未知")
    page.locator('.ws-cap [data-scale="32"]').click()
    expect(page.locator(".ws-totals dd").last).to_have_text("528")
    expect(page.locator('[data-edge="start"]')).to_have_value("21")
    page.locator(".ws-evidence summary").click()
    fits(page)
    if exhaustive:
        # Replay a corrupted count with the asset stamp recomputed.
        page.evaluate(
            "WITHDRAWAL_CALENDAR.data.scale.examples[4].plans[0].choice.optimal_count='529'"
        )
        raw = page.evaluate("JSON.stringify(WITHDRAWAL_CALENDAR.data)")
        page.evaluate("stamp => WITHDRAWAL_CALENDAR.stamp=stamp", _fingerprint(raw))
        page.goto(URI + "calendar~scale~D05")
        expect(page.locator(".jr-empty[role=alert]")).to_contain_text("快照不一致")
        page.reload()
        expect(page.locator(".ws-result")).to_be_visible()
        page.evaluate("WITHDRAWAL_CALENDAR.data.scale.examples[7].plans[0].days[13][0]=3")
        page.locator("[data-first]").click()
        expect(page.locator(".jr-empty[role=alert]")).to_contain_text("快照不一致")
        page.reload()
    page.goto(URI + "calendar")
    expect(page.locator(".wc-selection h2")).to_contain_text("C01")


def calendar(page, exhaustive):
    page.get_by_role("link", name="分段排期", exact=True).click()
    expect(page.locator(".wc-result h2")).to_contain_text("有 4 天缺少必需权限，最早 12/16")
    expect(page.locator('.wc-data [data-group="all"] td')).to_have_text(
        ["15,872", "9,181", "5,085", "5,752", "477", "8,493"]
    )
    expect(page.locator(".wc-choice").last.locator(".wc-ranges i")).to_have_text(
        ["12/13–12/15", "12/18–12/20", "12/23–12/24"]
    )
    detail = page.locator(".wc-inspect .wc-detail")
    expect(detail.first).to_contain_text("华东 · 查看经营汇总")
    expect(detail.first.locator("span")).to_have_text("交易总额（分）、订单总量、大区")
    page.locator("[data-nextgap]").click()
    expect(page.locator(".wc-inspect h3")).to_contain_text("12/18")
    expect(page.locator(".wc-inspect")).to_contain_text("有效来源 · G3")
    page.locator("[data-nextgap]").click()
    expect(page.locator(".wc-inspect h3")).to_contain_text("12/21")
    page.get_by_role("button", name="查看 2026-12-24", exact=True).click()
    assert page.url.endswith("calendar~renewal_gap~1.2~11")
    page.reload()
    expect(page.locator('[data-day="11"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".wc-inspect h3")).to_contain_text("12/24")
    page.locator('[data-source="1"]').click()
    expect(page.locator(".wc-result h2")).to_contain_text("没有新增缺口")
    page.reload()
    expect(page.locator('[data-source="1"]')).not_to_be_checked()
    expect(page.locator('[data-source="2"]')).to_be_checked()
    page.locator("[data-restart]").click()
    expect(page.locator(".wc-inspect h3")).to_contain_text("12/16")
    assert page.url.endswith("calendar~renewal_gap~1.2~3")
    assert sum(len(e["trials"]) for e in CALENDAR["examples"]) == 28
    for case in CALENDAR["examples"]:
        page.locator(f'.wc-nav a[href="#joint/calendar~{case["kind"]}"]').click()
        expect(page.locator(".wc-selection h2")).to_contain_text(case["id"])
        assert (
            page.locator("[data-source]:checked").evaluate_all(
                "boxes => boxes.map(b => +b.dataset.source)"
            )
            == case["focus"]
        )
        if case["id"] == "C03":
            expect(detail.first).to_contain_text("华北 · 查看经营汇总")
            page.locator('[data-day="8"]').click()
            expect(detail.first.locator(":scope > div")).to_have_text("无")
            expect(detail.nth(1)).to_contain_text("华北 · 查看经营汇总")
            page.locator('[data-day="4"]').click()
            expect(page.locator(".wc-inspect h3")).to_contain_text("当天无任务")
            page.locator("[data-restart]").click()
        page.locator(".wc-command summary").click()
        for trial in case["trials"]:
            if exhaustive or trial["remove"] == case["focus"]:
                calendar_trial(page, case, trial)
        fits(page)
    calendar_options(page)
    scale_options(page, exhaustive)
    custom_calendar(page, exhaustive)
    for suffix in (
        "unknown",
        "scale~D05~00~8192~00.33",
        "scale~D05~02",
        "scale~D05~00~8~11.12~33",
        "scale~D07~00~8~1.2",
        "scale~D06~10~8193",
        "scale~constructor",
        "renewal_gap~1.1~0",
        "renewal_gap~2.1~0",
        "handoff~1~12",
        "optional_trade~1.2~0~11",
        "conflict_trade~1.2~0~01~bad",
        "renewal_gap~1.2~0~10",
        "conflict_trade~1.2~0~2",
        "custom~00000.11111.00000",
        "custom~11111.01111.00000",
        "custom~11111.11111.12345",
    ):
        page.goto(URI + "calendar~" + suffix)
        expect(page.locator(".jr-empty")).to_contain_text("排期链接无效")
        expect(page.locator(".wc-work, .wc-data")).to_have_count(0)
    if exhaustive:
        calendar_mismatches(page)
    page.get_by_role("link", name="全员对照", exact=True).click()
    expect(page.locator(".jr-steps strong")).to_have_text(["5,000", "4,501", "880", "813"])


def calendar_mismatches(page):
    def stopped():
        expect(page.locator(".jr-empty[role=alert]")).to_contain_text("快照不一致")
        expect(page.locator(".wc-work, .wc-data")).to_have_count(0)

    for edit in ("stamp", "trial", "totals", "overlap"):
        page.evaluate(
            """edit => {
              const c = window.WITHDRAWAL_CALENDAR;
              if (edit === 'stamp') c.stamp++;
              if (edit === 'trial') c.data.examples[3].trials[1].lost_item_days++;
              if (edit === 'totals') c.data.control.all.last_end.missed++;
              if (edit === 'overlap') c.data.overlap.subsets++;
            }""",
            edit,
        )
        if edit != "stamp":
            # Exercise the independent recomputation even with a matching asset stamp.
            raw = page.evaluate("JSON.stringify(window.WITHDRAWAL_CALENDAR.data)")
            page.evaluate("stamp => window.WITHDRAWAL_CALENDAR.stamp = stamp", _fingerprint(raw))
        page.goto(URI + "calendar~handoff")
        stopped()
        page.reload()
        expect(page.locator(".wc-selection h2")).to_contain_text("C02")
        page.goto(URI + "calendar")
        expect(page.locator(".wc-selection h2")).to_contain_text("C01")
    # A changed projection must also invalidate an already displayed result.
    page.evaluate("window.WITHDRAWAL_CALENDAR.data.examples[0].grants[0].end--")
    page.locator('[data-day="6"]').click()
    stopped()
    page.reload()
    expect(page.locator(".wc-selection h2")).to_contain_text("C01")
    page.get_by_role("link", name="自定五天", exact=True).click()
    expect(page.locator(".wc-custom")).to_be_visible()
    page.evaluate("window.WITHDRAWAL_CALENDAR.data.control.all.schedules++")
    page.locator('[data-pos="2-1"]').click()
    stopped()
    page.reload()
    expect(page.locator(".wc-custom")).to_be_visible()


def mismatches(page):
    # Keep the saved projections intact but make the live model disagree on the recheck day.
    page.evaluate(
        """() => {
          const original = window.JointReview;
          window.JointReview = {...original, inspect(...args) {
            const r = original.inspect(...args);
            if (r.id === 'S02375') {
              const t = r.trials.find(t => t.remove.join() === '1,2');
              t.impact[0].start = 0;
            }
            return r;
          }};
        }"""
    )
    page.goto(URI + "race~optional~AB~revision_term")
    alert = page.locator(".jr-empty[role=alert]")
    expect(alert).to_contain_text("快照不一致")
    expect(page.locator(".jr-final")).to_have_count(0)
    for edit in (
        "JOINT_COMMIT.trials.find(t=>t.case==='delayed' && t.method==='revision_today').recheck=45",
        "JOINT_COMMIT.trials[0].preview[0]=1",
        "JOINT_COMMIT.summary.revision_term.restarts=8",
        "JOINT_COMMIT.server+=1",
    ):
        page.reload()
        expect(page.locator(".jr-final")).to_be_visible()
        page.evaluate(edit)
        page.locator('[data-policy="serial"]').click()
        expect(alert).to_contain_text("快照不一致")
        expect(page.locator(".jr-final, .jr-benchmark")).to_have_count(0)
    page.reload()
    page.get_by_role("link", name="全员对照", exact=True).click()
    expect(page.locator(".jr-panel-result")).to_be_visible()
    page.evaluate("JOINT_TRANSFER.grid.largest_gap.trials[0].lost_item_days=1")
    page.locator('[data-variant="exact"]').click()
    expect(alert).to_contain_text("快照不一致")
    expect(page.locator(".jr-panel-result")).to_have_count(0)


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--browser", choices=("chrome", "chromium", "firefox", "webkit"), default="chrome"
    )
    args = parser.parse_args()
    check_stamps()
    with sync_playwright() as pw:
        browser = (
            pw.chromium.launch(channel="chrome", headless=True)
            if args.browser == "chrome"
            else getattr(pw, args.browser).launch(headless=True)
        )
        for width in (1440, 1032, 820, 390, 320):
            page = browser.new_page(viewport={"width": width, "height": 920}, offline=True)
            errors = []
            page.on("pageerror", lambda exc, log=errors: log.append(str(exc)))
            page.on(
                "request",
                lambda req, log=errors: log.append(req.url) if req.url.startswith("http") else None,
            )
            page.set_default_timeout(6000)
            scenario(page)
            choices(page)
            two_sessions(page, width == 1440)
            study(page)
            calendar(page, width == 1440)
            if width == 1440:
                mismatches(page)
            assert not errors, errors
            page.close()
            print(
                f"{width}px: selection, reload, exclusions, export, commit, transfer, calendar and eight scale cases OK"
            )
        browser.close()


if __name__ == "__main__":
    run()
