"""Exercise the offline study and real POST endpoint using an isolated replay root."""

import argparse
import json
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
WIDTHS = (1440, 1280, 390, 320)
PAGE = (ROOT / "web/bounds.html").as_uri()
LABELS = {
    "alignment_unknown": "证据不足",
    "aligned_access": "授权一致",
    "permission_drift": "权限漂移",
}
SERVE = """
from pathlib import Path
import sys
from accessrisk.replay_server import ReplayServer
with ReplayServer(0, root=Path(sys.argv[1])) as server:
    print(server.server_port, flush=True)
    server.serve_forever()
"""


@contextmanager
def isolated_server(directory):
    with TemporaryDirectory(dir=directory, prefix="bounds-preview-") as name:
        root = Path(name)
        for filename in (
            "web/bounds.html",
            "web/bounds.css",
            "web/bounds.js",
            "web/bounds-data.js",
            "web/iam-replay-data.js",
            "RELEASE.json",
            "results/pilot-v3/alignment.json",
            "results/pilot-v3/postgres-native.json",
            "results/pilot-v3/iam-native.json",
            "results/pilot-v3/controlled-labels.json",
        ):
            (root / filename).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / filename, root / filename)
        with (
            (root / "server.log").open("w+", encoding="utf-8") as log,
            subprocess.Popen(
                [sys.executable, "-c", SERVE, root],
                cwd=ROOT,
                stdout=subprocess.PIPE,
                stderr=log,
                text=True,
            ) as child,
        ):
            try:
                port = child.stdout.readline().strip()
                if not port.isdigit():
                    log.seek(0)
                    raise RuntimeError(log.read())
                yield f"http://127.0.0.1:{port}/bounds.html"
            finally:
                child.terminate()
                child.wait(timeout=10)


def layout(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.url
    assert page.evaluate("""() => {
        const visible = [...document.querySelectorAll("main svg text, table, select")]
            .map(element => element.getBoundingClientRect()).filter(box => box.width);
        return visible.every(box => box.left >= -1 && box.right <= innerWidth+1);
    }"""), page.url


def capture(page, directory, name):
    if directory:
        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(path=directory / f"bounds-{name}.png", full_page=True)


def choose_case(page, name):
    if page.viewport_size["width"] > 870:
        page.locator(f'#cases input[value="{name}"] + span').click()
    else:
        page.locator("#case-select").select_option(name)


def radio(page, field, value):
    page.locator(f'input[name="{field}"][value="{value}"] + span').click()


def displayed(page, row):
    expect(page.locator("#verdict")).to_have_text(LABELS[row["bounds"]])
    expect(page.locator("#methods .verdict")).to_have_text(
        [LABELS[row[method]] for method in ("tenant", "path", "bounds", "exact")]
    )
    expect(page.locator("#graph svg")).to_have_count(1)
    expect(page.locator("#graph .edge")).to_have_count(len(row["frontier"]))
    assert page.locator("#graph svg").get_attribute("aria-label")
    layout(page)


def check_offline(browser, width, report, output):
    errors, requests = [], []
    page = browser.new_page(viewport={"width": width, "height": 920}, offline=True)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda request: requests.append(request.url))
    page.goto(PAGE)
    expect(page).to_have_url(PAGE + "#alternate")
    expect(page.locator("#band")).to_be_disabled()
    expect(page.locator("#case-title")).to_have_text("有效直授仍在")
    capture(page, output, f"{width}-alternate")
    expect(page.locator("#cases input")).to_have_count(len(report["scenarios"]))
    if width > 870:
        page.locator("#cases input:checked").press("ArrowDown")
        expect(page).to_have_url(PAGE + "#redundant")
    for entry in report["scenarios"]:
        choose_case(page, entry["id"])
        expect(page).to_have_url(PAGE + "#" + entry["id"])
        expect(page.locator("#case-title")).to_have_text(entry["title"])
        displayed(page, entry["late"])
        radio(page, "stage", "early")
        expect(page).to_have_url(PAGE + "#" + entry["id"] + "?stage=early")
        displayed(page, entry["early"])
        page.locator("#stages input:checked").press("ArrowRight")
        displayed(page, entry["late"])
    page.locator('a[href="#research"]').press("Enter")
    expect(page.locator("#split-summary strong")).to_have_text(["0", "22"])
    radio(page, "coverage-control", "other-user")
    expect(page.locator("#coverage-table tbody tr").nth(3).locator("td")).to_have_text(
        ["0 / 3", "3 / 3", "3 / 3", "3 / 3"]
    )
    layout(page)
    capture(page, output, f"{width}-research")
    page.locator('a[href="#public"]').click()
    expect(page).to_have_url(PAGE + "#public")
    expect(page.locator("#concentration")).to_contain_text("24 次")
    check_public(page, exhaustive=width in (1440, 320))
    page.goto(PAGE + "#public")
    expect(page.locator("#cohort b")).to_have_text("246 / 546 个条件可比较")
    layout(page)
    capture(page, output, f"{width}-public")
    page.goto(PAGE + "#native?ms=700")
    expect(page).to_have_url(PAGE + "#native")
    expect(page.locator("#band")).to_have_value("150")
    assert not errors, errors
    assert all(url.startswith("file:") for url in requests), requests
    page.close()


