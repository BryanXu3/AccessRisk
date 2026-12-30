"""Exercise a repository subpath without a web server or outbound network requests."""

from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[1] / "web"
BASE = "https://static.invalid/AccessRisk/"
SECTIONS = (
    "inventory/unused",
    "transition/handover~plan~0",
    "transition/receipt~mask",
    "transition/activity~90~12",
    "batch",
    "joint/S02375",
    "joint/race",
    "joint/calendar",
    "joint/calendar~custom",
    "joint/study",
    "map/customer.phone",
    "directory",
    "shared/base~least",
    "clarify/current~------",
    "intake/handover",
    "fields/daily-east-normal-63",
    "pairing/stale",
    "acceptance/inherited",
    "queue/row-10-joint",
    "influence/payment.order_id~cash_reconcile",
    "changes/mask_plain",
    "research/public",
)


def verify(browser, width):
    errors, paths = [], set()

    def serve(route):
        url = route.request.url
        local = urlsplit(url.removeprefix(BASE)).path
        path = WEB / local
        if (
            route.request.method != "GET"
            or not url.startswith(BASE)
            or "/" in local
            or local.startswith("pilot-")
            or not path.is_file()
        ):
            errors.append(url)
            route.abort()
        else:
            paths.add(local)
            route.fulfill(path=path)

    page = browser.new_page(viewport={"width": width, "height": 900}, service_workers="block")
    page.route("**/*", serve)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(5000)
    page.goto(BASE + "index.html")
    page.wait_for_url(BASE + "governance.html#request/wide")
    expect(page.locator(".g-verdict h2")).to_be_visible()
    expect(page.locator("#gov-connection")).to_have_text("合成快照")
    for section in SECTIONS:
        page.goto(BASE + "governance.html#" + section)
        page.wait_for_function(
            """() => {
              const root = document.getElementById('work');
              return root && !root.querySelector('.g-empty[role=status]') &&
                root.innerText.length > 50;
            }"""
        )
        assert "未能读取" not in page.locator("#work").inner_text(), (section, errors)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), section
    page.goto(BASE + "bounds.html#alternate")
    expect(page.locator("#band")).to_be_disabled()
    page.goto(BASE + "review.html#v3-first")
    expect(page.locator("#last")).to_be_visible()
    page.goto(BASE + "drift-lab.html#native")
    expect(page.locator("#scenario-title")).to_have_text("原始记录")
    page.goto(BASE + "term.html#T01/2")
    expect(page.locator("#title")).to_be_visible()
    page.locator('#probe a[href="settle.html"]').click()
    expect(page.locator("#readout")).to_contain_text("403")
    page.locator("#to-days").click()
    expect(page.locator("#day-info")).to_contain_text("误撤了查看看板")
    page.goto(BASE + "queue.html#T12")
    page.locator("#role-study a").click()
    expect(page).to_have_url(BASE + "split.html#bulk/1")
    expect(page.locator("#steps [aria-current=step]")).to_have_attribute("href", "#bulk/1")
    page.locator('a[href="term.html#T12/0"]').click()
    expect(page.locator("#role-study a")).to_have_attribute("href", "split.html#bulk/1")
    page.goto(BASE + "governance.html#request/wide")
    if width < 840:
        page.locator('button[aria-controls="gov-sidebar"]').first.click()
    page.locator('a[href="blind.html#LF77"]').click()
    expect(page.locator(".identity")).to_contain_text("LF77")
    page.locator('.tabs a[href$="/missing"]').click()
    expect(page.locator(".quote")).to_contain_text("XKF2M")
    page.goto(BASE + "blind.html#HB6XF/limit/sales")
    page.locator('a[href="scope.html#HB6XF/fixed"]').click()
    expect(page.locator("#person")).to_have_text("HB6XF")
    expect(page.locator(".hold")).to_be_visible()
    page.locator('#assumption a[href$="/contacts"]').click()
    expect(page.locator(".duties [data-check=bounded]")).to_contain_text("符合原范围")
    page.locator("#compareOrder").click()
    expect(page.locator("#combined")).to_have_attribute("data-path", "late")
    expect(page.locator("#southRef strong")).to_have_text("已被修改")
    page.locator("#pairSteps a").last.click()
    expect(page.locator("#southRef strong")).to_have_text("仍留有修改")
    page.locator("#combined .renewal").click()
    expect(page.locator("#contactReview .duties")).to_be_visible()
    page.locator('nav a[href^="waves.html"]').first.click()
    expect(page.locator("#duties strong")).to_contain_text("5")
    page.locator("#coverage").click()
    expect(page.locator("#detail .what")).to_contain_text("换入 HB6XF")
    page.locator("#scope").click()
    expect(page.locator("#person")).to_have_text("HB6XF")
    page.locator('#assumption a[href$="/contacts"]').click()
    expect(page.locator("#contactReview .duties")).to_be_visible()
    page.locator("a.renewal").click()
    expect(page.locator("#cells td.closed")).to_have_count(3)
    page.locator("#contrast").click()
    expect(page.locator("#cells td.stale")).to_have_count(3)
    page.close()
    expected = {p.name for p in WEB.glob("*-data.js")}
    expected.update(
        {
            "scope-contacts.js",
            "scope.js",
            "scope-combined.js",
            "waves.js",
            "waves.css",
            "scope.css",
            "shift-end.js",
            "shift-end.css",
            "blind.js",
            "blind.css",
            "split.js",
            "split.css",
            "queue.html",
            "term-evidence.js",
            "term.js",
            "settle.js",
            "transition-activity.js",
            "transition-readback.js",
            "governance-transition.css",
            "governance-transition.js",
        }
    )
    assert not errors, errors
    assert not (expected - paths), sorted(expected - paths)
    print(f"{width}px: loaded {len(paths)} static assets without API requests.")


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for size in (1366, 390):
            verify(browser, size)
        browser.close()
