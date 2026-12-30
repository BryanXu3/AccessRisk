"""Check the offline handoff comparison or verify a hosted term.html with --url."""

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlsplit

from playwright.sync_api import Error, expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify_web import DEMO, URL, WEB, WIDTHS, export, local_data

SIZES = sorted({*WIDTHS, 770, 771, 1030, 1240, 1241})
ASSETS = {"term.js", "term-evidence.js", "term.css", "access-risk.svg", "handoff-data.js"}
CASES = {
    "T05": ("第一步回执缺失", "补齐回执", "重复尝试", "两条路径最终权限相同"),
    "T06": ("续单 W63", "多留 2 项华南报价权限", "误撤华南看板", "公司范围改为华东"),
    "T07": ("改为个人直授", "多留 3 项权限", "华南看板仍能打开", "移除华南个人直授"),
}


def check_widths(page):
    for width in SIZES:
        page.set_viewport_size({"width": width, "height": 850})
        assert page.evaluate("""() => {
            const boxes = document.querySelectorAll(
                '#guard, #guard summary, #guard ol, .comparison, .paths section, .paths h4, .completed'
            );
            return document.documentElement.scrollWidth <= innerWidth + 1 && [...boxes].every(el => {
                const box = el.getBoundingClientRect();
                return !box.width || (box.left >= -1 && box.right <= innerWidth + 1 &&
                    el.scrollWidth <= el.clientWidth + 1);
            });
        }"""), (page.url, width)


def samples(page, url, screenshots, engine):
    page.goto(url + "#T05/0")
    if url != URL:
        expect(page.locator("#local")).to_be_hidden()
        expect(page.locator('input[type="file"]')).to_have_count(0)
    records = page.evaluate("window.TERM_HANDOFF")
    assert records and set(records) == CASES.keys()
    asset = (WEB / "handoff-data.js").read_text(encoding="utf-8")
    expected = json.loads(asset.removeprefix("window.TERM_HANDOFF = ").strip().removesuffix(";"))
    assert records == expected, "Loaded handoff measurements differ from this checkout"
    for case, (change, checked, blind, outcome) in CASES.items():
        page.goto(url + "#" + case + "/0")
        expect(page.locator("#case-picker")).to_have_value(case)
        h = records[case]
        summary = page.locator("#guard summary")
        expect(summary).to_contain_text("交接实测")
        expect(page.locator(".comparison")).to_be_hidden()
        check_widths(page)
        filename = f"AccessRisk-{case}-2026-12-30.txt"
        closed = export(page, filename, "交接实测", change, checked, blind, outcome)
        summary.press("Enter")
        expect(page.locator(".comparison")).to_be_visible()
        expect(page.locator("#guard ol li")).to_have_text(["公司范围改为华东", "退出华南查看团队"])
        expect(page.locator(".changed")).to_contain_text(change)
        first, second = page.locator(".paths section").all()
        expect(first).to_contain_text(checked)
        expect(first).to_contain_text(f"{h['resumed']} 步")
        expect(second).to_contain_text(blind)
        expect(second).to_contain_text(f"尝试 {h['blind_attempts']} 步")
        result = page.locator(".completed")
        expect(result).to_contain_text(outcome)
        expect(result).to_contain_text(f"保留 {len(h['final']['rights'])} 项")
        assert not h["final"]["excess"] and not h["final"]["missing"]
        assert h["blind_attempts"] == 2
        if case == "T05":
            assert h["lost"] == "hold" and h["resumed"] == 1 and not h["renewed"]
            assert h["decision"] == "partial" and h["done"] == 1
            assert h["blind"]["rights"] == h["guarded"]["rights"] == h["final"]["rights"]
            expect(result).not_to_contain_text("模拟审批")
        else:
            assert h["decision"] == "stale" and h["guarded"] == h["revisit"]
            assert len(h["guarded"]["excess"]) == (2 if case == "T06" else 3)
            assert h["resumed"] == 0 and h["renewed"] == (1 if case == "T06" else 2)
            assert h["blind"]["missing" if case == "T06" else "excess"] == ["B.view"]
            expect(result).to_contain_text(f"另行模拟审批，执行 {h['renewed']} 步")
        check_widths(page)
        if screenshots:
            summary.evaluate("el => el.blur()")
            for width in (1440, 390, 320):
                page.set_viewport_size({"width": width, "height": 880})
                page.mouse.move(1, 1)
                page.evaluate("window.scrollTo(0, 0)")
                path = screenshots / f"{engine}-{case}-{width}.png"
                page.screenshot(path=path, full_page=True)
        assert export(page, filename, "交接实测") == closed
        summary.press("Space")
        expect(page.locator(".comparison")).to_be_hidden()

    page.goto(url + "#T01/2")
    expect(page.locator("#probe")).to_be_visible()
    expect(page.locator("#handoff")).to_have_count(0)
    assert "交接实测" not in export(page, "AccessRisk-T01-2027-01-02.txt", "Grafana 现场回读")


