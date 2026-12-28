"""Run the continuing-duty and policy-grid views on file URLs and local HTTP only."""

import argparse
import json

from playwright.sync_api import expect, sync_playwright

if __package__:
    from .verify_governance_web import PAGE, WEB, server
else:
    from verify_governance_web import PAGE, WEB, server

DATA = WEB.parent / "research/grant_reconciliation"
CASES = json.loads((DATA / "results.json").read_bytes())["cases"]
GRID = json.loads((DATA / "database/results.json").read_bytes())
ACTIVE = '[data-cell][aria-pressed="true"]'
WORK = "#acceptance/working~"
POLICY = "#acceptance/grid~"


def metrics(page, values, matches):
    expect(page.locator(".ga-metrics dd")).to_have_text([str(n) for n in values])
    expect(page.locator(".ga-overview")).to_have_attribute(
        "data-summary", "match" if matches else "mismatch"
    )
    expect(page.locator(".ga-overview .ga-badge")).to_have_text("岗位匹配" if matches else "需处理")


def working(page, app):
    page.goto(app + "#acceptance/residual")
    tabs = page.locator(".ga-tabs a")
    expect(tabs).to_have_text(["变更验收", "在岗复核", "权限试配", "共享组调整"])
    expect(tabs.first).to_have_attribute("aria-current", "page")
    expect(page.locator(".ga-metrics dd")).to_have_text(["0", "6", "6", "0", "0"])
    tabs.nth(1).press("Enter")
    expect(page).to_have_url(app + WORK + "residual")
    metrics(page, [6, 6, 4, 4, 0], False)
    expect(tabs.nth(1)).to_have_attribute("aria-current", "page")
    active = page.locator(ACTIVE)
    active.focus()
    for key, cell in (
        ("Left", "east.order_id"),
        ("Right", "south.order_id"),
        ("Down", "south.region"),
        ("Down", "south.phone"),
    ):
        page.keyboard.press("Arrow" + key)
        expect(active).to_have_attribute("data-cell", cell)
        expect(active).to_be_focused()
    link = app + WORK + "residual?cell=south.phone"
    expect(page).to_have_url(link)
    page.reload()
    expect(active).to_have_attribute("data-cell", "south.phone")
    expect(page.locator("#ga-observed dd")).to_have_text(["不可见", "是", "返回 1 行"])
    page.locator(".ga-again .g-link").press("Enter")
    metrics(page, [6, 0, 0, 6, 0], False)
    expect(page.locator(".ga-again a b")).to_contain_text("验收通过")
    page.locator(".ga-again a").first.click()
    expect(page).to_have_url(app + "#acceptance/revoked")
    expect(page.locator(".ga-metrics dd")).to_have_text(["0"] * 5)
    page.go_back()
    expect(page.locator("#ga-case")).to_have_value("revoked")
    page.go_back()
    expect(page).to_have_url(link)
    expect(active).to_have_attribute("data-cell", "south.phone")
    for row in CASES:
        name, counts = row["id"], row["counts"]
        page.locator("#ga-case").select_option(name)
        expect(page).to_have_url(app + WORK + name)
        metrics(
            page,
            [counts[k] for k in ("required", "visible", "extra", "missing", "bad_mask")],
            row["status"] == "match",
        )
        expect(page.locator(".ga-again a b")).to_contain_text(
            "验收通过" if row["original_passed"] else "验收未通过"
        )
        expect(page.locator("#ga-replay code")).to_contain_text(f"run.py --case {name}")
        if name == "bad_mask":
            expect(active).to_have_text("错值")
            expect(page.locator("#ga-observed p")).to_contain_text("不符")


