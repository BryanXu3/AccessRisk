"""Check all projection cells and monthly delivery paths in Chrome, without sending business data."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_governance_web import PAGE, WEB, layout, server

START = "#fields/daily-east-normal-63"
ROWS = "#fields/month-east-normal-49-rows-swap"
LIVE = "http://127.0.0.1:18860/governance.html"
WIDTHS = (1600, 1440, 1280, 1040, 960, 876, 800, 610, 430, 390, 360, 320)


def read(name, label):
    content = (WEB / f"{name}-trials-data.js").read_text()
    return json.loads(content.removeprefix(f"window.{label}_TRIALS = ").removesuffix(";\n"))


def field_grid(page, data):
    checked = 0
    for case in data["cases"]:
        page.locator(f'[data-task="{case["task"]}"]').click()
        page.select_option("#ft-region", case["region"])
        page.select_option("#ft-mode", case["mode"])
        cells = page.locator(".ft-matrix button").evaluate_all(
            """cells => cells.map(c => [+c.dataset.cell,c.className,c.getAttribute('aria-label')])"""
        )
        assert len(cells) == 64 and sorted(row[0] for row in cells) == list(range(64))
        for mask, css, name in cells:
            record = case["trials"][mask]
            state = "fit" if record["admit"] else "over" if record["ok"] else "fail"
            assert css == "ft-" + state and name, (mask, css)
            checked += 1
        legend = [int(n) for n in page.locator(".ft-legend b").all_text_contents()]
        a, b = case["safe"], case["passed"]
        assert legend == [a, b - a, 64 - b]
        assert (
            sorted(page.locator("[data-min]").evaluate_all("els => els.map(el => +el.dataset.min)"))
            == case["minima"]
        )
        selected = case["ceiling"]
        page.click(f'[data-cell="{selected}"]')
        fields = page.locator(".ft-field input:checked").evaluate_all("els=>els.map(e=>+e.value)")
        assert sum(fields) == selected
        assert page.url.endswith(
            f"#fields/{case['task']}-{case['region']}-{case['mode']}-{selected}"
        )
        item = case["trials"][selected]
        facts = page.locator(".ft-checks dd").all_text_contents()
        assert ("相符" in facts[0]) == item["ok"]
        assert ("越区" in facts[1]) == bool(item["leaked"])
        assert ("原值" in facts[2]) == bool(item["raw"])
        assert facts[-1] == "未超出"
        assert page.inner_text("#ft-heading") in page.inner_text("#ft-cursor")
    assert checked == 2048


def monthly(page, data):
    for region in data["regions"]:
        page.select_option("#ft-region", region)
        for mode in data["modes"]:
            page.select_option("#ft-row-mode", mode)
            group = [c for c in data["cases"] if c["region"] == region and c["mode"] == mode]
            assert len(group) == 3
            rendered = page.locator(".ft-path").evaluate_all(
                """cards => cards.map(el=>({
                path:el.dataset.path,
                flow:[...el.querySelectorAll('.ft-flow b')].map(b=>+b.textContent),
                note:el.querySelector('.ft-issues').textContent,
                tag:el.querySelector('.ft-badge').textContent
                }))"""
            )
            assert len(rendered) == 3
            for row in group:
                [observed] = [ui for ui in rendered if ui["path"] == row["path"]]
                assert observed["flow"] == [row["received"], row["sent"]]
                assert (observed["tag"] == "符合要求") == row["admit"]
                assert (observed["tag"] != "输出不符") == row["matched"]
                for field, label in [
                    ("foreign", "越区"),
                    ("settled", "结清"),
                    ("raw", "完整账号"),
                    ("missing", "漏取"),
                ]:
                    count = row[field]
                    assert (label in observed["note"]) == bool(count)
                    if count:
                        assert f"{label} {count}" in observed["note"]
            assert page.url.endswith("-rows-" + mode)


def path_tests(page, app):
    page.goto(app + START)
    expect(page.locator("#ft-heading")).to_contain_text("多返回 4 列")
    page.click('[data-preset="17"]')
    expect(page.locator("#ft-heading")).to_contain_text("符合")
    page.click('[data-task="month"]')
    expect(page.locator("#ft-why")).to_contain_text("缺少账号尾号")
    page.locator('.ft-field [value="32"]').focus()
    page.keyboard.press("Space")
    expect(page.locator("#ft-heading")).to_contain_text("仍多取 1 笔")
    page.click("#ft-rows-link")
    expect(page.locator(".ft-boundary")).to_be_focused()
    expect(page.locator("#ft-runways .ft-safe")).to_have_count(2)
    page.click("#ft-swap")
    page.wait_for_url(app + ROWS)
    page.reload()
    expect(page.locator("#ft-row-mode")).to_have_value("swap")
    expect(page.locator(".ft-boundary")).to_be_in_viewport()
    expect(page.locator('[data-path="before"]')).to_contain_text("结清 1 笔 · 漏取 1 笔")
    page.click("#ft-swap")
    page.click('[data-min="45"]')
    assert page.url.endswith("#fields/month-east-normal-45")
    expect(page.locator("#ft-heading")).to_contain_text("多返回 2 列")
    page.select_option("#ft-mode", "delta_fault")
    expect(page.locator("#ft-heading")).to_contain_text("能对账")
    page.click('[data-cell="49"]')
    expect(page.locator("#ft-heading")).to_contain_text("底账不符")
    page.click("#ft-try")
    expect(page.locator("#ft-mode")).to_have_value("normal")
    page.locator('[data-cell="49"]').focus()
    page.keyboard.press("Control+Home")
    expect(page.locator('[data-cell="0"]')).to_be_focused()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowRight")
    expect(page.locator('[data-cell="17"]')).to_be_focused()
    expect(page.locator("#ft-heading")).to_contain_text("不足")
    page.keyboard.press("Control+End")
    expect(page.locator('[data-cell="63"]')).to_be_focused()
    page.click('[data-task="daily"]')
    page.click("[data-continue]")
    assert page.url.endswith("#fields/month-east-normal-17")
    page.click('a[href="#map/reconciliation.delta_minor"]')
    expect(page.locator(".emap-title h1")).to_contain_text("差额")
    page.go_back()
    expect(page.locator("#ft-count")).to_contain_text("2 / 6")
    page.goto(app + "#map/reconciliation.account_tail")
    page.click('.emap-change[href^="#fields"]')
    page.wait_for_url(app + START)
    page.goto(app + "#research")
    page.click('#work a[href^="#fields"]')
    expect(page.locator("#ft-region")).to_have_value("east")
    page.goto(app + "#fields/month-east-normal-64")
    page.wait_for_url(app + START)
    expect(page.locator("#ft-count")).to_have_text("6 / 6 列")


def sizes(page, shots):
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 840})
        page.click('[data-task="month"]')
        page.click('[data-preset="49"]')
        page.select_option("#ft-row-mode", "swap")
        layout(page)
        cuts = page.evaluate("""()=>[...document.querySelectorAll(
          '.ft-matrix th, .ft-matrix td,.ft-label, .ft-path, .ft-field, .ft-tools label, '+
          '.ft-boundary, .ft-flow,.ft-grid, .ft-foot,.ft-checks,.ft-legend,.ft-picks,.ft-task'
        )].filter(el=>el.clientWidth && el.scrollWidth>el.clientWidth+2)
        .map(el=>[el.className,el.clientWidth,el.scrollWidth])""")
        assert not cuts, (width, cuts)
        assert page.locator("#ft-mini").is_visible() == (width <= 875)
        expect(page.locator(".ft-row-info")).to_contain_text("换了一笔")
        if shots and width in (1440, 1040, 390, 320):
            shots.mkdir(parents=True, exist_ok=True)
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(path=shots / f"fields-{width}.png", full_page=True)
    page.set_viewport_size({"width": 1440, "height": 940})


def corruptions(page):
    for modification in [
        "f.cases[0].trials[17].admit=false",
        "f.cases[0].trials[32].raw=9",
        "f.cases[0].trials.reverse()",
        "f.cases[5].minima=[63]",
        "f.cases[0].trials[63].extracted='DO_NOT_RENDER'",
        "f.cases[0].region='south'",
        "f.summary.safe--",
        "r.cases[1].admit=false",
        "r.cases[13].missing=0",
        "r.cases[17].raw=1",
        "r.cases[23].sent=9",
        "r.cases[32].path='unknown'",
        "r.summary.admitted=0",
        "r.cases.pop()",
    ]:
        page.evaluate(
            "()=>{const f=window.FIELD_TRIALS, r=window.ROW_TRIALS;"
            + modification
            + ";location.hash='fields/daily-east-normal-12'}"
        )
        retry = page.locator('[data-op="retry-fields"]')
        expect(retry).to_be_visible()
        expect(page.locator("#work")).not_to_contain_text("DO_NOT_RENDER")
        expect(page.locator(".ft-path,.ft-field")).to_have_count(0)
        retry.click()
        expect(page.locator("#ft-count")).to_have_text("2 / 6 列")
        page.click('[data-preset="63"]')


def verify(browser, app, field, rows, folder):
    errors = []
    page = browser.new_page(
        offline=app == PAGE, reduced_motion="reduce", viewport={"width": 1440, "height": 920}
    )
    page.set_default_timeout(6500)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda res: errors.append(res.status) if res.status >= 400 else None)

    def guard(route):
        req = route.request
        if req.method == "GET" and req.url.startswith(app.rsplit("/", 1)[0] + "/"):
            route.continue_()
        else:
            errors.append((req.url, req.method))
            route.abort()

    page.route("**/*", guard)
    page.goto(app + START)
    expect(page.locator("#ft-heading")).to_be_visible()
    field_grid(page, field)
    monthly(page, rows)
    path_tests(page, app)
    sizes(page, folder)
    corruptions(page)
    page.close()
    assert not errors, errors
    print(
        app,
        "2048 field cells, 60 row paths, 12 widths, keyboard, history and 14 malformed samples passed.",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run without -O to enable assertions")
    field = read("field", "FIELD")
    rows = read("row", "ROW")
    with sync_playwright() as driver, server() as base:
        browser = driver.chromium.launch(channel="chrome")
        try:
            verify(browser, PAGE, field, rows, args.screenshots)
            verify(browser, base + "/governance.html", field, rows, None)
            if args.live:
                verify(browser, LIVE, field, rows, None)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
