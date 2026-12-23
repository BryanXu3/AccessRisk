"""Exercise the read-only PostgreSQL evidence viewer without connecting to a database."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_governance_web import PAGE, WEB, server

LIVE = "http://127.0.0.1:18860/governance.html"
START = "#acceptance/inherited"
PHONE = START + "?cell=south.phone"
ACTIVE = "[data-cell][aria-pressed=true]"
STATES = {"visible": "返回 1 行", "filtered": "返回 0 行", "denied": "查询被拒绝"}
FIELDS = ("订单号", "客户大区", "收件手机尾号", "履约状态", "售后进度", "服务名称", "额外控制列")
NAMES = ("华东", "华南", "西区", "华北")
# Each click is read back immediately from the rendered details, independent of page helpers.
DETAIL = """() => {
    const panel = document.querySelector('#ga-observed');
    const active = document.querySelectorAll('[data-cell][aria-pressed=true]');
    const value = selector => panel.querySelector(selector).textContent;
    return [active.length,active[0].dataset.cell,active[0].tabIndex,active[0].textContent,
            active[0].getAttribute('aria-label'),value('h3'),value('.ga-badge'),
            ...[...panel.querySelectorAll('dd')].map(el=>el.textContent),
            panel.querySelector('a')?.hash || '',value('p'),location.hash];
}"""


def probe(page, data, row):
    case = row["id"]
    counts = row["counts"]
    expect(page.locator("#ga-case")).to_have_value(case)
    expect(page.locator(".ga-metrics dd")).to_have_text(
        [str(counts[k]) for k in ("expected", "visible", "extra", "missing", "bad_mask")]
    )
    expect(page.locator(".ga-overview .ga-badge")).to_have_text(
        "验收通过" if row["passed"] else "验收未通过"
    )
    expect(page.locator(".ga-routes span")).to_have_text(
        ["生效" if row[k] else "无" for k in ("direct_path", "group_path")]
    )
    expect(page.locator(".ga-routes + p b")).to_have_text(
        ["有" if row["table_select"] else "无", f"{sum(row['column_select'])} / 7"]
    )
    expect(page.locator(".ga-matrix thead th")).to_have_text(["查询字段", *NAMES])
    expect(page.locator(".ga-matrix tbody th code")).to_have_text(data["columns"])
    assert page.locator("[data-cell]").count() == 28
    default = page.locator(ACTIVE).get_attribute("data-cell")
    visible = set()
    for r, area in enumerate(data["regions"]):
        for c, col in enumerate(data["columns"]):
            cell = f"{area}.{col}"
            state = row["cells"][r][c]
            want = row["expected"] == "approved" and r == 0 and c < 6
            mismatch = col == "phone" and row["mask"][r] == "mismatch"
            if state == "visible":
                visible.add(cell)
                label = "错值" if mismatch else "可见" if want else "多开"
            else:
                label = "缺少" if want else "拒绝" if state == "denied" else "0 行"
            invalid = mismatch or want != (state == "visible")
            page.locator(f'[data-cell="{cell}"]').click()
            *detail, note, route = page.evaluate(DETAIL)
            assert detail == [
                1,
                cell,
                0,
                label,
                f"{NAMES[r]}，{FIELDS[c]}，{label}，{STATES[state]}",
                f"{NAMES[r]} · {FIELDS[c]}",
                "需处理" if invalid else "符合预期",
                "应可读" if want else "不可见",
                "是" if row["column_select"][c] else "否",
                STATES[state],
                f"#map/order_masked.{col}" if c < 6 else "",
            ], (case, cell, detail)
            assert route == "#acceptance/" + case + ("" if cell == default else "?cell=" + cell)
            if col == "phone" and state == "visible":
                assert ("不符" if mismatch else "一致") in note
            assert ("42501" in note) == (state == "denied")
    return visible


def study(page, app, data):
    seen = {}
    for row in data["cases"]:
        # Fresh documents verify deep links and isolate the browser's history update budget.
        page.goto("about:blank")
        page.goto(app + "#acceptance/" + row["id"])
        expect(page.locator("#ga-case option")).to_have_count(10)
        assert page.evaluate("window.GRANT_ACCEPTANCE") == data
        seen[row["id"]] = probe(page, data, row)
    assert {r["id"] for r in data["cases"] if r["passed"]} == {"matched", "repaired", "revoked"}
    base = seen["matched"]
    assert base == seen["bad_mask"] == seen["repaired"] and len(base) == 6
    assert seen["missing_column"] == base - {"east.service"}
    assert seen["table_grant"] == base | {"east.control_only"} and len(seen["wide_rows"]) == 24
    assert not (seen["no_policy"] or seen["revoked"])
    assert len(seen["inherited"]) == 14
    assert seen["residual"] == {
        f"{area}.{col}" for area in ("east", "south") for col in ("region", "phone", "control_only")
    }
    combined_only = seen["inherited"] - base - seen["residual"]
    assert combined_only == {"south." + c for c in ("order_id", "state", "service", "case_status")}
    return combined_only


def navigation(page, app, extra):
    page.goto(app + START)
    active = page.locator(ACTIVE)
    expect(active).to_have_attribute("data-cell", "south.order_id")
    active.focus()
    for key, cell in [
        ("Up", "south.order_id"),
        ("Left", "east.order_id"),
        ("Right", "south.order_id"),
        ("Down", "south.region"),
        ("Down", "south.phone"),
    ]:
        page.keyboard.press("Arrow" + key)
        expect(active).to_have_attribute("data-cell", cell)
        expect(active).to_be_focused()
    expect(page).to_have_url(app + PHONE)
    page.reload()
    expect(active).to_have_attribute("data-cell", "south.phone")
    toggle = page.locator("#ga-highlight")
    toggle.press("Space")
    assert set(page.locator(".ga-marked").evaluate_all("els=>els.map(e=>e.dataset.cell)")) == extra
    toggle.press("Enter")
    expect(page.locator(".ga-marked")).to_have_count(0)
    page.click("#ga-observed a")
    expect(page.locator(".emap-current")).to_have_attribute("data-em-node", "order_masked.phone")
    page.go_back()
    expect(active).to_have_attribute("data-cell", "south.phone")
    page.select_option("#ga-case", "residual")
    expect(page).to_have_url(app + "#acceptance/residual")
    page.go_back()
    expect(page).to_have_url(app + PHONE)
    page.go_forward()
    expect(page.locator("#ga-case")).to_have_value("residual")
    page.goto(app + "#acceptance/unknown?cell=unknown")
    expect(page).to_have_url(app + START)


def layouts(page, folder):
    # Exercise the selector for every case at every breakpoint. The main region is replaced.
    ids = page.locator("#ga-case option").evaluate_all("els=>els.map(e=>e.value)")
    ids.remove("inherited")
    for width in (1440, 1280, 1024, 900, 768, 390, 320):
        page.set_viewport_size({"width": width, "height": 900})
        for case in [*ids, "inherited"]:
            old = page.locator("#ga-case").element_handle()
            page.select_option("#ga-case", case)
            old.wait_for_element_state("hidden")
            expect(page.locator("#ga-case")).to_have_value(case)
            if case == "inherited":
                page.locator(".ga-method summary").press("Enter")
                method = page.locator(".ga-method")
                for metric in ("280", "74 次", "134 次", "72 次", "33 项", "7 项", "1 项"):
                    expect(method).to_contain_text(metric)
                page.click('[data-cell="north.control_only"]')
                if width <= 900:
                    page.click("#ga-peek")
                    expect(page.locator("#ga-observed")).to_be_focused()
                    expect(page.locator("#ga-observed")).to_be_in_viewport()
                page.click('[data-cell="south.order_id"]')
                page.click("#ga-highlight")
            assert page.evaluate("""()=>document.documentElement.scrollWidth<=innerWidth &&
              [...document.querySelectorAll('#work *')].every(el=>{
                const b=el.getBoundingClientRect();
                return !b.width || (b.x>=-1 && b.right<=innerWidth+1 &&
                  (!el.clientWidth || el.scrollWidth<=el.clientWidth+2));
              })"""), (case, width)
        if folder:
            page.evaluate("window.scrollTo({top:0,behavior:'instant'})")
            page.screenshot(path=folder / f"acceptance-{width}.png", full_page=True)


def corruption(page):
    # Change only this renderer's object, leaving every file and service untouched.
    for mutation in [
        "d.totals.cells--",
        "d.schema='old'",
        "r.cells[1][0]='denied'",
        "r.group_path=false",
        "r.table_select=true",
        "r.mask[1]='mismatch'",
        "d.postgres='INVALID_VERSION'",
    ]:
        page.evaluate(
            "()=>{const d=window.GRANT_ACCEPTANCE,r=d.cases[4];"
            + mutation
            + ";location.hash='acceptance/matched'}"
        )
        retry = page.locator('[data-op="retry-acceptance"]')
        expect(retry).to_be_visible()
        expect(page.locator("[data-cell]")).to_have_count(0)
        expect(page.locator("#work")).not_to_contain_text("INVALID_VERSION")
        retry.click()
        expect(page.locator("#ga-case")).to_have_value("matched")
        page.locator("#ga-case").select_option("inherited")
        expect(page.locator("#ga-highlight")).to_be_visible()


def run(browser, app, data, folder):
    errors = []
    page = browser.new_page(
        offline=app == PAGE, reduced_motion="reduce", viewport={"width": 1440, "height": 920}
    )

    def readonly(route):
        req = route.request
        if req.method == "GET" and req.url.startswith(app.rsplit("/", 1)[0] + "/"):
            route.continue_()
        else:
            errors.append((req.method, req.url))
            route.abort()

    page.route("**/*", readonly)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(5000)
    extra = study(page, app, data)
    navigation(page, app, extra)
    layouts(page, folder if app == PAGE else None)
    corruption(page)
    page.close()
    assert not errors, errors
    print(app, "10 cases, 280 clicks, keyboard, routes, layouts and recovery passed", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Also read the existing 18860 console")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True, parents=True)
    raw = (WEB / "grant-acceptance-data.js").read_text()
    data = json.loads(raw.removeprefix("window.GRANT_ACCEPTANCE = ").removesuffix(";\n"))
    with server() as origin, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        apps = [PAGE, origin + "/governance.html"]
        if args.live:
            apps.append(LIVE)
        for app in apps:
            run(browser, app, data, args.screenshots)
        browser.close()


if __name__ == "__main__":
    main()