def grid(page, app, code, job):
    expect(page).to_have_url(app + POLICY + f"{code}~{job}")
    expect(page.locator(".ga-setting")).to_have_text(f"配置 {code:04d}")
    expect(page.locator(".ga-tabs a[aria-current]")).to_have_text("权限试配")
    # Derive labels from the recorded row-major matrix and the requested duty areas.
    areas = [name for i, name in enumerate(GRID["regions"]) if job & (1 << i)]
    labels = {}
    for index, state in enumerate(GRID["cells"][code]):
        r, c = divmod(index, 7)
        name = GRID["regions"][r]
        want = name in areas and c < 6
        if state == "V":
            label = "可见" if want else "多开"
        else:
            label = "缺少" if want else "拒绝" if state == "D" else "0 行"
        labels[name + "." + GRID["columns"][c]] = label
    observed = page.locator("[data-cell]").evaluate_all(
        "cells=>Object.fromEntries(cells.map(el=>[el.dataset.cell,el.textContent]))"
    )
    assert len(observed) == 28 and observed == labels, (code, job)
    missing, extra = (list(labels.values()).count(s) for s in ("缺少", "多开"))
    metrics(
        page,
        [6 * len(areas), GRID["cells"][code].count("V"), extra, missing, 0],
        not (missing or extra),
    )
    expect(page.locator("#ga-replay code")).to_contain_text(f"--case {code} {','.join(areas)}")
    pressed = page.locator("[data-scope][aria-pressed=true]").evaluate_all(
        "els=>els.map(b=>b.dataset.scope)"
    )
    assert pressed == [
        *(f"d{i}" for i in range(4) if job & (1 << i)),
        *(f"r{i}" for i in range(4) if code & (1 << i)),
        *(f"c{i}" for i, bit in enumerate((16, 0, 32, 64, 128, 256, 512)) if not bit or bit & code),
    ]
    expect(page.locator("[data-scope=c1]")).to_be_disabled()
    expect(page.locator("button[data-scope^=d]:disabled")).to_have_count(int(len(areas) == 1))


def edit(page, app):
    page.locator(".ga-tabs a").nth(2).press("Enter")
    grid(page, app, 547, 1)
    assert page.evaluate("window.GRANT_COMPARISON.grid") == GRID
    page.locator("#ga-replay summary").press("Space")
    expect(page.locator("#ga-replay code")).to_be_visible()
    history = page.evaluate("history.length")
    for key, code, job in (
        ("align", 497, 1),
        ("reset", 547, 1),
        ("d1", 547, 3),
        ("align", 499, 3),
        ("c2", 467, 3),
        ("r1", 465, 3),
        ("d0", 465, 2),
    ):
        page.locator(f"[data-scope={key}]").press("Enter")
        grid(page, app, code, job)
        target = "reset" if key == "align" else key
        expect(page.locator(f"[data-scope={target}]")).to_be_focused()
        expect(page.locator("#ga-replay code")).to_be_visible()
    assert page.evaluate("history.length") == history
    page.locator(".ga-presets a").nth(1).press("Enter")
    grid(page, app, 993, 1)
    page.locator('[data-cell="east.control_only"]').click()
    link = app + POLICY + "993~1?cell=east.control_only"
    expect(page).to_have_url(link)
    expect(page.locator("#ga-observed a")).to_have_count(0)
    page.go_back()
    grid(page, app, 465, 2)
    page.go_forward()
    expect(page).to_have_url(link)
    expect(page.locator(ACTIVE)).to_have_text("多开")
    page.locator(".ga-presets a").first.click()
    grid(page, app, 498, 1)
    expect(page.locator("#ga-observed dd")).to_have_text(["应可读", "是", "返回 0 行"])
    for code, job in ((0, 1), (1023, 15)):
        page.goto(app + POLICY + f"{code}~{job}")
        grid(page, app, code, job)


