"""Cross-check affected people, original grants, delayed loads, routing and actual browser layout."""

import json

from playwright.sync_api import expect, sync_playwright
from verify_governance_web import PAGE, WEB, layout, server

EXPECTED = {
    "mask_plain": ("protection", 9, 10, 3),
    "mask_failed": ("unknown", 9, 10, 0),
    "wildcard": ("no_fit", 9, 10, 3),
    "explicit": ("ready", 0, 0, 0),
    "unrelated": ("ready", 0, 0, 0),
    "repair": ("ready", 9, 10, 0),
}


def read_js(filename: str):
    return json.loads((WEB / filename).read_text().split(" = ", 1)[1].removesuffix(";\n"))


def exercise(page, url):
    study = read_js("catalog-changes-data.js")
    records = {c["id"]: c for c in study["cases"]}
    page.goto(url + "#map/customer.phone")
    page.locator('.emap-change[href="#changes/mask_plain"]').click()
    expect(page.locator("#gc-title")).to_contain_text("完整返回")
    for key, (decision, people, areas, first) in EXPECTED.items():
        row = records[key]
        assert row["request"]["after"]["code"] == decision
        page.click(f'.gc-scenarios [href="#changes/{key}"]')
        expect(page.locator(".gc-scenarios [aria-current]")).to_have_attribute(
            "href", "#changes/" + key
        )
        expect(page.locator("#gc-result")).to_have_text(row["request"]["after"]["title"])
        assert page.locator(".gc-metrics b").all_text_contents() == list(
            map(str, [people, areas, row["impact"]["sources"]])
        )
        expect(page.locator(".gc-history")).to_contain_text("没有采集变更后")
        page.locator(".gc-history summary").click()
        for point in ("before", "after"):
            expect(page.locator(".gc-history")).to_contain_text(row[point]["revision"][:12])
        if areas:
            expect(page.locator(".gc-member")).to_have_count(areas)
            for el in page.locator(".gc-member summary").all():
                el.evaluate("el=>el.click()")
            shown = page.locator(".gc-evidence").all_text_contents()
            for index, item in enumerate(h for h in row["holders"] if h["status"] != "left"):
                assert all(grant in shown[index] for grant in item["grants"])
            if first:
                page.click('[data-filter="first"]')
                expect(page.locator(".gc-member")).to_have_count(first)
                expect(page.locator("#gc-members")).to_contain_text("E104")
            if key == "repair":
                page.click('[data-filter="closed"]')
                expect(page.locator(".gc-member")).to_have_count(3)
            page.click('[data-filter="left"]')
            expect(page.locator(".gc-member")).to_have_count(1)
            expect(page.locator(".gc-member")).to_contain_text("离职")
            page.click('[data-filter="current"]')
            page.locator(".gc-member summary").first.press("Enter")
        else:
            expect(page.locator(".gc-member")).to_have_count(0)
            expect(page.locator(".gc-empty")).to_be_visible()
        for width in [1440, 1031, 895, 768, 565, 390, 320]:
            page.set_viewport_size({"width": width, "height": 893})
            layout(page)
            assert page.evaluate(
                """()=>[...document.querySelectorAll('.gc-root button,.gc-scan,.gc-evidence,.gc-member summary,.gc-scenarios a')].every(e=>e.scrollWidth<=(1+e.clientWidth))"""
            ), (key, width)
    page.goto(url + "#changes/mask_plain")
    page.click('[data-filter="first"]')
    entry = page.locator(".gc-member").filter(has_text="E104")
    entry.locator("summary").click()
    expect(entry).to_contain_text("E104-G2")
    entry.locator("a").click()
    expect(page).to_have_url(url + "#person/E104")
    page.go_back()
    expect(page.locator("#gc-title")).to_be_visible()
    page.locator('.gc-root [href="#map/customer.phone"]').click()
    expect(page.locator(".emap-graph")).to_be_visible()


def failures(page, origin):
    url = origin + "/governance.html"
    page.goto(url + "#request/wide")
    blocked = []
    page.route("**/catalog-changes-data.js", lambda r: blocked.append(r), times=1)
    with page.expect_request("**/catalog-changes-data.js"):
        page.goto(url + "#changes/repair")
    page.goto(url + "#directory")
    with page.expect_response("**/catalog-changes-data.js"):
        blocked[0].continue_()
    expect(page.locator(".g-directory-row")).to_have_count(20)
    page.goto(url + "#changes/repair")
    expect(page.locator("#gc-title")).to_contain_text("显式选列")
    page.goto(url + "#research")
    page.evaluate("window.CATALOG_CHANGES.cases[0].before.revision='earlier'")
    page.goto(url + "#changes/mask_plain")
    expect(page.get_by_role("heading", name="未能读取目录变更记录")).to_be_visible()
    page.click('[data-op="retry-changes"]')
    expect(page.locator("#gc-title")).to_contain_text("完整返回")


def main():
    errors = []
    with server() as origin, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for url in (PAGE, origin + "/governance.html", None):
            page = browser.new_page(offline=url == PAGE, reduced_motion="reduce")
            page.set_default_timeout(6000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "request",
                lambda r: (
                    None
                    if r.url.startswith((origin + "/", "file:", "data:"))
                    else errors.append(r.url)
                ),
            )
            if url:
                exercise(page, url)
            else:
                failures(page, origin)
            page.close()
        browser.close()
    assert not errors, errors
    print("6 changes with live grants, stale/late snapshots, file and HTTP at 7 widths passed.")


if __name__ == "__main__":
    main()
