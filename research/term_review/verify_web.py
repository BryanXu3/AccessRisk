"""Exercise the offline review desk and a local, intercepted HTTPS copy with Playwright."""

import argparse
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

from playwright.sync_api import Error, expect, sync_playwright

HERE = Path(__file__).resolve().parent
WEB = HERE.parents[1] / "web"
URL = (WEB / "term.html").as_uri()
WIDTHS = (320, 360, 390, 430, 640, 741, 768, 811, 855, 1024, 1031, 1280, 1440)
DEMO = "https://accessrisk.invalid/"


def fit(page, widths):
    for width in widths:
        page.set_viewport_size({"width": width, "height": 850})
        overflow = page.evaluate("""() => {
          const bad = [];
          if (document.documentElement.scrollWidth > innerWidth + 1) bad.push('document');
          for (const el of document.querySelectorAll(
            '.bar, .ticket summary, .task, .desk, .desk table, .desk header, #dates, #steps li, .profile'
          )) {
            const box = el.getBoundingClientRect();
            if (box.width && (box.left < -1 || box.right > innerWidth + 1 ||
                el.clientWidth && el.scrollWidth > el.clientWidth + 2)) bad.push(el.tagName);
          }
          return bad;
        }""")
        assert not overflow, (page.url, width, overflow)


def export(page, filename, *required):
    with page.expect_download() as download:
        page.locator("#export").click()
    result = download.value
    assert result.suggested_filename == filename
    text = result.path().read_text(encoding="utf-8-sig")
    assert all(s in text for s in required), (filename, required)
    result.delete()
    return text


def navigate(page):
    page.goto(URL + "#T01/1")
    expect(page.locator("#title")).to_contain_text("华南接单")
    expect(page.locator("#verdict")).to_contain_text("收回 2 项，保留 4 项")
    page.locator(".ticket summary", has_text="W13").click()
    expect(page.locator(".ticket[open] p")).to_contain_text("查看看板")
    page.locator('[data-key="B.view"] button').click()
    expect(page.locator("#source-B-view")).to_contain_text("W13 华南看板核数")
    page.locator("#all").click()
    expect(page.locator("[data-key]")).to_have_count(10)
    page.locator("#all").click()
    text = export(page, "AccessRisk-T01-2026-12-31.txt", "W12", "W13", "公司范围改为华东")
    assert "退出华南查看团队" not in text
    page.locator('[data-point="2"]').click()
    expect(page.locator("#probe")).to_be_visible()
    expect(page.locator('#probe a[href="settle.html"]')).to_be_visible()
    export(
        page, "AccessRisk-T01-2027-01-02.txt", "Grafana 现场回读", "退出华南查看团队", "账号 GET"
    )
    page.go_back()
    expect(page.locator("#verdict time")).to_have_text("2026-12-31")
    page.go_forward()
    expect(page.locator("#verdict time")).to_have_text("2027-01-02")
    page.locator('[data-point="2"]').press("ArrowLeft")
    expect(page).to_have_url(URL + "#T01/1")
    expect(page.locator("#probe")).to_be_hidden()
    page.locator('#cases a[data-case="T06"]').click()
    expect(page.locator("#guard")).to_contain_text("旧方案失效")
    page.locator("#guard summary").click()
    expect(page.locator("#guard ol")).to_contain_text("退出华南查看团队")
    expect(page.locator("#steps")).not_to_contain_text("退出华南查看团队")
    export(page, "AccessRisk-T06-2026-12-30.txt", "旧方案", "仅供对照", "公司范围改为华东")
    page.set_viewport_size({"width": 390, "height": 844})
    page.select_option("#case-picker", "T03")
    expect(page.locator('[data-key="B.view"]')).to_contain_text("W32")
    expect(page.locator('[data-key="B.view"]')).to_contain_text("W33")
    page.locator('[data-point="1"]').click()
    expect(page.locator('[data-key="B.view"] .advice')).to_have_text("保留")
    expect(page.locator('[data-key="B.view"] s')).to_have_text("W32")
    page.select_option("#case-picker", "T11")
    expect(page.locator("#steps li")).to_have_count(3)
    page.locator("#steps summary").nth(1).click()
    expect(page.locator("#steps details[open]")).to_contain_text("职责冲突")
    fit(page, WIDTHS)
    page.locator('#cases a[data-case="T08"]').click()
    expect(page.locator("#rights .advice.blocked")).to_have_text(["冲突", "冲突"])
    page.locator('#cases a[data-case="T09"]').click()
    expect(page.locator("#status")).to_have_text("暂缓复核")
    expect(page.locator("#steps li")).to_have_count(0)
    page.locator('#cases a[data-case="T14"]').click()
    expect(page.locator('[data-key="A.pool"] .advice')).to_have_text("附带")
    page.goto(URL + "#invalid/100")
    expect(page).to_have_url(URL + "#T01/1")


