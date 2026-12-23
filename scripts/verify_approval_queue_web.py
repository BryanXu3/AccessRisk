"""Check the aggregate approval queue in an offline Chrome tab and on isolated loopback."""

import argparse
import json
from decimal import ROUND_HALF_UP, Decimal
from itertools import product
from math import isclose
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_governance_web import PAGE, SHELL_ASSETS, WEB, layout, server

LIVE = "http://127.0.0.1:18860"
SNAPSHOT = "approval-queue-data.js"
ASSETS = (
    *SHELL_ASSETS,
    "governance-public.css",
    "governance-public.js",
    "public-groups-data.js",
    "governance-queue.css",
    "governance-queue.js",
    SNAPSHOT,
)
WIDTHS = (1440, 1031, 1024, 768, 390, 320)
GROUPS = {
    "split": ("row", "manager", "resource"),
    "budget": ("10", "5", "20"),
    "method": ("joint", "random", "peer", "manager", "resource", "peer_resource"),
}
CASES = tuple(product(*GROUPS.values()))
DEFAULT = ("row", "10", "joint")
START = "#queue/row-10-joint"
ROWS, DENIED = 32769, 1897
CORRUPTIONS = (
    "d.schema='obsolete'",
    "d.denied++",
    "d.folds--",
    "d.seeds.pop()",
    "d.splits.manager.seen.manager=1",
    "b.slots++",
    "delete b.methods.peer",
    "m.low=m.high+1",
    "m.hits=-1",
    "m.series.pop()",
    "m.series[0]++",
    "m.series[2]=0",
    "m.series[4]=NaN",
    "m.record='QUEUE_RECORD_SENTINEL'",
)


def snapshot():
    # Check the complete assignment before allowing Chrome to load the script.
    raw = (WEB / SNAPSHOT).read_bytes()
    report = json.loads(raw.removeprefix(b"window.APPROVAL_QUEUE = ").removesuffix(b";\n"))
    payload = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False)
    assert raw == f"window.APPROVAL_QUEUE = {payload};\n".encode()
    assert set(report) == {"schema", "rows", "denied", "approved", "seeds", "folds", "splits"}
    assert report["schema"] == "approval-queue/v1"
    assert (report["rows"], report["denied"], report["approved"]) == (ROWS, DENIED, ROWS - DENIED)
    assert report["folds"] == 5 and report["seeds"] == list(range(1213, 1218))
    assert set(report["splits"]) == set(GROUPS["split"])
    for split, group in report["splits"].items():
        assert set(group) == {"seen", "budgets"}
        seen = group["seen"]
        assert set(seen) == {"peer", "manager", "resource", "peer_resource"}
        assert all(type(v) is int and 0 <= v <= ROWS for v in seen.values())
        assert seen["peer_resource"] <= min(seen["peer"], seen["resource"])
        if split != "row":
            assert seen[split] == 0
        assert set(group["budgets"]) == set(GROUPS["budget"])
        for budget, cell in group["budgets"].items():
            slots = ROWS * int(budget) // 100
            cap = min(DENIED, slots)
            assert set(cell) == {"slots", "methods"} and cell["slots"] == slots
            methods = cell["methods"]
            assert set(methods) == set(GROUPS["method"])
            for name, result in methods.items():
                assert set(result) == {"hits", "low", "high", "series"}
                lo, hi, series = result["low"], result["high"], result["series"]
                assert type(lo) is type(hi) is int
                assert isinstance(series, list) and len(series) == 5
                assert all(type(v) in (int, float) and 0 <= v <= cap for v in series)
                assert 0 <= lo <= result["hits"] == series[0] <= hi <= cap
                # Holding out every occurrence of a key gives every test row the same score.
                if name in seen and seen[name] == 0:
                    assert result == methods["random"], (split, budget, name)
    return report, raw