def layouts(page, app):
    for width in (1024, 768, 390, 320):
        page.set_viewport_size({"width": width, "height": 840})
        for token in (WORK + "residual", POLICY + "1023~15"):
            page.goto(app + token)
            expect(page.locator("#ga-replay")).to_have_count(1)
            page.locator("#ga-replay summary").press("Enter")
            expect(page.locator("#ga-replay code")).to_be_visible()
            page.locator('[data-cell="north.control_only"]').click()
            if width <= 900:
                page.locator("#ga-peek").press("Enter")
                expect(page.locator("#ga-observed")).to_be_focused()
                expect(page.locator("#ga-observed")).to_be_in_viewport()
            overflow = page.evaluate("""() => [...document.querySelectorAll('#work *')].filter(n=>{
              const r=n.getBoundingClientRect();
              return r.width && (r.left < -1 || r.right > innerWidth+1 ||
                (n.clientWidth && n.scrollWidth > n.clientWidth+2));
            }).map(n=>[n.tagName,n.className,n.scrollWidth,n.clientWidth])""")
            assert not overflow and page.evaluate(
                "document.documentElement.scrollWidth<=innerWidth"
            ), (token, width, overflow)


def busy_history(page, app):
    page.goto(app + POLICY + "547~1")
    grid(page, app, 547, 1)
    # Reproduce WebKit's history update limit without relying on a burst duration.
    length = page.evaluate("history.length")
    page.evaluate("""() => {
        history.replaceState = () => { throw new DOMException('Busy', 'SecurityError'); };
    }""")
    page.locator("[data-scope=d1]").press("Space")
    grid(page, app, 547, 3)
    expect(page.locator("[data-scope=d1]")).to_be_focused()
    active = page.locator(ACTIVE)
    active.press("ArrowDown")
    expect(page).to_have_url(app + POLICY + "547~3?cell=east.region")
    expect(active).to_be_focused()
    expect(active).to_have_text("可见")
    assert page.evaluate("history.length") == length


def corruption(page, app):
    # Corrupt just the first assignment per document. Retrying must fetch the clean asset.
    page.add_init_script("""Object.defineProperty(window,'GRANT_COMPARISON',{
      configurable:true,set(data){
        delete window.GRANT_COMPARISON;
        if(location.hash.includes('working')) data.continuing[0].counts.missing='INVALID_COUNT';
        else data.grid.cells[0]=data.grid.cells[1];
        window.GRANT_COMPARISON=data;
      }
    });""")
    for token in (WORK + "residual", POLICY + "547~1"):
        page.goto("about:blank")
        page.goto(app + token)
        retry = page.locator('[data-op="retry-acceptance"]')
        expect(retry).to_be_visible()
        expect(page.locator("[data-cell]")).to_have_count(0)
        expect(page.locator("#work")).not_to_contain_text("INVALID_COUNT")
        retry.press("Enter")
        metrics(page, [6, 6, 4, 4, 0], False)
        expect(page).to_have_url(app + token)


def run(browser, app):
    errors = []
    context = browser.new_context(
        offline=app == PAGE, reduced_motion="reduce", viewport={"width": 1440, "height": 900}
    )

    def readonly(route):
        req = route.request
        if req.method == "GET" and req.url.startswith(app.rsplit("/", 1)[0] + "/"):
            route.continue_()
        else:
            errors.append((req.method, req.url))
            route.abort()

    context.route("**/*", readonly)
    context.on("page", lambda p: p.on("pageerror", lambda error: errors.append(str(error))))
    context.set_default_timeout(5000)
    try:
        page = context.new_page()
        working(page, app)
        edit(page, app)
        layouts(page, app)
        corruption(context.new_page(), app)
        busy_history(page, app)
        assert not errors, errors
    finally:
        context.close()
    print(
        "file" if app == PAGE else "loopback",
        "· ten continuing-duty cases, grid, keyboard, history and recovery passed",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=["chrome", "chromium", "webkit"], default="chrome")
    args = parser.parse_args()
    with server() as origin, sync_playwright() as pw:
        browser = (
            pw.chromium.launch(channel="chrome")
            if args.browser == "chrome"
            else getattr(pw, args.browser).launch()
        )
        try:
            for app in (PAGE, origin + "/governance.html"):
                run(browser, app)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
