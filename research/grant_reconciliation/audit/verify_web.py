"""Exercise the audit in Chrome from local files and a simulated Pages subdirectory."""

import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
WEB = HERE.parents[2] / "web"
GRID = json.loads((HERE.parent / "database/results.json").read_bytes())
PLANS = json.loads((HERE / "results.json").read_bytes())["strategies"]
CELLS = [f"{a}.{c}" for a in GRID["regions"] for c in GRID["columns"]]
BASE = "https://static.invalid/AccessRisk/"
AUDIT = "#acceptance/audit~"


def layout(page):
    bad = page.evaluate("""() => [...document.querySelectorAll('#work *')].filter(n => {
        const r = n.getBoundingClientRect();
        return r.width && (r.left < -1 || r.right > innerWidth + 1 ||
          (n.clientWidth && n.scrollWidth > n.clientWidth + 2));
    }).map(n => [n.tagName, n.className, n.clientWidth, n.scrollWidth])""")
    assert not bad and page.evaluate("document.documentElement.scrollWidth <= innerWidth"), bad


def checkpoint(page, mode, k):
    order = PLANS[mode]["order"]
    wanted = (order + [c for c in CELLS if c not in order])[:k]
    states = {"V": "可见", "F": "0 行", "D": "拒绝"}
    expected = {
        CELLS.index(c): [rank, states[GRID["cells"][497][CELLS.index(c)]]]
        for rank, c in enumerate(wanted, 1)
    }
    actual = page.locator("[data-probe].au-seen").evaluate_all("""nodes => nodes.map(n =>
        [+n.dataset.probe, [+n.querySelector("small").textContent, n.lastChild.textContent]])""")
    assert dict(actual) == expected, (mode, k, actual)
    count = PLANS[mode]["remaining"][min(k, len(order))]
    expect(page.locator("#au-live")).to_have_attribute(
        "data-status", "ambiguous" if count else "target_only"
    )
    if k <= 6:
        expect(page.locator("#au-bars strong")).to_have_text(
            [str(PLANS[plan]["remaining"][k]) for plan in ("paired", "row", "paired_binary")]
        )
    if count:
        expect(page.locator("#au-live h2")).to_contain_text(f" {count} ")
    layout(page)


def exercise(browser, base, width):
    errors = []
    mobile = width < 500
    page = browser.new_page(
        viewport={"width": width, "height": 844 if mobile else 960},
        is_mobile=mobile,
        has_touch=mobile,
        reduced_motion="reduce",
        service_workers="block",
    )
    page.set_default_timeout(5000)

    def local_only(route):
        req = route.request
        name = urlsplit(req.url.removeprefix(base)).path
        if not (
            req.method == "GET"
            and req.url.startswith(base)
            and "/" not in name
            and (WEB / name).is_file()
        ):
            errors.append(req.url)
            route.abort()
        elif base == BASE:
            route.fulfill(path=WEB / name)
        else:
            route.continue_()

    page.route("**/*", local_only)
    page.on("pageerror", lambda err: errors.append(str(err)))
    app = base + "governance.html"
    page.goto(app + "#acceptance/inherited")
    page.locator(".ga-audit-link").press("Enter")
    expect(page).to_have_url(app + AUDIT + "497~3")
    expect(page.locator("#au-live")).to_contain_text("#369")
    checkpoint(page, "paired", 3)
    page.locator("#au-links a").first.press("Enter")
    expect(page).to_have_url(app + AUDIT + "369~3")
    expect(page.locator("#au-case")).to_have_value("369")
    page.locator("#au-next").press("Space")
    expect(page.locator("#au-live")).to_have_attribute("data-status", "target_excluded")
    expect(page.locator("#au-live")).to_contain_text("请直接复查")
    expect(page.locator("#au-next")).to_be_focused()
    page.go_back()
    expect(page.locator("#au-case")).to_have_value("497")
    for mode in ("paired", "row", "sparse"):
        page.locator(f'[data-order="{mode}"]').press("Enter")
        slider = page.locator("#au-budget")
        slider.press("Home")
        checkpoint(page, mode, 0)
        for k in range(1, 7):
            slider.press("ArrowRight")
            checkpoint(page, mode, k)
        visible = {"paired": ["2", "1"], "row": ["6", "1"], "sparse": ["1", "0"]}
        expect(page.locator("#au-read b")).to_have_text(visible[mode])
        page.reload()
        expect(page.locator("#au-budget")).to_have_value("6")
        checkpoint(page, mode, 6)
        slider.press("End")
        checkpoint(page, mode, 28)
    page.goto(app + AUDIT + "497~6~sparse")
    expect(page.locator("#au-budget")).to_have_value("6")
    expect(page.locator("#au-warning")).to_be_visible()
    page.locator('#au-links a[href$="~499~2~sparse"]').press("Enter")
    expect(page.locator("#au-case")).to_have_value("499")
    expect(page.locator("#au-read b")).to_have_text(["2", "1"])
    expect(page.locator("#au-live")).to_have_attribute("data-status", "target_excluded")
    page.goto(app + AUDIT + "1009~6")
    expect(page.locator("#au-case")).to_have_value("1009")
    expect(page.locator("#au-live")).to_contain_text("控制列")
    page.locator("#au-case").select_option("leak")
    expect(page).to_have_url(app + AUDIT + "leak~6")
    expect(page.locator("#au-live")).to_have_attribute("data-status", "target_only")
    expect(page.locator("#au-source")).to_contain_text("非数据库读数")
    page.locator("#au-links a").first.press("Enter")
    expect(page.locator("#au-live")).to_have_attribute("data-status", "outside_grid")
    expect(page.locator("#au-live")).to_contain_text("华南 · 手机尾号")
    page.locator('[data-probe="2"]').press("ArrowRight")
    expect(page.locator('[data-probe="9"]')).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(page.locator('[data-probe="10"]')).to_be_focused()
    page.keyboard.press("Enter")
    page.locator("#au-method summary").press("Enter")
    expect(page.locator("#au-command")).to_be_visible()
    layout(page)
    page.goto(app + AUDIT + "1024~6")
    expect(page.locator("#work [role=alert]")).to_contain_text("链接无效")
    page.goto(app + "#acceptance/grid~17~1")
    page.locator(f'.ga-presets a[href="{AUDIT}17~3"]').click()
    expect(page.locator("#au-case")).to_have_value("17")
    layout(page)
    assert not errors, errors
    page.close()
    print(f"Verified three orders, witness, synthetic exception and keyboard at {width}px")


if __name__ == "__main__":
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(channel="chrome")
        try:
            for site, size in ((WEB.as_uri() + "/", 1440), (BASE, 390), (BASE, 320)):
                exercise(chrome, site, size)
        finally:
            chrome.close()
