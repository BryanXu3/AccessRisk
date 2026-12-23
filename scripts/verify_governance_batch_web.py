"""Check the offline batch desk, including the independently expanded removal paths."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "web/governance.html").as_uri()
WIDTHS = (1440, 1280, 390, 320)


def load():
    data = (ROOT / "web/governance-batch-data.js").read_text(encoding="utf-8")
    assert data.startswith("window.GOVERNANCE_BATCH = ")
    return json.loads(data.split(" = ", 1)[1].strip().removesuffix(";"))


def fits(page):
    width = page.viewport_size["width"]
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
    bad = page.locator(".gb :is(button, select, input, h2, p, label, summary)").evaluate_all(
        """items => items.filter(el => {
          const r=el.getBoundingClientRect();
          return r.width && r.height && (r.left < -1 || r.right>innerWidth+1)
        }).map(el=>el.tagName+':'+el.innerText.slice(0,35))"""
    )
    assert not bad, (width, bad[:3])


def count_rows(page, amount):
    expect(page.locator(".gb-result")).to_have_text(f"{amount:,} 人")
    expect(page.locator("[data-person]")).to_have_count(min(amount, 8))
    if not amount:
        expect(page.locator(".gb-right .gb-placeholder")).to_be_visible()


def check_roster(page, data):
    count_rows(page, data["totals"]["people"])
    assert page.locator("[data-person]").count() < len(data["people"])
    for key, count in data["priorities"].items():
        page.locator(f"[data-priority='{key}']").click()
        count_rows(page, count)
    page.locator("[data-priority='']").click()
    for key, count in data["flags"].items():
        page.locator("[data-filter=flag]").select_option(key)
        count_rows(page, count)
    page.locator("[data-filter=flag]").select_option("")
    person = data["people"][0]
    search = page.locator("[data-filter=q]")
    search.fill(person["id"].lower())
    count_rows(page, 1)
    expect(page.locator(".gb-name h2")).to_have_text(person["id"])
    search.fill("<b>不存在的编号</b>")
    count_rows(page, 0)
    page.locator(".gb-list-head [data-gb=clear]").click()
    count_rows(page, data["totals"]["people"])
    page.locator("[data-gb=more]").click()
    rows = data["people"]
    for key in ("dept", "job", "region", "status"):
        page.locator(f"[data-filter={key}]").select_option(person[key])
        rows = [row for row in rows if row[key] == person[key]]
        count_rows(page, len(rows))
    page.locator(".gb-list-head [data-gb=clear]").click()
    page.locator("[data-filter=source]").select_option("both")
    count_rows(page, sum(len({g["via"] for g in r["grants"]}) == 2 for r in data["people"]))
    page.locator(".gb-list-head [data-gb=clear]").click()
    page.locator("[data-filter=post]").select_option("multi")
    count_rows(
        page,
        sum(sum(p["start"] <= 0 < p["end"] for p in r["posts"]) >= 2 for r in data["people"]),
    )
    page.locator(".gb-list-head [data-gb=clear]").click()
    for key, expected in (("duration", 60), ("goal", 3), ("task", 6)):
        page.locator("[data-filter=plan]").select_option(key)
        count_rows(page, expected)
        if key == "duration":
            expect(page.locator(".gb-impact")).to_contain_text("当日无新增损失")
            page.locator("[data-page-step='1']").click()
            expect(page.locator(".gb-impact")).to_contain_text("当日无新增损失")
        else:
            expect(page.locator(".gb-preflight")).to_contain_text(
                "直接补齐会产生职责冲突" if key == "goal" else "排班要求互斥"
            )
    page.locator(".gb-list-head [data-gb=clear]").click()
    page.locator("[data-gb=more]").click()
    # The duration and system predicates must apply to the very same system.
    for system in ("oms", "finance", "bi"):
        page.locator("[data-filter=system]").select_option(system)
        for days in (30, 60, 90, 180, 365):
            page.locator("[data-filter=days]").select_option(str(days))
            hits = sum(
                any(
                    s["system"] == system
                    and min(s["days"], s["coverage"]) >= days
                    and (s["age"] is None or s["age"] >= days)
                    for s in r["login_systems"]
                )
                for r in data["people"]
            )
            count_rows(page, hits)
            if hits:
                expect(page.locator(".gb-account.gb-checked")).to_have_count(1)
    page.locator(".gb-list-head [data-gb=clear]").click()
    page.locator("[data-page-step='1']").click()
    expect(page.locator(".gb-pager input")).to_have_value("2")
    last_page = (len(data["people"]) + 7) // 8
    page.locator(".gb-pager input").fill(str(last_page))
    page.locator(".gb-pager input").press("Enter")
    expect(page.locator("[data-page-step='1']")).to_be_disabled()
    page.locator("[data-page-step='-1']").click()
    expect(page.locator(".gb-pager input")).to_have_value(str(last_page - 1))
    page.locator(".gb-list-head [data-gb=clear]").click()


def check_periods(page):
    page.goto(PAGE + "#batch/S00130")
    expect(page.locator(".gb-preflight")).to_contain_text("排班要求互斥")
    page.locator("[data-lens=remove]").click()
    page.locator("[data-grant]").select_option("1")
    expect(page.locator(".gb-span")).to_have_count(2)
    expect(page.locator(".gb-impact")).to_contain_text("共影响 2 天")
    expect(page.locator(".gb-impact")).to_contain_text("涉及 10 项")
    page.goto(PAGE + "#batch/S00116")
    expect(page.locator(".gb-impact")).to_contain_text("2027-01-27")
    # Alter a future day in the browser copy only, keeping both day-zero counts unchanged.
    page.evaluate("""() => {
        const row = window.GOVERNANCE_BATCH.people.find(r=>r.id==='S00116');
        row.grants[0].impact[0].start--;
    }""")
    page.locator("[data-lens=remove]").click()
    expect(page.locator(".gb-reading")).to_contain_text("目录与试算快照不一致")
    expect(page.locator(".gb-sim")).to_have_count(0)
    page.reload()
    expect(page.locator(".gb-impact")).to_contain_text("2027-01-27")


def check_width(page, data, width, folder):
    page.set_viewport_size({"width": width, "height": 980 if width > 500 else 846})
    page.goto(PAGE + "#batch")
    expect(page.locator(".gb-list")).to_be_visible()
    page.evaluate("window.scrollTo(0,0)")

    def capture(name):
        fits(page)
        if folder:
            page.wait_for_timeout(90)
            page.screenshot(path=folder / f"batch-{name}-{width}.png", animations="disabled")

    capture("initial")
    for name in (
        "majority",
        "frequent",
        "seasonal",
        "multi",
        "moved",
        "group",
        "left",
        "mixed",
        "duration",
        "goal",
    ):
        item = page.locator(f"[data-example={name}]")
        item.focus()
        page.keyboard.press("Enter")
        expect(item).to_have_attribute("aria-pressed", "true")
        if name != "mixed":
            expect(page.locator(".gb-name h2")).to_have_text(data["examples"][name])
        current = page.locator(".gb-name h2").inner_text()
        row = next(r for r in data["people"] if r["id"] == current)
        if name == "frequent":
            assert f"{row['login_30d']} 天" in page.locator(".gb-reading").inner_text()
            capture("systems")
        if name == "multi":
            expect(page.locator(".gb-post")).to_have_count(len(row["posts"]))
            capture("posts")
        if name == "mixed":
            values = page.locator(".gb-sim .gb-key b").all_text_contents()
            assert min(int(x.split()[0]) for x in values[:2]) > 0
            capture("mixed")
        if name == "duration":
            assert current == "S00116"
            card = page.locator(".gb-impact")
            for value in ("2027-01-27", "2027-02-11", "15 天", "3 项", "华南", "G2 组授权"):
                expect(card).to_contain_text(value)
        if name == "goal":
            assert current == "S00829"
            expect(page.locator(".gb-preflight")).to_contain_text("华南")
            expect(page.locator(".gb-preflight")).to_contain_text("已有付款发起权限")
            expect(page.locator(".gb-preflight")).to_contain_text("直接补齐会产生职责冲突")
        if name in ("duration", "goal") and folder:
            page.locator(".gb-right").screenshot(path=folder / f"batch-{name}-{width}.png")
        for lens in ("path", "remove", "activity", "evidence"):
            page.locator(f"[data-lens={lens}]").click()
            fits(page)
            if lens == "remove":
                for i, grant in enumerate(row["grants"]):
                    page.locator("[data-grant]").select_option(str(i))
                    expected = [f"{grant[k]} 项" for k in ("remaining", "lost")]
                    assert page.locator(".gb-sim .gb-key b").all_text_contents()[:2] == expected
                    windows = grant["impact"] or []
                    expect(page.locator(".gb-span")).to_have_count(len(windows))
                    if name == "duration" and i == 1:
                        expect(page.locator(".gb-reading")).to_contain_text(
                            "本次移除未新增任务缺口"
                        )
                    fits(page)
            if lens == "activity":
                expect(page.locator(".gb-account")).to_have_count(len(row["login_systems"]))
        if width < 960:
            page.locator("[data-gb=return]").click()
            expect(page.locator("[data-person][aria-pressed=true]")).to_be_focused()
    page.locator("[data-gb=study]").click()
    capture("study")
    expect(page.locator(".gb-desk")).to_be_hidden()
    estate = data["evaluation"]
    expect(page.locator(".gb-study")).to_contain_text("4,884 次")
    expect(page.locator(".gb-study")).to_contain_text("60 次当日无损")
    for key in ("peer", "login", "action_idle", "system_login", "boundary"):
        found = estate["methods"][key]["tp"]
        assert f"{found:,} / {estate['positive']:,}" in page.locator(".gb-study").inner_text()
    page.locator("[data-gb=close-study]").first.click()
    expect(page.locator(".gb-desk")).to_be_visible()
    page.locator(".gb-name a").click()
    target = page.url.split("#")[-1]
    assert target.startswith("batch/S")
    page.reload()
    expect(page.locator(".gb-name h2")).to_have_text(target.split("/")[1])
    page.goto(PAGE + "#batch/S00000")
    expect(page.locator(".gb-invalid")).to_be_visible()
    page.goto(PAGE + "#batch")
    expect(page.locator(".gb-invalid")).to_be_hidden()
    page.locator("[data-gb=more]").click()
    fits(page)
    page.locator("[data-gb=more]").click()
    print(f"Batch at {width}px passed.", flush=True)


def run(folder):
    data = load()
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(offline=True, reduced_motion="reduce")
        page.set_default_timeout(4000)
        errors, network = [], []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on(
            "request",
            lambda req: network.append(req.url) if not req.url.startswith("file:") else None,
        )
        page.goto(PAGE + "#request/wide")
        expect(page.locator("#gov-case")).to_be_visible()
        assert page.evaluate("typeof window.GOVERNANCE_BATCH") == "undefined"
        page.locator("[data-page=batch]").click()
        expect(page.locator(".gb-desk")).to_be_visible()
        check_roster(page, data)
        check_periods(page)
        for width in WIDTHS:
            check_width(page, data, width, folder)
        page.goto(PAGE + "#inventory/unused")
        expect(page.locator(".gb")).to_have_count(0)
        page.goto(PAGE + "#batch")
        expect(page.locator(".gb-desk")).to_be_visible()
        page.evaluate("""() => {
          const d = window.GOVERNANCE_BATCH;
          window.GOVERNANCE_BATCH={...d,schema:"unknown"};
          window.renderGovernanceBatch(document.getElementById("work"));
          window.GOVERNANCE_BATCH=d;
        }""")
        expect(page.locator(".gb [role=alert]")).to_be_visible()
        page.evaluate("window.renderGovernanceBatch(document.getElementById('work'))")
        count_rows(page, data["totals"]["people"])
        assert not errors and not network, (errors, network)
        browser.close()
    print("Offline batch desk passed. No network requests.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True, parents=True)
    run(args.screenshots)