def check_public(page, exhaustive):
    data = page.evaluate("window.IAM_REPLAY")
    if exhaustive:
        for item in data["cells"] + data["totals"]:
            radio(page, "paths", item["paths"])
            radio(page, "deltas", item["delta_s"])
            radio(page, "offsets", item.get("offset_s", "all"))
            check_public_cell(page, item)
    page.locator("#fixed").check()
    expect(page.locator("#offsets input:checked")).to_be_disabled()
    for item in data["common_support"]:
        radio(page, "paths", item["paths"])
        radio(page, "deltas", item["delta_s"])
        check_public_cell(page, item)
    page.reload()
    expect(page.locator("#fixed")).to_be_checked()
    check_public_cell(page, data["common_support"][-1])


def check_public_cell(page, item):
    expect(page.locator("#cohort b")).to_have_text(
        f"{item['eligible']} / {item['candidates']} 个条件可比较"
    )
    actual = page.locator("#public-table tbody tr").evaluate_all(
        "rows => rows.map(row=>Array.from(row.querySelectorAll('td'), td=>td.textContent))"
    )
    assert actual == [
        [str(item[k].get(f, "—")) for f in ("allowed", "no_path", "unknown", "unsafe", "abstained")]
        for k in ("point", "guard", "bounds", "exact", "shared", "independent")
    ], page.url
    layout(page)


def set_band(page, value):
    page.locator("#band").evaluate(
        "(el, ms) => {el.value=ms;el.dispatchEvent(new Event('input',{bubbles:true}))}", value
    )


def check_online(browser, base, width, output):
    page = browser.new_page(viewport={"width": width, "height": 940})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base + "#native?ms=506")
    expect(page.locator("#band-value")).to_have_text("±506 ms")
    expect(page.locator("#verdict")).to_have_text("权限漂移")
    page.locator("#band").press("ArrowRight")
    expect(page.locator("#band-value")).to_have_text("±507 ms")
    expect(page.locator("#verdict")).to_have_text("证据不足")
    radio(page, "stage", "early")
    expect(page).to_have_url(base + "#native?stage=early&ms=507")
    page.reload()
    expect(page.locator("#band-value")).to_have_text("±507 ms")
    expect(page.locator("#graph .edge")).to_have_count(0)
    radio(page, "stage", "late")
    for value in (1000, 0):
        set_band(page, value)
        expect(page.locator("#band-value")).to_have_text(f"±{value:,} ms")
        layout(page)
    page.locator("#reset").click()
    expect(page).to_have_url(base + "#native")
    page.route("**/api/bounds", lambda route: route.fulfill(status=503), times=1)
    set_band(page, 700)
    expect(page.locator("#band-tip")).to_have_class("note error")
    expect(page.locator("#band")).to_have_value("150")
    expect(page.locator("#verdict")).to_have_text("权限漂移")
    expect(page).to_have_url(base + "#native")
    page.route(
        "**/api/bounds",
        lambda route: route.fulfill(json={"id": "alternate", "band_ms": 99}),
        times=1,
    )
    set_band(page, 99)
    expect(page.locator("#band-tip")).to_have_class("note error")
    expect(page.locator("#case-title")).to_have_text("原始退组")
    expect(page.locator("#band")).to_have_value("150")
    # Hold a valid response past a case switch, even if the browser tries to cancel it.
    page.evaluate("""() => {
        const fetch = window.fetch;
        window.fetch = async (url, options) => {
            const response = await fetch(url, {...options,signal:undefined});
            window.waiting = true;
            await new Promise(resolve => window.releaseReplay = resolve);
            return response;
        };
    }""")
    set_band(page, 970)
    page.wait_for_function("window.waiting === true")
    choose_case(page, "alternate")
    expect(page).to_have_url(base + "#alternate")
    page.evaluate("window.releaseReplay()")
    page.wait_for_function("document.querySelector('#case-title').textContent === '有效直授仍在'")
    expect(page.locator("#verdict")).to_have_text("授权一致")
    expect(page.locator("#band")).to_have_value("150")
    layout(page)
    capture(page, output, f"{width}-live")
    assert not errors, errors
    page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    report = json.loads(
        subprocess.check_output(
            [sys.executable, ROOT / "scripts/study_bounds.py", "--json"], cwd=ROOT
        )
    )
    with isolated_server(args.screenshots) as base, sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome", headless=True)
        for width in WIDTHS:
            check_offline(browser, width, report, args.screenshots)
            check_online(browser, base, width, args.screenshots)
            print(
                f"{width}px passed offline, live, keyboard, error and stale-response checks.",
                flush=True,
            )
        browser.close()


if __name__ == "__main__":
    main()
