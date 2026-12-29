"""Exercise the synthetic console, HTTP replay server and portable staff reports."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from research.transition_review.demo import build
from research.transition_review.office import review, sample, write_new
from research.transition_review.run import private_view, render, summarize
from scripts.verify_governance_web import server


def layout(page):
    for width in (1360, 1024, 820, 700, 390, 320):
        page.set_viewport_size({"width": width, "height": 860})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1"), (
            width,
            page.url,
        )
    page.set_viewport_size({"width": 1120, "height": 840})


def visit(page, base, key, selector):
    page.goto(base + "#transition/" + key)
    expect(page.locator(selector)).to_be_visible()


def exercise(page, base):
    visit(page, base, "handover~plan~0", "#tr-staff")
    expect(page.locator(".tr-edits")).to_contain_text("2026-12-26")
    layout(page)
    page.select_option("#tr-filter", "dup")
    expect(page.locator(".tr-evidence tbody tr:visible")).to_have_count(6)
    page.locator('[data-period="1"]').click()
    page.select_option("#tr-filter", "dup")
    expect(page.locator("#tr-empty")).to_be_visible()
    page.locator('[data-method="replace"]').click()
    expect(page.locator(".tr-notice")).to_contain_text("共缺 6 项")
    assert page.url.endswith("~replace~1")
    with page.expect_download() as pending:
        page.locator("#tr-save").click()
    data = json.loads(pending.value.path().read_text())
    assert data["intended_as"] == "comparison_only" and not data["can_auto_apply"]
    assert data["subject"] == "P101" and data["method"] == "replace"
    page.select_option("#tr-staff", "rotation")
    page.locator('[data-period="1"]').press("Enter")
    expect(page.locator(".tr-warning")).to_contain_text("先开后撤")
    expect(page.locator(".tr-warning")).to_contain_text("先撤后开")
    page.select_option("#tr-staff", "blocked")
    expect(page.locator(".tr-notice")).to_contain_text("没有可行方案")
    expect(page.locator('[data-method="plan"]')).to_have_count(0)
    page.select_option("#tr-staff", "gap")
    expect(page.locator(".tr-notice")).to_contain_text("缺少已核准任务")
    page.locator('.tr-head a[href$="/queue"]').click()
    expect(page.locator(".tr-list tbody tr")).to_have_count(7)
    layout(page)
    page.locator("#tr-query").fill("资金")
    expect(page.locator(".tr-list tbody tr:visible")).to_have_count(3)
    page.select_option("#tr-state", "infeasible")
    expect(page.locator(".tr-list tbody tr:visible")).to_have_count(1)
    page.locator(".tr-list tbody tr:visible a").click()
    expect(page.locator(".tr-person")).to_contain_text("P202")
    page.locator('.tr-head a[href*="/activity"]').click()
    expect(page.locator(".tr-kpi")).to_have_text("0.54%")
    expect(page.locator(".tr-study")).to_contain_text("730")
    expect(page.locator(".tr-bands")).to_contain_text("3.23%")
    for limit in (60, 30, 180, 90):
        page.locator(f'[data-days="{limit}"]').click()
        page.locator('[data-window="6"]').click()
        assert page.url.endswith(f"~{limit}~6")
    layout(page)
    page.locator('.tr-head a[href*="/receipt"]').click()
    for key, case in build().items():
        page.locator(f'.tr-receipts a[href$="~{key}"]').click()
        expect(page.locator(f'.tr-receipts [aria-current][href$="~{key}"]')).to_be_visible()
        expect(page.locator(".tr-proof")).to_have_attribute("data-verdict", case["verdict"])
        expect(page.locator(".tr-results li")).to_have_count(
            case["drift_count"] + case["unresolved_count"]
        )
        if key == "mask":
            expect(page.locator(".tr-results")).to_contain_text("脱敏错误")
            layout(page)
    page.locator(".tr-proof .tr-space a").click()
    expect(page.locator(".tr-person")).to_contain_text("P101")
    for key in (
        "handover~plan~25",
        "missing~plan~1",
        "activity~90~13",
        "receipt~missing",
        "gap~plan~0",
    ):
        visit(page, base, key, ".tr-root [role=alert]")
        expect(page.locator("#tr-staff")).to_have_count(0)
    visit(page, base, "queue", "#tr-state")
    # A mixed release must not turn a missing group or mismatched schedule into approval.
    for edit in (
        "s.selected=s.selected.filter(x=>x!=='G3')",
        "s.add=['G1','G2']",
        "c.request.verified=false",
        "c.request.posts.pop()",
        "c.request.sources[2].end=1",
        "s.duplicates=[]",
        "d.aligned.matched.cell=0",
    ):
        assert page.evaluate(
            """(edit)=>{
          const b=structuredClone(window.TRANSITION_DATA),d=structuredClone(window.TRANSITION_READBACK);
          const c=b.cases[0], s=c.methods.plan.periods[0];
          EDIT;
          try{window.renderTransition(document.createElement('div'),b,'receipt~aligned',()=>{},null,d);}
          catch{return true;}
          return false;
        }""".replace("EDIT", edit),
            edit,
        ), edit


def portable(page):
    with TemporaryDirectory() as td:
        root = Path(td)
        write_new(root / "input", sample())
        data = review(root / "input")
        write_new(root / "out", render(data))
        files = []
        page.on(
            "request",
            lambda r: files.append(r.url) if r.url.startswith(("http:", "https:")) else None,
        )
        page.goto((root / "out/review.html").as_uri())
        expect(page.locator(".tr-list tbody tr")).to_have_count(7)
        page.locator(".tr-list tbody tr a").first.click()
        expect(page.locator(".tr-usage")).to_contain_text("5 天")
        assert "P101" not in page.url
        layout(page)
        cases = data["cases"][:1]
        view = data | {"cases": cases, "summary": summarize(cases), "readback": build()["mask"]}
        path = root / "one.html"
        path.write_text(private_view(view, ROOT / "web"))
        page.goto(path.as_uri())
        expect(page.locator(".tr-results")).to_contain_text("脱敏错误")
        page.locator(".tr-proof .tr-space a").click()
        expect(page.locator("#tr-staff option")).to_have_count(1)
        layout(page)
        assert not files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chrome", "webkit"), default="chrome")
    args = parser.parse_args()
    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome") if args.browser == "chrome" else pw.webkit.launch()
        page = b.new_page(reduced_motion="reduce")
        errors = []
        page.set_default_timeout(4500)
        page.on("pageerror", lambda error: errors.append(str(error)))
        exercise(page, (ROOT / "web/governance.html").as_uri())
        with server() as app:
            exercise(page, app + "/governance.html")
        portable(page)
        assert not errors, errors
        print(args.browser, b.version, "file, local HTTP, queue and individual reports passed")
        b.close()


if __name__ == "__main__":
    main()
