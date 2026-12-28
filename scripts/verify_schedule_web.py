"""Exercise the script-free sample, the planner link and isolated local reports."""

import argparse
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

if __package__:
    from .verify_governance_web import WEB, server
else:
    from verify_governance_web import WEB, server

ROOT = WEB.parent
EXAMPLE = ROOT / "examples/schedule-review/csv"
SCALE = "/governance.html#joint/calendar~scale~D08~10"
ANSWERS = {
    "P001-G2": ("同样最优", [0, 12, 0]),
    "P008-G16": ("无法替代", [0, 6, 6]),
    "P008-G22": ("当前策略下保留", [0, 6, 0]),
    "P008-G31": ("可行但较差", [0, 6, 0]),
    "P008-G17": ("可行但较差", [0, 0, 0]),
    "P003-G2": ("未比较", []),
}


def fits(page):
    expect(page.locator("body")).to_be_visible()
    assert page.evaluate(
        """() => document.documentElement.scrollWidth === innerWidth &&
        [...document.querySelectorAll('table,td,th,code,nav a,article')].every(n => {
          const r = n.getBoundingClientRect();
          return !r.width || (r.left >= -1 && r.right <= innerWidth+1 &&
             n.scrollWidth <= n.clientWidth + 1);
        })"""
    ), page.url


def sample(page, base, width):
    page.set_viewport_size({"width": width, "height": 844})
    page.goto(base + "/schedule.html")
    expect(page.locator("article:visible")).to_have_count(1)
    for key, (badge, values) in ANSWERS.items():
        link = page.locator(f'nav [href="#{key}"]')
        link.focus()
        page.keyboard.press("Enter")
        expect(page).to_have_url(base + "/schedule.html#" + key)
        article = page.locator("article:visible")
        expect(article).to_have_count(1)
        expect(article).to_have_attribute("id", key)
        expect(article.locator(".badge")).to_have_text(badge)
        cells = article.locator("tbody tr:nth-child(2) td")
        assert [int(v) for v in cells.all_text_contents()] == values
        item = article.locator("details:not([open]) summary").last
        item.focus()
        page.keyboard.press("Space")
        expect(article.locator(".demo-command")).to_have_attribute("open", "")
        fits(page)
    page.go_back()
    expect(page.locator("article:visible")).to_have_attribute("id", "P008-G17")
    page.reload()
    expect(page.locator("article:visible")).to_have_attribute("id", "P008-G17")
    page.emulate_media(media="print")
    expect(page.locator(".menu")).to_be_hidden()
    expect(page.locator("article:visible")).to_have_count(1)
    page.emulate_media(media="screen")


def reports(browser, widths):
    context = browser.new_context(offline=True, java_script_enabled=False)
    page = context.new_page()
    requests = []
    page.on("request", lambda req: requests.append(req.url))
    with TemporaryDirectory(prefix="scheduled-review-") as directory:
        for script, flags in [
            ("review", []),
            ("explain", ["--subject", "P008", "--source", "16"]),
        ]:
            for lang in ("zh", "en"):
                target = Path(directory) / f"{script}-{lang}.html"
                command = [
                    sys.executable,
                    "-ISB",
                    str(ROOT / f"scripts/{script}_schedule.py"),
                    str(EXAMPLE),
                    "--as-of",
                    "2026-12-13",
                    *flags,
                    "--html",
                    lang,
                ]
                target.write_bytes(subprocess.check_output(command, timeout=15))
                page.goto(target.as_uri())
                expect(page.locator("article")).to_have_count(3 if script == "review" else 1)
                expect(page.locator("script,a:not([href^='#'])")).to_have_count(0)
                for item in page.locator("details").all():
                    if item.get_attribute("open") != "":
                        item.locator(":scope > summary").click()
                for width in widths:
                    page.set_viewport_size({"width": width, "height": 860})
                    fits(page)
    assert all(url.startswith("file:") for url in requests)
    context.close()


def navigate(browser, base):
    context = browser.new_context(viewport={"width": 1160, "height": 820})
    page = context.new_page()
    errors, requests = [], []
    page.on("pageerror", lambda err: errors.append(err))
    page.on("request", lambda req: requests.append((req.method, req.url)))

    def restrict(route):
        if route.request.url.startswith(base + "/") and route.request.method == "GET":
            route.continue_()
        else:
            route.abort()

    context.route("**/*", restrict)
    page.goto(base + SCALE)
    page.locator(".ws-compare").click()
    expect(page).to_have_url(base + "/schedule.html#P008-G16")
    expect(page.locator("article:visible .badge")).to_have_text("无法替代")
    page.locator(".back").click()
    expect(page).to_have_url(base + SCALE)
    expect(page.locator(".ws-compare")).to_be_visible()
    assert not errors, errors
    assert all(method == "GET" and url.startswith(base + "/") for method, url in requests)
    context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=["chrome", "chromium", "webkit"], default="chrome")
    args = parser.parse_args()
    widths = (1440, 1024, 768, 600, 390, 320)
    with sync_playwright() as pw:
        if args.browser == "chrome":
            browser = pw.chromium.launch(channel="chrome")
        else:
            browser = getattr(pw, args.browser).launch()
        page = browser.new_page(offline=True, java_script_enabled=False)
        page.set_default_timeout(5000)
        for width in widths:
            sample(page, WEB.as_uri(), width)
        page.close()
        reports(browser, widths)
        navigate(browser, WEB.as_uri())
        with server() as origin:
            navigate(browser, origin)
        browser.close()
        print(
            f"{args.browser} · six schedule decisions, four local reports, six widths, "
            "keyboard, print mode, history and planner navigation passed"
        )


if __name__ == "__main__":
    main()