def decimal(value):
    return str(Decimal(str(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def metrics(cell, result):
    hits = result["hits"]
    random = cell["methods"]["random"]["hits"]
    delta = hits - random
    gap = "与随机相同"
    if abs(delta) >= 0.05:
        gap = ("多 " if delta > 0 else "少 ") + decimal(abs(delta)) + " 条"
    return {
        "hits": decimal(hits),
        "slots": str(cell["slots"]),
        "random": decimal(random),
        "gap": gap,
        "coverage": f"{100 * hits / DENIED:.1f}%",
        "precision": f"{100 * hits / cell['slots']:.1f}%",
        "left": decimal(DENIED - hits),
        "low": str(result["low"]),
        "high": str(result["high"]),
        "min": decimal(min(result["series"])),
        "max": decimal(max(result["series"])),
    }


def current(page, app, report, case):
    expect(page).to_have_url(app + "#queue/" + "-".join(case))
    split, budget, method = case
    cell = report["splits"][split]["budgets"][budget]
    result = cell["methods"][method]
    expected = metrics(cell, result)
    state = page.locator("#queue-lab").evaluate(
        r"""(lab, [groups, fields]) => {
            const visible = el => el.checkVisibility({visibilityProperty: true, opacityProperty: true});
            const controls = groups.map(group => {
                const key = 'data-q-' + group;
                return [...lab.querySelectorAll('button[' + key + ']')]
                    .filter(el => visible(el) && !el.disabled && el.tabIndex >= 0)
                    .map(el => [el.getAttribute(key), el.getAttribute('aria-pressed')]);
            });
            const text = el => el.textContent.trim().replaceAll(',', '');
            const values = Object.fromEntries(fields.map(name => {
                const els = lab.querySelectorAll('#q-' + name);
                return [name, els.length === 1 && visible(els[0]) ? text(els[0]) : null];
            }));
            const chart = [...lab.querySelectorAll('button[data-q-method]')].map(el => [
                el.dataset.qMethod, text(el.querySelector('b')), el.getAttribute('aria-label'),
                Number(el.querySelector('.aq-amount').getAttribute('width')) /
                    el.querySelector('svg').viewBox.baseVal.width
            ]);
            const rounds = [...lab.querySelectorAll('#q-rounds li')].map(el => [
                text(el.querySelector('span')), text(el.querySelector('b'))
            ]);
            const records = /@(?:relation|attribute|data)\b|(?:^|[\s>])[01](?:,\s*\d+){9}(?=$|[\s<])/i;
            const raw = records.test(lab.innerHTML) || !!lab.querySelector('a[download],input[type=file]');
            const overflow = [...lab.querySelectorAll('*')].filter(el => {
                const box = el.getBoundingClientRect();
                return box.width && box.height && (box.left < -1 || box.right > innerWidth + 1 ||
                    (el.clientWidth && el.scrollWidth > el.clientWidth + 2));
            }).map(el => [el.tagName, el.id, el.className, el.clientWidth, el.scrollWidth]);
            const fits = document.documentElement.scrollWidth <= innerWidth;
            return {controls, values, chart, rounds, raw, overflow, fits};
        }""",
        [list(GROUPS), list(expected)],
    )
    for group, selected, actual in zip(GROUPS.values(), case, state["controls"], strict=True):
        assert sorted(actual) == sorted([k, str(k == selected).lower()] for k in group), (
            case,
            selected,
            actual,
        )
    assert not state["raw"], "Unexpected raw record or transfer control"
    assert state["values"] == expected, (case, state["values"], expected)
    for key, count, label, fraction in state["chart"]:
        hits = cell["methods"][key]["hits"]
        assert count == decimal(hits) and count in label.replace(",", ""), (case, key, count)
        assert f"{100 * hits / DENIED:.1f}%" in label, (case, key, label)
        assert isclose(fraction, hits / DENIED), (case, key, fraction)
    assert state["rounds"] == [
        [f"种子 {seed}" + (" · 主" if seed == 1213 else ""), decimal(value) + " 条"]
        for seed, value in zip(report["seeds"], result["series"], strict=True)
    ], (case, state["rounds"])
    assert state["fits"] and not state["overflow"], (
        page.viewport_size["width"],
        case,
        state["overflow"][:6],
    )


def button(page, group, value):
    return page.locator(f'#queue-lab button[data-q-{group}="{value}"]')


def navigation(page, app, report):
    for source in ("#research", "#research/public"):
        page.goto(app + source)
        entry = page.locator(f'#work a[href="{START}"]')
        expect(entry).to_be_visible()
        if source == "#research":
            assert page.evaluate("window.APPROVAL_QUEUE === undefined")
        entry.press("Enter")
        current(page, app, report, DEFAULT)
        assert page.evaluate("window.APPROVAL_QUEUE") == report

    splits = page.locator("#queue-lab button[data-q-split]")
    splits.first.focus()
    page.keyboard.press("Tab")
    expect(splits.nth(1)).to_be_focused()
    prior = DEFAULT
    for index, (group, value, key) in enumerate(
        (
            ("split", "resource", "Enter"),
            ("budget", "20", "Space"),
            ("method", "peer_resource", "Enter"),
        )
    ):
        control = button(page, group, value)
        control.press(key)
        choice = (*prior[:index], value, *prior[index + 1 :])
        current(page, app, report, choice)
        expect(control).to_be_focused()
        page.go_back()
        current(page, app, report, prior)
        page.go_forward()
        current(page, app, report, choice)
        prior = choice
    page.reload()
    current(page, app, report, prior)
    for invalid in (
        "__proto__-5-peer",
        "resource-99-joint",
        "manager-5-unknown",
        "row-10-joint-extra",
    ):
        page.goto(app + "#queue/" + invalid)
        current(page, app, report, DEFAULT)


def layouts(page, app, report, folder):
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        # Use a fresh document to stay within Chrome's history update limit.
        page.goto("about:blank")
        page.goto(app + START)
        previous = DEFAULT
        for case in CASES:
            for group, old, new in zip(GROUPS, previous, case, strict=True):
                if old != new:
                    button(page, group, new).click()
            current(page, app, report, case)
            previous = case
            if folder and case in (DEFAULT, ("resource", "10", "resource")):
                page.evaluate("window.scrollTo(0, 0)")
                page.screenshot(path=folder / f"queue-{'-'.join(case)}-{width}.png", full_page=True)
            if case == DEFAULT:
                for summary in page.locator("#queue-lab details summary").all():
                    summary.press("Enter")
                expect(page.locator("#q-rounds")).to_be_visible()
                current(page, app, report, case)
        layout(page)
        assert page.evaluate("window.APPROVAL_QUEUE") == report


def retry(page, app, report):
    expect(page.locator("#queue-lab [role=alert]")).to_be_visible()
    expect(page.locator("#queue-lab #q-hits, #queue-lab [data-q-method]")).to_have_count(0)
    assert "QUEUE_RECORD_SENTINEL" not in page.locator("#work").inner_html()
    page.locator('[data-op="retry-queue"]').press("Enter")
    expect(page.locator("#queue-lab #q-hits")).to_be_visible()
    current(page, app, report, DEFAULT)
    assert page.evaluate("window.APPROVAL_QUEUE") == report


def recovery(page, app, report):
    for mutation in CORRUPTIONS:
        # Mutate a throwaway in-memory copy, then require a fresh snapshot on retry.
        page.evaluate(
            "() => {const d=structuredClone(window.APPROVAL_QUEUE);"
            "const b=d.splits.row.budgets['10'],m=b.methods.joint;"
            + mutation
            + ";window.APPROVAL_QUEUE=d;location.hash='queue/row-10-joint'}"
        )
        retry(page, app, report)
        button(page, "method", "random").click()
        current(page, app, report, ("row", "10", "random"))
    if app != PAGE:
        page.route("**/" + SNAPSHOT, lambda route: route.abort(), times=1)
        page.goto("about:blank")
        page.goto(app + START)
        retry(page, app, report)


def verify(browser, app, report, raw, folder=None):
    page = browser.new_page(
        offline=app == PAGE,
        service_workers="block",
        reduced_motion="reduce",
        viewport={"width": 1440, "height": 900},
    )
    page.set_default_timeout(5500)
    errors = []
    base = app.rsplit("/", 1)[0] + "/"
    allowed = {base + name for name in ASSETS}
    if app != PAGE:
        allowed.add(base + "api/governance/status")

    verified_etag = None

    def readonly(route):
        nonlocal verified_etag
        request = route.request
        if request.method != "GET" or request.url not in allowed:
            errors.append(("blocked", request.method, request.resource_type))
            route.abort()
        elif app != PAGE and request.url == base + SNAPSHOT:
            response = route.fetch(max_redirects=0)
            etag = response.headers.get("etag")
            if response.status == 200 and response.body() == raw:
                verified_etag = etag
            elif not (
                response.status == 304
                and verified_etag
                and request.headers.get("if-none-match") == etag == verified_etag
            ):
                errors.append("Unexpected approval queue snapshot")
                route.abort()
                return
            route.fulfill(response=response)
        else:
            route.continue_()

    def block_socket(socket):
        errors.append("blocked websocket")
        socket.close()

    page.context.route("**/*", readonly)
    page.context.route_web_socket("**/*", block_socket)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "response",
        lambda res: errors.append(res.status) if res.status >= 300 and res.status != 304 else None,
    )
    try:
        navigation(page, app, report)
        layouts(page, app, report, folder)
        recovery(page, app, report)
    finally:
        page.close()
    assert not errors, errors
    print(
        app,
        f"{len(CASES)} combinations × {len(WIDTHS)} widths, 11 metrics, chart, rounds, keyboard, history, "
        f"{len(CORRUPTIONS)} malformed snapshots and retry passed. Local GET only.",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--live", nargs="?", const=LIVE, choices=[LIVE], help="Also check the local console"
    )
    parser.add_argument("--screenshots", type=Path, help="Save offline full-page PNGs here")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run without -O to enable assertions")
    report, raw = snapshot()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw, server() as base:
        browser = pw.chromium.launch(channel="chrome")
        try:
            verify(browser, PAGE, report, raw, args.screenshots)
            verify(browser, base + "/governance.html", report, raw)
            if args.live:
                verify(browser, LIVE + "/governance.html", report, raw)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