def imported(page):
    # Use the same IDs as the lab and even assert 'verified' on every imported state.
    data = local_data()
    data["cases"] = [case for case in data["cases"] if case["id"] in CASES]
    assert [case["id"] for case in data["cases"]] == list(CASES)
    for case in data["cases"]:
        for point in case["points"]:
            for state in [point["before"], *point["steps"]]:
                state["verified"] = True
    page.goto(URL + "#T07/0")
    page.locator("#handoff summary").click()
    page.locator("#local summary").click()
    page.locator('#local input[type="file"]').set_input_files(
        {
            "name": "private.json",
            "mimeType": "application/json",
            "buffer": json.dumps(data).encode(),
        }
    )
    expect(page.locator("#local-banner")).to_be_visible()
    for index, case in enumerate(CASES):
        page.set_viewport_size({"width": 390 if index == 1 else 1440, "height": 850})
        if index == 1:
            page.select_option("#case-picker", str(index))
        else:
            page.locator("#cases button").nth(index).click()
        expect(page.locator("#person code")).to_have_text(case)
        expect(page.locator("#guard")).to_be_empty()
        expect(page.locator("#handoff, .comparison")).to_have_count(0)
        expect(page.locator("#baseline")).to_contain_text("推演待核")
        assert page.url == URL + "#T07/0"
        text = export(page, "AccessRisk-local-review.txt", case, "仅推演")
        content = page.locator("main").text_content() + text
        assert not any(s in content for s in ("实测", "照旧执行", "模拟审批", "旧方案"))
    page.locator("#clear").click()
    expect(page.locator("#handoff summary")).to_be_visible()
    expect(page.locator(".comparison")).to_be_hidden()
    page.locator("#handoff summary").click()
    expect(page.locator(".completed")).to_contain_text("移除华南个人直授")


def hosted(browser, errors, include):
    # Intercept every request. A missing optional script must leave the original review usable.
    base = DEMO + "AccessRisk/"

    def serve(route):
        url = route.request.url
        if url == base + "handoff-data.js" and not include:
            route.fulfill(status=404, body="")
        elif url.startswith(base) and url.removeprefix(base) in ASSETS | {"term.html"}:
            route.fulfill(path=WEB / url.removeprefix(base))
        else:
            errors.append(url)
            route.abort()

    page = browser.new_page(offline=True)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.route("**/*", serve)
    page.goto(base + "term.html#T06/0")
    expect(page.locator("#local")).to_be_hidden()
    expect(page.locator("#handoff")).to_have_count(int(include))
    page.locator("#guard summary").click()
    expect(page.locator("#guard ol")).to_contain_text("退出华南查看团队")
    expect(page.locator("#steps")).to_contain_text("公司范围改为华东")
    if not include:
        assert "交接实测" not in export(page, "AccessRisk-T06-2026-12-30.txt", "旧方案")
    page.close()


def public_url(value):
    url = urldefrag(value).url
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise argparse.ArgumentTypeError("Provide an HTTP(S) term.html URL")
    if not parts.path.endswith("/term.html"):
        raise argparse.ArgumentTypeError("The URL path must end in /term.html")
    return url


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    engines = cli.add_mutually_exclusive_group()
    engines.add_argument("--webkit", action="store_true")
    engines.add_argument("--chrome", action="store_true")
    cli.add_argument(
        "--url", type=public_url, help="Check a hosted term.html using only the bundled cases"
    )
    cli.add_argument("--screenshots", type=Path, help="Save optional full-page case previews")
    args = cli.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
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
        page = browser.new_page(offline=not args.url, service_workers="block")
        page.set_default_timeout(5000)
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        if args.url:
            page.set_default_navigation_timeout(30000)
            allowed = {args.url} | {urljoin(args.url, name) for name in ASSETS}

            def only_assets(route):
                request = route.request
                if request.method == "GET" and request.url in allowed:
                    route.continue_()
                else:
                    errors.append(request.url)
                    route.abort()

            page.route("**/*", only_assets)
        else:
            page.on("request", lambda r: errors.append(r.url) if r.url.startswith("http") else None)
        samples(page, args.url or URL, args.screenshots, "webkit" if args.webkit else "chromium")
        if not args.url:
            imported(page)
        page.close()
        if not args.url:
            for include in (True, False):
                hosted(browser, errors, include)
        assert not errors, errors
        scope = (
            "hosted samples and exports"
            if args.url
            else "offline exports, private reports and optional asset fallback"
        )
        print(
            f"Handoff · {browser.version} · {len(CASES)} comparisons, {len(SIZES)} widths, "
            f"{scope} passed"
        )
        browser.close()


if __name__ == "__main__":
    main()
