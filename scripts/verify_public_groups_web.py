"""Check all 72 public-sample views, keyboard controls, links and failure modes in Chrome."""

import json
from itertools import product
from math import isclose

from playwright.sync_api import expect, sync_playwright
from verify_governance_web import PAGE, WEB, layout, server


def verify_rows(page, rows):
    for group, size in product(dict.fromkeys(r["group"] for r in rows), [1, 5, 10, 20]):
        page.select_option("#gp-group", group)
        page.select_option("#gp-size", str(size))
        for rule in ("any", "majority", "all"):
            page.click(f'button[data-choice="{rule}"]')
            expected = next(
                r for r in rows if (r["group"], r["minimum"], r["rule"]) == (group, size, rule)
            )
            values = page.locator(
                ".gp-variant[aria-pressed=true]>span:not(.gp-meter)"
            ).evaluate_all(
                """items=>items.map(element=>Number(element.lastChild.textContent.replaceAll(',','')))"""
            )
            assert values == [expected[key] for key in ("matched", "omitted", "added")]
            actual = float(page.locator("#gp-rate").inner_text().rstrip("%"))
            assert isclose(
                actual, 100 * expected["exact_nonempty"] / expected["nonempty"], abs_tol=0.051
            )
            expect(page.locator("#gp-eligible")).to_have_text(f"{expected['eligible']:,} / 36,063")
            expect(page.locator("#gp-exact")).to_have_text(f"{expected['exact_nonempty']:,}")
            assert page.locator(".gp-control").count() == int(
                (group, size, rule) == ("both", 5, "majority")
            )
            layout(page)


def check_view(page, uri, rows=None):
    page.goto(uri + "#request/wide")
    page.locator('.g-peer a[href="#research/public"]').click()
    expect(page.locator("#gp-rate")).to_have_text("6.5%")
    expect(page.locator("#gov-sample")).to_be_visible()
    expect(page.locator("#gov-date")).to_be_hidden()
    expect(page.locator(".gp-runs span")).to_have_count(10)
    page.locator(".gp-control summary").click()
    page.locator(".gp-source summary").click()
    expect(page.locator(".gp-source")).to_contain_text("716,063")
    for width in (1440, 1031, 810, 640, 390, 320):
        page.set_viewport_size({"width": width, "height": 900})
        layout(page)
        assert page.evaluate("""()=>[...document.querySelectorAll('.gp-wrap button,.gp-runs span,.gp-grid strong,.gp-settings label')].every(e=>{
          const box=e.getBoundingClientRect();
          return box.left>=-1 && box.right<=innerWidth+1 && e.scrollWidth<=e.clientWidth+1;
        })"""), width
    if rows:
        verify_rows(page, rows)
    page.locator(".gp-settings [data-original]").click()
    page.locator('[data-variant="any"]').press("Enter")
    expect(page.locator('[data-variant="any"]')).to_be_focused()
    assert page.url.endswith("#research/public/both/5/any")
    page.reload()
    expect(page.locator("#gp-exact")).to_have_text("439")
    page.locator(".gp-reset button").click()
    expect(page.locator(".gp-control")).to_contain_text("1.9% 至 2.6%")
    page.locator('.gp-source a[href="#request/wide"]').click()
    expect(page.locator("#gov-sample")).to_be_hidden()
    page.goto(uri + "#research")
    page.locator('a[href="#research/public"]').click()
    expect(page.locator("#gp-exact")).to_have_text("1,510")
    page.goto(uri + "#research/public/__proto__/100000/constructor")
    expect(page.locator("#gp-exact")).to_have_text("1,510")


def main():
    data = json.loads(
        (WEB / "public-groups-data.js").read_text().split(" = ", 1)[1].removesuffix(";\n")
    )
    with server() as origin, sync_playwright() as driver:
        chrome = driver.chromium.launch(channel="chrome", headless=True)
        errors = []
        for uri in (PAGE, origin + "/governance.html"):
            page = chrome.new_page(offline=uri == PAGE, reduced_motion="reduce")
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on(
                "request",
                lambda req: (
                    None
                    if req.url.startswith((origin + "/", "file:", "data:"))
                    else errors.append(req.url)
                ),
            )
            page.set_default_timeout(5000)
            check_view(page, uri, data["grid"] if uri == PAGE else None)
            page.close()
        page = chrome.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/public-groups-data.js", lambda route: route.abort(), times=1)
        page.goto(origin + "/governance.html#research/public")
        page.click('[data-op="retry-public"]')
        expect(page.locator("#gp-rate")).to_have_text("6.5%")
        page.goto(origin + "/governance.html#research")
        page.evaluate("window.PUBLIC_GROUPS.grid[0].held += 1")
        page.click('a[href="#research/public"]')
        expect(page.get_by_role("heading", name="未能读取公开样本汇总")).to_be_visible()
        page.close()
        chrome.close()
        assert not errors, errors
    print(
        "All 72 configurations, 10 controls, 6 widths, keyboard, offline/HTTP and fallback passed."
    )


if __name__ == "__main__":
    main()