def calendar(page):
    source = page.evaluate("window.TERM_REVIEW")
    count = 0
    for case in source["cases"]:
        for n, point in enumerate(case["points"]):
            count += 1
            page.evaluate("hash => location.hash = hash", f"#{case['id']}/{n}")
            expect(page.locator("#case-picker")).to_have_value(case["id"])
            expect(page.locator("#date-picker")).to_have_value(str(n))
            expect(page.locator("#verdict time")).to_have_text(point["date"])
            expect(page.locator("#reason")).to_have_text(point["reason"])
            expect(page.locator("#steps li")).to_have_count(len(point["steps"]))
            assert page.locator("#guard").is_visible() == bool(point["guard"])
            assert page.locator("#probe").is_visible() == bool(point["probe"])
            if point["before"]:
                expect(page.locator("#baseline")).to_contain_text("双系统实测")
            else:
                expect(page.locator("#baseline")).to_contain_text("配置待核")
            for i, step in enumerate(point["steps"]):
                expect(page.locator("#steps li").nth(i)).to_contain_text(step["change"])
            if probe := point["probe"]:
                rows = page.locator("#probe tbody tr").evaluate_all(
                    "rows => rows.map(r => [...r.cells].map(cell => cell.textContent))"
                )
                assert len(rows) == len(probe["samples"])
                for cells, s in zip(rows, probe["samples"], strict=True):
                    assert float(cells[0].removesuffix(" ms")) == s["ms"]
                    assert cells[1:] == [str(s["get"]), "搜到" if s["listed"] else "未搜到"]
            fit(page, (320, 390, 820, 1280))
    assert count and len(source["cases"]) >= 14
    return count


def local_data():
    report = subprocess.check_output(
        [sys.executable, "-ISB", HERE / "run.py", "--input", HERE / "roster.json"]
    )
    return json.loads(report)


def invalid_inputs(data):
    yield b"{}"
    yield (HERE / "roster.json").read_bytes()
    yield b" " * (3 * 1024 * 1024 + 1)
    yield b"\xff"
    yield b'{"schema":"wrong",' + json.dumps(data).encode()[1:]
    for change in (
        lambda row: row.update(erp=""),
        lambda row: row.update(board=data["cases"][1]["board"].lower()),
        lambda row: row.update(extra="unexpected"),
        lambda row: row["tickets"][0].update(start="2026-02-30"),
        lambda row: row["points"][1].update(active=["missing"]),
        lambda row: row["points"][1].update(allowed=["B.unknown"]),
        lambda row: row["points"][1].update(expired=[]),
        lambda row: row["points"][1].update(
            guard={"status": "stale", "reason": "x", "old_steps": []}
        ),
        lambda row: row["points"][1].update(probe={"outcome": "confirmed"}),
    ):
        bad = deepcopy(data)
        change(bad["cases"][0])
        yield json.dumps(bad).encode()


