"""Verify the read-only order and customer comparison in Chrome, offline and on loopback."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_governance_web import PAGE, SHELL_ASSETS, WEB, layout, server

LIVE = "http://127.0.0.1:18860"
START = "#pairing/stale"
WIDTHS = (1440, 1024, 768, 390, 320)
ASSETS = (
    *SHELL_ASSETS,
    "governance-pairing.css",
    "governance-pairing.js",
    "case-pairing-data.js",
)
RESULTS = {
    "correct": "正确办结",
    "wrong": "关联错人",
    "wrong_equal": "等级相同，仍然错人",
    "missed": "可以办理，却没办成",
    "held": "正确暂缓",
}
# Expected A result and number of candidates per region. Held cases skip the lookup.
CASES = {
    "unique": ("correct", 1),
    "collision": ("missed", 2),
    "empty": ("missed", 0),
    "invalid": ("missed", 0),
    "stale": ("wrong", 1),
    "stale_equal": ("wrong_equal", 1),
    "unmatched": ("missed", 0),
    "other_region": ("correct", 1),
    "synced": ("correct", 1),
    "expired": ("held", None),
    "reassigned": ("held", None),
    "unlinked": ("held", None),
    "conflict": ("held", None),
    "cross_region": ("held", None),
}
CORRUPTIONS = (
    "d.schema='old'",
    "d.synthetic=false",
    "d.columns.delivery++",
    "d.cases.pop()",
    "d.cases[0].id='collision'",
    "d.cases[1].candidates=1",
    "d.cases[4].timing='same'",
    "d.cases[5].a='correct'",
    "d.cases[7].customer='PAIR_NOT_FOR_UI'",
    "d.cases[9].b='correct'",
    "d.summary.eligible--",
    "d.summary.a.wrong_equal=0",
)


def expected_report():
    rows = []
    for key, (result, count) in CASES.items():
        rows.append(
            {
                "id": key,
                "n": 4,
                "eligible": count is not None,
                "timing": "split" if key in ("stale", "stale_equal", "unmatched") else "same",
                "candidates": count,
                "a": result,
                "b": "held" if count is None else "correct",
            }
        )
    summary = {"total": 56, "eligible": 36, "blocked": 20}
    for mode in ("a", "b"):
        c = Counter()
        for row in rows:
            c[row[mode]] += row["n"]
        # Matching the visible value does not make a wrong customer a correct match.
        wrong = c["wrong"] + c["wrong_equal"]
        summary[mode] = {
            "returned": c["correct"] + wrong,
            "correct": c["correct"],
            "wrong": wrong,
            "wrong_equal": c["wrong_equal"],
            "missed": c["missed"],
            "unsafe": 0,
            "held": c["held"],
        }
    return {
        "schema": "case-pairing/v1",
        "synthetic": True,
        "regions": 4,
        "columns": {"order": 6, "customer": 4, "delivery": 2},
        "cases": rows,
        "summary": summary,
    }


def check_report(page, report):
    assert page.evaluate("window.CASE_PAIRING") == report
    options = page.locator("#pair-case option").evaluate_all("els => els.map(e => e.value)")
    assert options == list(CASES), options
    expect(page.locator("#pair-case")).to_have_accessible_name("实验条件")
    summary = page.locator("#pair-summary")
    expect(summary).to_be_visible()
    expect(summary.locator("[data-pair-count]")).to_have_count(8)
    for mode in ("a", "b"):
        for name in ("correct", "wrong", "missed", "held"):
            cell = summary.locator(f'[data-pair-count="{mode}-{name}"]')
            expect(cell).to_be_visible()
            expect(cell).to_have_text(str(report["summary"][mode][name]))
        tops = summary.locator(f'[data-pair-count^="{mode}-"]').evaluate_all(
            "cells => cells.map(el => Math.round(el.getBoundingClientRect().top))"
        )
        assert len(set(tops)) == (2 if page.viewport_size["width"] <= 380 else 1), (mode, tops)
    expect(summary).to_contain_text("56 张工单")
    expect(summary).to_contain_text("36 张应办，20 张应拦")
    expect(summary).to_contain_text("8 张错配中，4 张恰好返回相同等级")


def current(page, app, case, mode="a"):
    outcome = CASES[case][0]
    if mode == "b" and outcome != "held":
        outcome = "correct"
    expect(page).to_have_url(app + "#pairing/" + case + ("-b" if mode == "b" else ""))
    expect(page.locator("select#pair-case")).to_have_value(case)
    active = page.locator('#pairing [data-pair-mode][aria-pressed="true"]')
    expect(active).to_have_attribute("data-pair-mode", mode)
    result = page.locator("#pair-result")
    expect(result).to_be_visible()
    expect(result).to_have_attribute("data-result", outcome)
    expect(result).to_contain_text(RESULTS[outcome])
    delivery = "未返回业务字段" if outcome in ("held", "missed") else "订单状态、客户等级"
    expect(result.locator("dd").last).to_have_text(delivery)
    if mode == "a" and outcome != "held":
        expect(result).to_contain_text(f"本区候选 {CASES[case][1]} 人")
    if outcome in ("wrong", "wrong_equal"):
        expect(page.locator(".pa-diagram .mistake")).to_contain_text("乙")
    elif outcome == "correct":
        expect(page.locator(".pa-diagram .chosen")).to_contain_text("甲")
    else:
        expect(page.locator(".pa-diagram .chosen, .pa-diagram .mistake")).to_have_count(0)
    assert not re.search(
        r"\d{4,}|[\w.+-]+@[\w.-]+\.\w+|PAIR_NOT_FOR_UI",
        page.locator("#pairing").inner_html(),
    ), (case, mode, "unexpected personal data or test marker")


def navigation(page, app):
    page.locator('[data-pair-case="stale_equal"]').press("Enter")
    current(page, app, "stale_equal")
    expect(page.locator("#pair-case")).to_be_focused()
    page.go_back()
    current(page, app, "stale")
    page.go_forward()
    current(page, app, "stale_equal")
    page.go_back()
    current(page, app, "stale")
    page.locator('[data-pair-case="synced"]').press("Enter")
    current(page, app, "synced")
    expect(page.locator("#pair-case")).to_be_focused()
    for mode in ("a", "b"):
        page.keyboard.press("Tab")
        expect(page.locator(f'[data-pair-mode="{mode}"]')).to_be_focused()
    page.keyboard.press("Space")
    current(page, app, "synced", "b")
    page.reload()
    current(page, app, "synced", "b")
    page.locator('[data-pair-mode="a"]').press("Enter")
    current(page, app, "synced")
    for target in ("#request/bundle", "#map/customer.phone"):
        page.locator(f'#pairing a[href="{target}"]').click()
        expect(page).to_have_url(app + target)
        if target == "#request/bundle":
            expect(page.locator("#gov-case")).to_have_value("bundle")
        else:
            expect(page.locator(".emap-current")).to_have_attribute(
                "data-em-node", "customer.phone"
            )
        page.go_back()
        current(page, app, "synced")
    for key in ("__proto__", "stale-b-b", "PAIR_NOT_FOR_UI" + "x" * 8192):
        page.goto(app + "#pairing/" + key)
        current(page, app, "stale")
    for source in (
        "map/customer.phone",
        "map/order_masked.phone",
        "map/customer_masked.phone",
        "research",
    ):
        page.goto(app + "#" + source)
        if source.startswith("map/"):
            expect(page.locator(".emap-current")).to_have_attribute(
                "data-em-node", source.removeprefix("map/")
            )
        page.locator(f'#work a[href="{START}"]').click()
        current(page, app, "stale")
    for case in ("unique", "collision", "stale", "expired"):
        button = page.locator(f'#pairing [data-example="{case}"]')
        button.press("Enter")
        current(page, app, case)
        expect(button).to_have_attribute("aria-pressed", "true")


def fits(page, width, case, mode):
    layout(page)
    overflow = page.locator("#pairing *").evaluate_all(
        """els => els.filter(el => {
            const box = el.getBoundingClientRect();
            return box.width && box.height && (box.left < -1 || box.right > innerWidth + 1 ||
              (el.clientWidth && el.scrollWidth > el.clientWidth + 2));
        }).map(el => [el.tagName, el.id, el.className, el.clientWidth, el.scrollWidth])"""
    )
    assert not overflow, (width, case, mode, overflow[:5])


def layouts(page, app, report, folder):
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        # A fresh document per width keeps hash changes inside Chrome's history budget.
        page.goto("about:blank")
        page.goto(app + START)
        current(page, app, "stale")
        mode = "a"
        for case in CASES:
            page.select_option("#pair-case", case)
            for switch in (False, True):
                if switch:
                    mode = "b" if mode == "a" else "a"
                    page.locator(f'[data-pair-mode="{mode}"]').click()
                current(page, app, case, mode)
                fits(page, width, case, mode)
                if folder and case == "stale" and width in (390, 1440):
                    name = "stale" if mode == "a" else "stale-b"
                elif folder and case == "stale_equal" and mode == "a":
                    name = "equal"
                else:
                    continue
                page.evaluate("window.scrollTo(0, 0)")
                page.screenshot(path=folder / f"pairing-{name}-{width}.png", full_page=True)
        check_report(page, report)
        page.locator("#pair-summary summary").press("Enter")
        expect(page.locator("#pair-summary code")).to_be_visible()
        fits(page, width, "cross_region", mode)


def recovery(page, app):
    for mutation in CORRUPTIONS:
        # Replace the in-memory copy only. Retrying must fetch the original snapshot.
        page.evaluate(
            "() => {const d = structuredClone(window.CASE_PAIRING);"
            + mutation
            + ";window.CASE_PAIRING = d;location.hash = 'pairing/stale'}"
        )
        expect(page.locator("#pairing [role=alert]")).to_be_visible()
        expect(page.locator("#pair-result, #pair-summary")).to_have_count(0)
        expect(page.locator("#work")).not_to_contain_text("PAIR_NOT_FOR_UI")
        page.locator('[data-op="retry-pairing"]').click()
        current(page, app, "stale")
        page.select_option("#pair-case", "unique")
        current(page, app, "unique")


def verify(browser, app, report, folder=None):
    page = browser.new_page(
        offline=app == PAGE,
        service_workers="block",
        reduced_motion="reduce",
        viewport={"width": 1440, "height": 900},
    )
    page.set_default_timeout(5500)
    errors = []
    base = app.rsplit("/", 1)[0] + "/"
    allowed = {base + asset for asset in ASSETS}
    if app != PAGE:
        allowed.add(base + "api/governance/status")

    def readonly(route):
        request = route.request
        if request.method == "GET" and request.url in allowed:
            route.continue_()
        else:
            errors.append(("blocked request", request.method, request.resource_type))
            route.abort()

    def block_socket(socket):
        errors.append("blocked websocket")
        socket.close()

    page.context.route("**/*", readonly)
    page.context.route_web_socket("**/*", block_socket)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda res: errors.append(res.status) if res.status >= 400 else None)
    try:
        page.goto(app + "#request/bundle")
        expect(page.locator("#gov-case")).to_have_value("bundle")
        assert page.evaluate("window.CASE_PAIRING === undefined")
        page.locator(f'#work a[href="{START}"]').click()
        current(page, app, "stale")
        check_report(page, report)
        navigation(page, app)
        layouts(page, app, report, folder)
        recovery(page, app)
    finally:
        page.close()
    assert not errors, errors
    print(
        app,
        f"{len(CASES)} cases × 2 modes × {len(WIDTHS)} widths, keyboard, navigation, "
        f"{len(CORRUPTIONS)} invalid reports and recovery passed. Local GET only.",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        nargs="?",
        const=LIVE,
        choices=[LIVE],
        help="Also check the existing console at http://127.0.0.1:18860",
    )
    parser.add_argument("--screenshots", type=Path, help="Save offline full-page PNGs here")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run without -O to enable assertions")
    report = expected_report()
    raw = (WEB / "case-pairing-data.js").read_text(encoding="utf-8")
    payload = json.dumps(report, sort_keys=True, separators=(",", ":"))
    assert raw == f"window.CASE_PAIRING = {payload};\n", "Unexpected pairing snapshot content"
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw, server() as base:
        browser = pw.chromium.launch(channel="chrome")
        try:
            verify(browser, PAGE, report, args.screenshots)
            verify(browser, base + "/governance.html", report)
            if args.live:
                verify(browser, LIVE + "/governance.html", report)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
