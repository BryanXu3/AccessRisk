"""Exercise shared-role review offline and on an isolated local replay server in Chrome."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_governance_web import PAGE, WEB, layout, server

API = "/api/governance/shared"
WIDTHS = (1440, 1031, 768, 390, 320)
CASES = {
    "base~cheap": ("少改 1 处", [4, 0, 0, 540]),
    "duty~least": ("6 名客服改用订单只读", [16, 0, 0, 0]),
    "split~least": ("只给复核员单独加导出", [6, 0, 0, 0]),
    "expiry~reused": ("第 4 天起", [5, 0, 108, 0]),
}


def active(page, route):
    key, name = route.split("~")
    expect(page.locator('[data-case][aria-pressed="true"]')).to_have_attribute("data-case", key)
    row = page.locator('.gs-row[aria-pressed="true"]')
    expect(row).to_have_attribute("data-plan", name)
    assert page.url.endswith("#shared/" + route), page.url
    return row


def fit(page):
    layout(page)
    overflow = page.locator(
        "#shared-review :is(.g-panel,button,a,select,input,summary,.gs-grid>span,.gs-person>div)"
    ).evaluate_all("""items => items.filter(el=>{
      const rect = el.getBoundingClientRect();
      return rect.width > 0 && (rect.left < -1 || rect.right > innerWidth+1 ||
        el.scrollWidth > el.clientWidth+2 && el.tagName !== 'INPUT');
    }).map(el=>el.outerHTML.slice(0,130))""")
    assert not overflow, (page.url, overflow)


def open_case(page, app, route):
    page.goto(app + "#shared/" + route)
    return active(page, route)


def shot(page, directory, name):
    if directory:
        page.evaluate("()=>{document.activeElement.blur();window.scrollTo(0,0)}")
        page.screenshot(
            animations="disabled",
            path=directory / f"{page.viewport_size['width']}-{name}.png",
            full_page=True,
        )


def scenarios(page, app, shots):
    for route, (text, metrics) in CASES.items():
        row = open_case(page, app, route)
        expect(page.locator(".gs-answer-panel h2")).to_contain_text(text)
        expect(row.locator(":scope > span").nth(1)).to_have_text(str(metrics[0]))
        values = row.locator(":scope > span").all_text_contents()
        assert values[1:] == [f"{n:,}" for n in metrics], values
        expect(page.locator("[data-verify]")).to_have_count(int(app != PAGE))
        fit(page)
        shot(page, shots, route)
    day = page.locator("#gs-day")
    reading = page.locator("#gs-day-result")
    expect(day).to_have_value("4")
    expect(reading).to_contain_text("缺口 4 项")
    day.press("ArrowLeft")
    expect(reading).to_contain_text("第 3 天")
    expect(reading).to_contain_text("缺口 0 项")
    day.press("End")
    expect(reading).to_contain_text("第 30 天")
    expect(reading).to_contain_text("缺口 4 项")
    page.locator("[data-people]").press("Enter")
    expect(page.locator("#gs-people summary")).to_be_focused()
    expect(page.locator("[data-member]")).to_have_count(9)
    person = page.locator('[data-member="E901"]')
    expect(person).to_contain_text("108 项天")
    expect(person.locator('[data-label="第 1 天"]')).to_have_text("脱敏查单、导出订单")
    expect(person.locator('[data-label="第 30 天"]')).to_have_text("脱敏查单")
    expect(page.locator('[data-member="E108"]')).to_contain_text("旧岗权限组")
    expect(page.locator('[data-member="E109"]')).to_contain_text("直接授权 · E109-G2")
    expect(page.locator("#gs-people")).to_contain_text("华南订单只读 6 项始终保留")
    for target in ("#gs-method", "#gs-pg"):
        page.locator(target + " summary").press("Enter")
    expect(page.locator("#gs-pg")).to_contain_text("17,052")
    expect(page.locator("#gs-pg")).to_contain_text("4、4、0、0")
    fit(page)
    if page.viewport_size["width"] == 1440:
        shot(page, shots, "expiry-evidence")


def interact(page, app):
    open_case(page, app, "base~least")
    page.locator('[data-guess="0"]').press("Enter")
    active(page, "base~3-raw")
    expect(page.locator(".gs-answer")).to_contain_text("还要撤掉")
    expect(page.locator(".gs-answer-panel h2")).to_contain_text("2 人越界")
    page.locator('[data-guess="1"]').press("Enter")
    expect(page.locator(".gs-answer")).to_contain_text("猜对了")
    page.locator("#gs-mode").select_option("cheap")
    active(page, "base~3-cheap")
    expect(page.locator("#gs-mode")).to_be_focused()
    board = page.locator('.gs-editor input[value="2"]')
    board.press("Space")
    active(page, "base~1-cheap")
    expect(board).to_be_focused()
    page.locator('.gs-editor input[value="1"]').press("Space")
    expect(page.locator(".gs-editor-note")).to_contain_text("至少保留")
    page.go_back()
    active(page, "base~3-cheap")
    page.go_forward()
    active(page, "base~1-cheap")
    page.locator('[data-case="duty"]').press("Enter")
    active(page, "duty~1-cheap")
    expect(page.locator(".gs-blocked")).to_contain_text("订单只读")
    expect(page.locator("[data-verify],#gs-people")).to_have_count(0)
    page.locator('[data-plan="local"]').click()
    active(page, "duty~local")
    fit(page)
    page.locator("[data-solve]").click()
    active(page, "duty~least")
    page.locator('[data-case="split"]').click()
    active(page, "split~least")
    expect(page.locator('[data-member="E901"]')).to_contain_text("保留，加导出订单")
    page.locator('[data-case="expiry"]').click()
    page.locator('[data-guess="1"]').click()
    active(page, "expiry~reused")
    page.locator("[data-reset]").click()
    active(page, "expiry~original")
    page.locator('[data-plan="off"]').click()
    active(page, "expiry~off")
    expect(page.locator(".gs-answer-panel h2")).to_contain_text("7 人从第 1 天起")
    fit(page)


def cross_links(page, app):
    for link, selector in (
        ("#directory?role=order_admin", ".g-directory-row"),
        ("#inventory/transfer", ".g-source"),
        ("#map/customer.phone", "#work"),
    ):
        page.locator(f'#shared-review a[href="{link}"]').click()
        expect(page).to_have_url(app + link)
        if link.startswith("#directory"):
            expect(page.locator(selector)).to_have_count(8)
        else:
            expect(page.locator(selector)).to_contain_text(
                "华南" if "transfer" in link else "字段血缘"
            )
        page.go_back()
        active(page, "expiry~off")
    page.goto(app + "#shared/bad~unknown")
    expect(page.locator("#shared-review [role=alert]")).to_contain_text("未识别")
    active(page, "base~least")


def all_choices(page, study):
    """Visit all preset and template combinations via the same synchronous page entry point."""
    for sample in study["cases"]:
        values = dict(sample["plans"])
        for template in sample["templates"]:
            for mode in ("raw", "cheap", "least"):
                values[f"{template['mask']}-{mode}"] = template[mode]
        page.evaluate(
            """({key,values})=>{
          for (const [selection,plan] of Object.entries(values)) {
            const id = key + '~' + selection;
            window.renderSharedReview(document.querySelector('#work'),id);
            const row = document.querySelector('.gs-row[aria-pressed=true]');
            if (row?.dataset.plan !== selection || location.hash !== '#shared/'+id)
              throw Error(id+' route mismatch');
            if (!plan) {
              if (!document.querySelector('.gs-blocked') || document.querySelector('#gs-people'))
                throw Error(id+' unexpected solution');
              continue;
            }
            const numbers = [...row.children].slice(1).map(e=>Number(e.textContent.replaceAll(',','')));
            const expected = ['edits','outside','missing','optional'].map(k=>plan[k]);
            if (JSON.stringify(numbers)!==JSON.stringify(expected))
              throw Error(id+' totals differ');
            const mask = [...document.querySelectorAll('.gs-editor input:checked')]
              .reduce((bits,el)=>bits|Number(el.value),0);
            if (mask!==plan.mask || document.querySelectorAll('[data-member]').length!==plan.rows.length)
              throw Error(id+' wrong definition or people');
          }
        }""",
            {"key": sample["key"], "values": values},
        )


def recovery(page, app):
    open_case(page, app, "base~least")
    for corrupt in (
        "window.SHARED_REVIEW.cases[2].templates.pop()",
        "window.SHARED_REVIEW.cases[3].plans.reused.rows[8].missing=0",
        "window.SHARED_REVIEW.cases[0].people.splice(0,1)",
        "delete window.SHARED_REVIEW",
    ):
        page.evaluate("()=>{" + corrupt + "}")
        page.goto(app + "#shared/expiry~reused")
        expect(page.locator("#work [role=alert]")).to_contain_text("未能读取")
        expect(page.locator("#shared-review")).to_have_count(0)
        page.locator('[data-op="retry-shared"]').click()
        active(page, "expiry~reused")
        open_case(page, app, "base~least")
    page.evaluate("""()=>{
        const backup = window.GOVERNANCE;
        for (const change of [
          c=>c.people.E108.grants.pop(),
          c=>c.people.E109.status='active',
          c=>c.people.E101.grants.push(c.people.E103.grants[0]),
          c=>c.actions.order_export.fields[1]='customer.phone',
        ]) {
          window.GOVERNANCE = structuredClone(backup);
          change(window.GOVERNANCE.company);
          try {
            window.renderSharedReview(document.createElement('section'),'base~least');
            throw Error('Accepted changed directory: '+change);
          } catch (e) {
            if (e.message!=='Invalid shared role snapshot') throw e;
          } finally { window.GOVERNANCE = backup; }
        }
    }""")


def live(page, app, study):
    api = app.removesuffix("/governance.html") + API
    for route, verdict in (
        ("expiry~reused", "stale"),
        ("base~15-raw", "outside"),
        ("split~off", "missing"),
        ("duty~8-raw", "both"),
        ("duty~5-least", "verified"),
    ):
        open_case(page, app, route)
        key, selected = route.split("~")
        case = next(c for c in study["cases"] if c["key"] == key)
        with page.expect_response(api) as response:
            page.locator("[data-verify]").click()
        reply = response.value
        assert reply.status == 200
        assert reply.request.post_data_json == {
            "case": key,
            "selection": selected,
            "fingerprint": case["fingerprint"],
        }
        body = reply.json()
        assert body["verdict"] == verdict and body["dry_run"] is True and body["effects"] == []
        expect(page.locator("#gs-verified")).to_contain_text("本机复算一致")
        if verdict == "stale":
            expect(page.locator("#gs-verified")).to_contain_text("旧方案已失效")
        fit(page)
    wrong_row = body["plan"]["rows"][0] | {"start": 0}
    wrong_plan = body["plan"] | {"rows": [wrong_row, *body["plan"]["rows"][1:]]}
    for status, changed, needle in (
        (409, {}, "快照已变化"),
        (503, {}, "暂时无法复核"),
        (200, {"effects": ["changed"]}, "不一致"),
        (200, {"plan": wrong_plan}, "不一致"),
        (200, {"case": "expiry"}, "不一致"),
        (200, {"plan": body["plan"] | {"edits": 9}}, "不一致"),
        (200, {"fingerprint": "0" * 64}, "不一致"),
        (200, {"verdict": "stale"}, "不一致"),
        (200, {"selection": "least"}, "不一致"),
    ):
        page.route(
            api,
            lambda route, _request, status=status, changed=changed: route.fulfill(
                status=status, json=body | changed
            ),
            times=1,
        )
        page.locator("[data-verify]").click()
        expect(page.locator("#gs-verified")).to_contain_text(needle)
        expect(page.locator("#gs-verified")).not_to_contain_text("本机复算一致")
    waiting = []
    page.route(api, lambda route: waiting.append(route), times=1)
    with page.expect_request(api):
        page.locator("[data-verify]").click()
    expect(page.locator("[data-verify]")).to_be_disabled()
    page.locator('[data-plan="off"]').click()
    with page.expect_response(api):
        waiting[0].fulfill(json=body)
    page.evaluate("()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
    active(page, "duty~off")
    expect(page.locator("#gs-verified")).to_be_empty()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    shots = parser.parse_args().screenshots
    if shots:
        shots.mkdir(exist_ok=True, parents=True)
    payload = (WEB / "shared-review-data.js").read_text()
    study = json.loads(payload.removeprefix("window.SHARED_REVIEW=").removesuffix(";\n"))
    postgres = json.loads((WEB.parent / "results/shared-review-v1/postgresql.json").read_text())
    assert postgres["postgres"] == "17.12" and postgres["days"] == [1, 3, 4, 30]
    totals = postgres["totals"]
    assert (totals["cells"], totals["control_cells"], totals["plans"]) == (17052, 924, 22)
    export = postgres["cases"][-1]["plans"]["reused"]["days"]
    assert [day["dispatcher_export"] for day in export] == [4, 4, 0, 0]
    for case, db in zip(study["cases"], postgres["cases"], strict=True):
        assert case["fingerprint"] == db["fingerprint"]
    with server() as base, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for width in WIDTHS:
            page = browser.new_page(viewport={"width": width, "height": 895})
            page.set_default_timeout(5000)
            errors, posts = [], []
            page.on("pageerror", lambda error, errors=errors: errors.append(str(error)))
            page.on(
                "request",
                lambda r, posts=posts: posts.append(r.url) if r.method == "POST" else None,
            )

            def local_assets(route, _request, errors=errors):
                if not route.request.url.startswith((base + "/", "file:", "data:")):
                    errors.append(route.request.url)
                    route.abort()
                else:
                    route.continue_()

            page.route("**/*", local_assets)
            for app in (PAGE, base + "/governance.html"):
                scenarios(page, app, shots if app == PAGE else None)
                interact(page, app)
                if width in (1440, 320):
                    cross_links(page, app)
                if width == 1440:
                    recovery(page, app)
                    if app == PAGE:
                        all_choices(page, study)
                assert not posts, ("unexpected background submission", posts)
            if width in (1440, 320):
                live(page, app, study)
                assert set(posts) == {base + API}
            assert not errors, errors
            page.close()
            print(width, "shared review offline and live checks passed", flush=True)
        browser.close()


if __name__ == "__main__":
    main()