def local_files(page):
    page.goto(URL + "#T01/2")
    page.locator("#local summary").click()
    data = local_data()
    input_box = page.locator('#local input[type="file"]')

    def load(raw):
        input_box.set_input_files(
            {"name": "report.json", "mimeType": "application/json", "buffer": raw}
        )
        expect(page.locator("#choose")).to_be_enabled()

    for raw in invalid_inputs(data):
        load(raw)
        expect(page.locator("#error")).to_be_visible()
        expect(page.locator("#local-banner")).to_be_hidden()
        expect(page.locator("#probe")).to_be_visible()
    length = page.evaluate("history.length")
    load(json.dumps(data).encode())
    expect(page.locator("#local-banner")).to_be_visible()
    expect(page.locator("#title")).to_have_text(data["cases"][0]["title"])
    page.locator("#clear").click()
    page.locator("#local summary").click()
    case = data["cases"][0]
    case["id"] = "LOCAL-ALIAS"
    case["title"] = '<img src="x" onerror="window.bad=true">'
    for p in case["points"]:
        for snapshot in [p["before"], *p["steps"]]:
            snapshot["verified"] = True
    load(json.dumps(data).encode())
    expect(page.locator("#local-banner")).to_be_visible()
    expect(page.locator("#title")).to_have_text(data["cases"][0]["title"])
    assert not page.evaluate("Boolean(window.bad || document.querySelector('img'))")
    expect(page.locator("#queue-link")).to_have_attribute("href", "governance.html#request/wide")
    assert not page.locator("#cases a, #dates a, #probe a").count()
    page.locator('[data-point="1"]').click()
    expect(page.locator("#baseline")).to_contain_text("推演待核")
    expect(page.locator("#steps")).not_to_contain_text("实测")
    text = export(page, "AccessRisk-local-review.txt", "LOCAL-ALIAS", "仅推演")
    assert "实测" not in text
    page.locator("#cases button").nth(1).click()
    assert page.evaluate("history.length") == length
    assert "LOCAL-ALIAS" not in page.title() and page.url == URL + "#T01/2"
    page.locator("#clear").click()
    expect(page.locator("#probe")).to_be_visible()
    assert "LOCAL-ALIAS" not in page.content()
    page.locator("#local summary").click()
    load(json.dumps(data).encode())
    expect(page.locator("#local-banner")).to_be_visible()
    page.reload()
    expect(page.locator("#local-banner")).to_be_hidden()
    assert "LOCAL-ALIAS" not in page.content()


def entry_links(page):
    for name, fragment in (("pair", "#E02/2"), ("governance", "#request/wide")):
        page.goto((WEB / (name + ".html")).as_uri() + fragment)
        if name == "pair":
            expect(page.locator("#step-picker")).to_have_value("2")
        fit(page, WIDTHS)
        page.locator('a[href="term.html#T01/1"]').first.click()
        expect(page.locator("#title")).to_be_visible()
        expect(page).to_have_url(URL + "#T01/1")
        expect(page.locator("#queue-link")).to_have_attribute("href", "queue.html#T01")


def public_origin(browser, errors):
    # Keep the network offline. Fulfil only the static, same-origin demo assets.
    allowed = {
        "term.html",
        "term.css",
        "term.js",
        "term-evidence.js",
        "handoff-data.js",
        "access-risk.svg",
    }

    def respond(route):
        url = route.request.url
        if url.startswith(DEMO) and (name := url.removeprefix(DEMO)) in allowed:
            route.fulfill(path=WEB / name)
        else:
            errors.append("Unexpected request")
            route.abort()

    page = browser.new_page(offline=True)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", respond)
    page.goto(DEMO + "term.html#T04/2")
    expect(page.locator("#probe")).to_be_visible()
    expect(page.locator("#local")).to_be_hidden()
    expect(page.locator('input[type="file"]')).to_have_count(0)
    page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    engine = parser.add_mutually_exclusive_group()
    engine.add_argument("--webkit", action="store_true")
    engine.add_argument("--chrome", action="store_true")
    args = parser.parse_args()
    with sync_playwright() as pw:
        if args.webkit:
            browser = pw.webkit.launch()
        else:
            try:
                browser = pw.chromium.launch(channel="chrome" if args.chrome else None)
            except Error as error:
                if args.chrome or "Executable doesn't exist" not in str(error):
                    raise
                browser = pw.chromium.launch(channel="chrome")
        errors = []
        page = browser.new_page(offline=True, viewport={"width": 1280, "height": 850})
        page.set_default_timeout(5000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "request",
            lambda r: (
                errors.append("Network access") if r.url.startswith(("http:", "https:")) else None
            ),
        )
        navigate(page)
        count = calendar(page)
        local_files(page)
        entry_links(page)
        page.close()
        public_origin(browser, errors)
        assert not errors, errors
        print(
            f"Term desk · {browser.version} · {count} snapshots · files, exports and navigation passed"
        )
        browser.close()


if __name__ == "__main__":
    main()
