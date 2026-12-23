"""Check the synthetic purpose review in Chrome offline and on an isolated replay server."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_governance_web import PAGE, WEB, server

WIDTHS = (1440, 1031, 768, 390, 320)
API = "/api/governance/purpose"
START = "------"
CASES = {
    START: ("start", "只看汇总", "6 项"),
    "1----1": ("optional", "验收单", "客服综合岗", "10 项", "4 项"),
    "1u---1": ("missing", "验收单", "暂缺"),
    "10000-": ("early-stop", "订单只读", "6 项"),
    "000000": ("no-change", "不新增", "0 项"),
    "111111": ("conflict", "冲突"),
    "1---1-": ("blocked", "无解", "2 项", "查手机号原文"),
}
LABELS = {"-": "待核实", "1": "是", "0": "否", "u": "暂缺"}


def equal(actual, expected, context):
    # Keep false, zero and null distinct in both the DOM and the JSON contract.
    if json.dumps(actual, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise AssertionError(f"{context}: expected {expected!r}, got {actual!r}")


def fit(page):
    overflow = page.evaluate("""() => {
      const bad = [];
      if (document.documentElement.scrollWidth > innerWidth) bad.push('document');
      for (const node of document.querySelectorAll(
        '#purpose-review :is(.g-panel,h1,h2,h3,p,summary,button,select,a,label,dd)')) {
        const box = node.getBoundingClientRect();
        if (box.width && (box.left < -1 || box.right > innerWidth+1 ||
            node.clientWidth && node.scrollWidth > node.clientWidth+2))
          bad.push(node.outerHTML.slice(0,120));
      }
      return bad;
    }""")
    equal(overflow, [], f"{page.viewport_size['width']}px {page.url}")


def shot(page, directory, label):
    if directory:
        page.evaluate("()=>{document.activeElement.blur();scrollTo(0,0)}")
        page.screenshot(
            path=directory / f"{page.viewport_size['width']}-{label}.png",
            animations="disabled",
            full_page=True,
        )


def expected_result(study, answers, mode):
    state = study["states"][answers]
    return {
        "schema": "purpose-check/1",
        "synthetic": True,
        "dry_run": True,
        "mode": mode,
        "answers": answers,
        "fingerprint": study["fingerprint"],
        "state": state,
        "group": study["modes"][mode]["groups"][str(state[0])],
        "effects": [],
    }


def review(page, study, answers=START, mode="current"):
    route = f"#clarify/{mode}~{answers}"
    root = page.locator(f'#purpose-review[data-mode="{mode}"][data-answers="{answers}"]')
    expect(root).to_be_visible()
    data = expected_result(study, answers, mode)
    mask, depth, question, fixed = data["state"]
    fields = dict(data["group"], mask=mask, depth=depth, next=question, fixed=fixed)
    rows = []
    for i, task in enumerate(study["tasks"]):
        possible = bool(mask & (1 << i))
        if not possible:
            label = "已排除"
        elif fields["blocked"] & (1 << i):
            label = "无解"
        else:
            items = sum(a["w"] for a in study["actions"] if a["bit"] & task["required"])
            label = f"{items} 项"
        rows.append([task["id"], possible, task["title"], label])
    observed = root.evaluate(
        """(root, keys) => ({
      hash: location.hash,
      fields: Object.fromEntries(keys.map(k => [k,root.dataset[k]])),
      answers: Object.fromEntries([...root.querySelectorAll('select[data-question]')]
                .map(el=>[el.dataset.question,el.value])),
      tasks: [...root.querySelectorAll('[data-task]')].map(el=>{
        const row = el.querySelector('summary');
        return [el.dataset.task,el.dataset.possible==='true',
                row.firstElementChild.innerText,row.lastElementChild.innerText];
      }),
      choices: [...root.querySelectorAll('[data-answer]')].map(el=>el.dataset.answer).sort(),
      mode: [...root.querySelectorAll('[data-directory][aria-pressed=true]')]
            .map(el=>el.dataset.directory),
      verify: root.querySelectorAll('[data-verify]').length
    })""",
        list(fields),
    )
    equal(
        observed,
        {
            "hash": route,
            "fields": {k: str(v) if v is not None else "null" for k, v in fields.items()},
            "answers": {str(i): value for i, value in enumerate(answers)},
            "tasks": rows,
            "choices": [] if question is None else ["0", "1", "u"],
            "mode": [mode],
            "verify": int(not page.url.startswith("file:")),
        },
        route,
    )
    decision = root.locator("#pr-decision")
    expect(decision).to_be_visible()
    words = CASES.get(answers, ())[1:]
    if fields["kind"] == "ready":
        plan = fields["least"]
        if mode == "split" and answers == "1---1-":
            words = ("10 项",)
        words += ("人工审核",)
        roles = [r["title"] for r in study["roles"] if r["bit"] & plan]
        expect(decision.locator("h2")).to_have_text(" ＋ ".join(roles) or "不新增角色")
        count = sum(a["w"] for a in study["actions"] if a["bit"] & fields["lower"])
        expect(decision.locator(".pr-total")).to_have_text(f"净新增 {count} 项")
    if question is not None:
        prompt = study["questions"][question]
        words += (prompt["source"], prompt["title"], f"最多 {depth} 题", f"至少 {fixed} 题")
        for value in "01u":
            branch = answers[:question] + value + answers[question + 1 :]
            count = study["states"][branch][0].bit_count()
            choice = root.locator(f'[data-answer="{value}"]')
            expect(choice.locator("b")).to_have_text(LABELS[value])
            expect(choice).to_contain_text(f"{count} 种任务")
    for word in words:
        expect(decision).to_contain_text(word, use_inner_text=True)
    fit(page)


def scenarios(page, app, study, shots):
    page.goto(app + "#clarify")
    expect(page.locator(".gov-nav [aria-current=page]")).to_have_attribute("data-page", "request")
    for word in ("合成", "林澄", "华东", "经营看板"):
        expect(page.locator("#purpose-review")).to_contain_text(word, use_inner_text=True)
    expect(page.locator("#purpose-review [role=alert]")).to_have_count(0)
    questions = page.locator("#purpose-review select[data-question]")
    expect(questions).to_have_count(6)
    controls = questions.evaluate_all("""list => list.map(el => [
        el.dataset.question, Object.fromEntries([...el.options].map(o=>[o.value,o.label])),
        !!(el.labels.length || el.ariaLabel || el.hasAttribute('aria-labelledby'))])""")
    equal(controls, [[str(i), LABELS, True] for i in range(6)], app)
    for answers, (label, *_) in CASES.items():
        if answers != START:
            page.locator(f'[data-case="{answers}"]').click()
        review(page, study, answers)
        shot(page, shots, label)
    page.locator('[data-directory="split"]').press("Enter")
    review(page, study, "1---1-", "split")
    expect(page.locator('[data-directory="split"]')).to_be_focused()
    shot(page, shots, "split-ship")
    for summary in page.locator("#purpose-review details > summary").all():
        if summary.is_visible() and not summary.evaluate("el=>el.parentElement.open"):
            summary.press("Enter")
            expect(summary.locator("..")).to_have_attribute("open", "")
            fit(page)


def keyboard(page, study):
    decision = page.locator("#pr-decision")
    decision.locator("[data-alternate]").press("Enter")
    review(page, study, "1---1-")
    decision.locator("[data-alternate]").press("Enter")
    review(page, study, "1---1-", "split")
    page.locator("[data-reset]").press("Enter")
    review(page, study)
    for value, answers in (("1", "1-----"), ("0", "10----"), ("0", "100---")):
        expect(decision).to_be_focused()
        page.keyboard.press("Tab")
        expect(page.locator("[data-answer]").first).to_be_focused()
        page.locator(f'[data-answer="{value}"]').press("Enter")
        review(page, study, answers)
    expect(decision).to_be_focused()
    decision.locator("[data-proof]").press("Enter")
    expect(page.locator("#pr-proof summary")).to_be_focused()
    case = page.locator('[data-case="1----1"]')
    case.press("Space")
    expect(case).to_be_focused()
    expect(page.locator("#pr-proof dd").nth(2)).to_have_text("客服综合岗 · 10 项")
    expect(page.locator("#pr-proof dd").nth(3)).to_have_text("无")
    page.locator('[data-answer="u"]').press("Enter")
    review(page, study, "1u---1")
    question = page.locator('select[data-question="1"]')
    decision.locator("[data-edit]").press("Enter")
    expect(question).to_be_focused()
    question.select_option("1")
    review(page, study, "11---1")
    expect(question).to_be_focused()
    question.select_option("-")
    review(page, study, "1----1")
    page.go_back()
    review(page, study, "11---1")
    page.go_forward()
    review(page, study, "1----1")
    page.reload()
    review(page, study, "1----1")


def navigation(page, app, study):
    for origin in ("#request/wide", "#research"):
        page.goto(app + origin)
        page.locator('#work a[href="#clarify/current~------"]').click()
        review(page, study)
        page.go_back()
        expect(page).to_have_url(app + origin)
        page.go_forward()
        review(page, study)
    for route in ("unknown~000000", "current~1x---1", "split~1---1-/extra"):
        page.goto(app + "#clarify/" + route)
        expect(page.locator("#purpose-review [role=alert]")).to_be_visible()
        review(page, study)
    for task in study["tasks"]:
        page.goto(app + "#clarify/current~" + task["signs"])
        review(page, study, task["signs"])
    page.goto(app + "#clarify/split~1---1-")
    page.reload()
    review(page, study, "1---1-", "split")


def recovery(page, app, study):
    # The parent directory is part of the shell. Only the study can be retried in place.
    for change, reload_shell in (
        ("delete window.PURPOSE_REVIEW", False),
        ("s.states['1----1'][0] = 0", False),
        ("s.modes.current.groups['12'].least = 4", False),
        ("window.GOVERNANCE.company.people.E101.audit[0].action = 'order_export'", True),
    ):
        page.goto(app + "#clarify/current~------")
        review(page, study)
        page.evaluate("() => { const s = window.PURPOSE_REVIEW; " + change + "}")
        page.goto(app + "#clarify/current~1----1")
        expect(page.locator("#work [role=alert]")).to_contain_text("未能读取")
        expect(page.locator("#purpose-review, [data-verify]")).to_have_count(0)
        if reload_shell:
            page.reload()
        else:
            page.locator('[data-op="retry-clarify"]').click()
        review(page, study, "1----1")
    if app != PAGE:
        page.route("**/purpose-review-data.js", lambda route: route.fulfill(status=503), times=1)
        page.reload()
        expect(page.locator("#work [role=alert]")).to_contain_text("未能读取")
        expect(page.locator("#purpose-review")).to_have_count(0)
        page.locator('[data-op="retry-clarify"]').click()
        review(page, study, "1----1")


def verify(page, api, result, *, mock=None):
    # Only this one button press may submit anything to the temporary server.
    def handle(route):
        if mock is None:
            route.continue_()
        else:
            route.fulfill(**mock)

    page.route(api, handle, times=1)
    with page.expect_response(api) as sent:
        page.locator("[data-verify]").press("Enter")
    response = sent.value
    equal(response.request.method, "POST", api)
    query = {k: result[k] for k in ("mode", "answers", "fingerprint")}
    equal(response.request.post_data_json, query, api)
    if mock is None:
        equal(response.status, 200, api)
        equal(response.json(), result, api)
        verified = page.locator("#pr-verified[role=status]")
        expect(verified).to_have_attribute("data-status", "ok")
        expect(verified).to_contain_text("本机复算一致")
        fit(page)


def live(page, base, study):
    app, api = base + "/governance.html", base + API
    status = page.locator("#pr-verified")
    for answers, mode in (
        (START, "current"),
        ("1u---1", "current"),
        ("111111", "current"),
        ("000000", "current"),
        ("1---1-", "current"),
        ("1---1-", "split"),
        ("1----1", "current"),
    ):
        page.goto(app + f"#clarify/{mode}~{answers}")
        review(page, study, answers, mode)
        expect(status).to_have_attribute("data-status", "idle")
        verify(page, api, expected_result(study, answers, mode))
    result = expected_result(study, "1----1", "current")
    verify(page, api, result, mock={"content_type": "application/json", "body": "{"})
    expect(status).to_have_attribute("data-status", "error")
    for code, changed in (
        (409, {}),
        (503, {}),
        (200, {"effects": ["changed"]}),
        (200, {"dry_run": False}),
        (200, {"synthetic": False}),
        (200, {"schema": "unknown"}),
        (200, {"mode": "split"}),
        (200, {"answers": "11---1"}),
        (200, {"fingerprint": "0" * 64}),
        (200, {"state": [12, 1, 0, 1]}),
        (200, {"group": result["group"] | {"least": 4}}),
    ):
        verify(page, api, result, mock={"status": code, "json": result | changed})
        expect(status).to_have_attribute("data-status", "stale" if code == 409 else "error")
        expect(status).to_be_visible()
        expect(status).not_to_be_empty()
        expect(status).not_to_contain_text("本机复算一致")
        expect(page.locator("[data-verify]")).to_be_enabled()
        review(page, study, "1----1")

    held = []
    page.route(api, lambda route: held.append(route), times=1)
    with page.expect_request(api):
        page.locator("[data-verify]").click()
    expect(status).to_have_attribute("data-status", "pending")
    expect(page.locator("[data-verify]")).to_be_disabled()
    page.locator('[data-answer="u"]').click()
    review(page, study, "1u---1")
    with page.expect_event("requestfinished", predicate=lambda request: request.url == api):
        held[0].fulfill(json=result)
    page.evaluate("()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))")
    expect(status).to_have_attribute("data-status", "idle")
    expect(status).not_to_contain_text("本机复算一致")
    verify(page, api, expected_result(study, "1u---1", "current"))


def exercise(browser, app, study, width, shots):
    offline = app == PAGE
    site = app.removesuffix("governance.html")
    errors = []
    page = browser.new_page(
        viewport={"width": width, "height": 895}, offline=offline, service_workers="block"
    )
    page.set_default_timeout(5000)
    page.on("pageerror", lambda error: errors.append(str(error)))

    def restrict(route):
        request = route.request
        if request.method == "GET" and request.url.startswith((site, "data:")):
            route.continue_()
        else:
            errors.append(f"Unexpected {request.method} {request.url}")
            route.abort()

    page.context.route("**/*", restrict)
    scenarios(page, app, study, shots if offline else None)
    if width in (1440, 320):
        keyboard(page, study)
        navigation(page, app, study)
        if width == 1440:
            recovery(page, app, study)
        if not offline:
            live(page, site.rstrip("/"), study)
    equal(errors, [], app)
    page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    shots = parser.parse_args().screenshots
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    raw = (WEB / "purpose-review-data.js").read_text(encoding="utf-8")
    study = json.loads(raw.removeprefix("window.PURPOSE_REVIEW=").removesuffix(";\n"))
    with server() as base, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for width in WIDTHS:
            for app in (PAGE, base + "/governance.html"):
                exercise(browser, app, study, width, shots)
            print(width, "purpose review offline and live checks passed", flush=True)
        browser.close()


if __name__ == "__main__":
    main()
