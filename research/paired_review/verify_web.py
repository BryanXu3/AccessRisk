"""Compare every matrix cell to the Python replay and exercise offline downloads."""

import argparse
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from research.paired_review.study import RESULTS, load, verify_run


def label(row, point, k):
    if not point:
        return "待核"
    if k in row["required"]:
        return "符合" if k in point["rights"] else "缺少"
    if k not in point["rights"]:
        return "无权"
    return "可选" if k in row["allowed"] else "多出"


def check(browser, live):
    data = verify_run(load(RESULTS))
    url = (
        "https://bryanxu3.github.io/AccessRisk/pair.html"
        if live
        else (ROOT / "web/pair.html").as_uri()
    )
    page = browser.new_page(offline=not live)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(5000)
    for width in (1350, 390, 320):
        page.set_viewport_size({"width": width, "height": 865})
        for r in data["cases"]:
            for i, p in enumerate([r["before"], *r["steps"]]):
                page.goto(f"{url}#{r['id']}/{i}", timeout=30000)
                expect(page.locator("#case-picker")).to_have_value(r["id"])
                expect(page.locator("#step-picker")).to_have_value(str(i) if r["steps"] else "")
                cells = page.locator("#rights [data-key]").evaluate_all(
                    "els=>Object.fromEntries(els.map(e=>[e.dataset.key,e.innerText.trim()]))"
                )
                assert cells == {k: label(r, p, k) for k in data["catalog"]}, page.url
                if p and "immediate" in p:
                    for code in p["immediate"]["get"].values():
                        expect(page.locator("#immediate")).to_contain_text(str(code))
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            if width == 1350:
                with page.expect_download() as item:
                    page.locator("#export").click()
                text = item.value.path().read_text(encoding="utf-8-sig")
                assert r["id"] in text and all(s["change"] in text for s in r["steps"])
    assert not errors, errors
    page.close()
    print(browser.version, "10 cases, 24 views, 240 cells at each width and 10 exports passed")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--webkit", action="store_true")
    ap.add_argument("--live", action="store_true")
    args = ap.parse_args()
    with sync_playwright() as pw:
        b = pw.webkit.launch() if args.webkit else pw.chromium.launch(channel="chrome")
        check(b, args.live)
        b.close()
