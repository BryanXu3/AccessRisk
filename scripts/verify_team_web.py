"""Compare the shared-group viewer with saved PostgreSQL probes, on file and loopback."""

import argparse
import json
from itertools import product

from playwright.sync_api import expect, sync_playwright

if __package__:
    from .verify_governance_web import PAGE, WEB, server
else:
    from verify_governance_web import PAGE, WEB, server

DATA = WEB.parent / "research/grant_reconciliation/shared"
LIVE = json.loads((DATA / "live_results.json").read_bytes())
MODEL = json.loads((DATA / "results.json").read_bytes())
SLUGS = (
    "clear-first",
    "scope-first",
    "group-first",
    "leave-first",
    "both-first",
    "leave-both",
    "a-scf",
    "a-sfc",
    "a-csf",
    "a-cfs",
    "a-fsc",
    "a-fcs",
    "commit-group",
    "commit-leave",
    "rollback-group",
    "rollback-leave",
)
ROUTES = dict(zip(SLUGS, LIVE["separate"] + LIVE["transactions"], strict=True))
KEYS = [f"{area}-{field}" for area, field in product(LIVE["regions"], LIVE["columns"])]
NEED = {
    f"{person}-{key.replace('.', '-')}"
    for person, job in zip(MODEL["people_in_order"], MODEL["required"], strict=True)
    for key in job
}
TEAM = "#acceptance/team~"
PAIR = ("group-first", "leave-first")
RETRY = ".g-btn[data-op=retry-acceptance]"
LABELS = {"V": "可读", "D": "拒绝", "F": "0 行", "55P03": "等待超时"}


def cells(index):
    return {
        f"{person}-{key}": code
        for person, row in LIVE["samples"][index]["readers"].items()
        for key, code in zip(KEYS, row["cells"], strict=True)
    }


def expected(slug, step):
    branch = ROUTES[slug]
    if "states" in branch:
        states = branch["states"]
    else:
        if step in (1, 2):
            readers = branch["pending"][step - 1]["readers"]
            codes = {p: r["east.service"] for p, r in readers.items()}
            status = "lock" if "55P03" in codes.values() else "filtered"
            return status, 0, {}, {}, codes
        states = [branch["before"], None, None, branch["after"]]
    # A previously restored field may be lost again. Keep the last committed
    # state separate from the baseline, even when the final count is the same.
    baseline = {key for key, code in cells(states[0]).items() if code == "V"}
    last = states[step - 1] if step and "states" in branch else states[0]
    previous = {key for key, code in cells(last).items() if code == "V"}
    observed = cells(states[step])
    visible = {key for key, code in observed.items() if code == "V"}
    extra = visible - NEED - previous
    loss = (NEED & previous) - visible or (NEED & baseline) - visible
    if extra:
        status, impact = "expand", len(extra)
    elif loss:
        status, impact = "loss", len(loss)
    else:
        status, impact = ("ok" if visible == NEED else "hold"), 0
    counts = {
        f"{p}-{r}": str(sum(key.startswith(f"{p}-{r}-") for key in visible))
        for p, r in product(MODEL["people_in_order"], LIVE["regions"])
    }
    return status, impact, counts, observed, {}


def checkpoint(page, app, slug, step, field="service"):
    status, impact, areas, full, pending = expected(slug, step)
    query = "" if field == "service" else f"?cell=east.{field}"
    expect(page).to_have_url(f"{app}{TEAM}{slug}~{step}{query}")
    expect(page.locator("#gt-route")).to_have_value(slug)
    if slug in PAIR:
        expect(page.locator("#gt-field")).to_have_value(field)
        expect(page.locator("[data-team-check][aria-pressed=true]")).to_have_attribute(
            "data-team-check", f"{slug}~{step}"
        )
    else:
        expect(page.locator("#gt-field, [data-team-check], .gt-picked, .gt-back")).to_have_count(0)
    expect(page.locator("button[data-team-step][aria-pressed=true]")).to_have_attribute(
        "data-team-step", str(step)
    )
    expect(page.locator("#gt-state")).to_have_attribute("data-team-result", status)
    if impact:
        expect(page.locator("#gt-state h2")).to_contain_text(f"{impact} 项")
    probes = page.locator("details#gt-probes")
    if full:
        if probes.get_attribute("open") is None:
            probes.locator("summary").press("Enter")
        expect(probes.locator("[data-team-cell]").first).to_be_visible()
    else:
        expect(probes).to_have_count(0)
        expect(page.locator("#gt-state")).to_contain_text("east.service")
    # Count elements as well as matching their keys, so duplicate cells cannot disappear.
    for key, attr, wanted in (
        ("area", "count", areas),
        ("cell", "code", full),
        ("pending", "code", pending),
    ):
        rows = page.locator(f"[data-team-{key}]").evaluate_all(
            """(nodes,[key,attr])=>nodes.map(n=>[
                n.getAttribute('data-team-'+key),n.dataset[attr],
                (n.querySelector("b")||n).textContent.trim(),n.classList.contains("flagged")
            ])""",
            [key, attr],
        )
        assert len(rows) == len(wanted) and {r[0] for r in rows} == wanted.keys()
        for name, code, text, flagged in rows:
            assert code == wanted[name] and text == LABELS.get(code, code), (slug, step, name, text)
            if key == "cell":
                assert flagged == ((name in NEED) != (code == "V")), (slug, step, name)


def traverse(page, app):
    page.goto(app + "#acceptance/inherited")
    tab = page.locator(".ga-tabs a").nth(3)
    expect(tab).to_have_text("共享组调整")
    tab.press("Enter")
    checkpoint(page, app, "group-first", 1)
    expect(tab).to_have_attribute("aria-current", "page")
    assert page.evaluate("window.GRANT_COMPARISON.team") == LIVE
    select = page.locator("#gt-route")
    assert select.locator("option").evaluate_all("nodes=>nodes.map(n=>n.value)") == list(SLUGS)
    length = page.evaluate("history.length")
    for slug, branch in ROUTES.items():
        select.focus()
        select.select_option(slug)
        expect(select).to_be_focused()
        checkpoint(page, app, slug, 1)
        steps = len(branch["states"]) if "states" in branch else 4
        expect(page.locator("button[data-team-step]")).to_have_count(steps)
        (reverse,) = (
            name
            for name, other in ROUTES.items()
            if other.get("outcome") == branch.get("outcome")
            and other["actions"] == branch["actions"][::-1]
        )
        swap = page.locator("[data-team-swap]")
        swap.press("Enter")
        expect(swap).to_be_focused()
        checkpoint(page, app, reverse, 1)
        swap.press("Enter")
        expect(select).to_have_value(slug)
        for step in (0, *range(2, steps)):
            button = page.locator(f'button[data-team-step="{step}"]')
            button.press("Space")
            expect(button).to_be_focused()
            checkpoint(page, app, slug, step)
    assert page.evaluate("history.length") == length
    page.reload()
    checkpoint(page, app, "rollback-leave", 3)
    page.go_back()
    expect(page).to_have_url(app + "#acceptance/inherited")
    page.go_forward()
    checkpoint(page, app, "rollback-leave", 3)


def compare_orders(page, app):
    # Derive the difference from the two full reader logs, independently of the UI.
    def visible(index):
        return {key for key, code in cells(index).items() if code == "V"}

    first, other = (ROUTES[slug]["states"] for slug in PAIR)
    assert first[0] == other[0] and first[2] == other[2]
    temporary = visible(first[1]) - NEED - set().union(*(visible(i) for i in other))
    fields = [key for key in LIVE["columns"] if f"B-east-{key}" in temporary]
    assert len(fields) == len(temporary) == 6
    regions = dict(zip(LIVE["regions"], ("华东", "华南", "华西", "华北"), strict=True))
    page.goto(f"{app}{TEAM}group-first~1")
    picker = page.locator("#gt-field")
    expect(picker).to_have_value("service")
    assert picker.locator("option").evaluate_all("nodes=>nodes.map(n=>n.value)") == fields
    length = page.evaluate("history.length")
    for field, (slug, step) in zip(fields, product(PAIR, range(3)), strict=True):
        picker.focus()
        picker.select_option(field)
        expect(picker).to_be_focused()
        rows = page.locator("[data-team-check]").evaluate_all(
            """nodes=>nodes.map(n=>[n.dataset.teamCheck,n.dataset.code,
              n.children[0].textContent,n.children[1].textContent,
              n.querySelector('strong').firstChild.textContent.trim()])"""
        )
        wanted = []
        for n, route in product(range(3), PAIR):
            index = ROUTES[route]["states"][n]
            observed = visible(index)
            code = cells(index)[f"B-east-{field}"]
            areas = [
                label
                + "、".join(
                    name
                    for area, name in regions.items()
                    if any(key.startswith(f"{person}-{area}-") for key in observed)
                )
                for person, label in (("A", "甲"), ("B", "乙"))
            ]
            wanted.append([f"{route}~{n}", code, *areas, LABELS[code]])
        assert rows == wanted, (field, rows)
        button = page.locator(f'[data-team-check="{slug}~{step}"]')
        button.press("Enter")
        selected = page.locator(".gt-picked")
        expect(selected).to_be_focused()
        expect(selected).to_be_in_viewport()
        expect(selected).to_have_attribute("data-team-cell", f"B-east-{field}")
        checkpoint(page, app, slug, step, field)
        page.keyboard.press("Tab")
        expect(page.locator(".gt-back")).to_be_focused()
        page.keyboard.press("Space")
        expect(button).to_be_focused()
        expect(button).to_be_in_viewport()
    assert page.evaluate("history.length") == length
    page.goto(f"{app}{TEAM}group-first~1?cell=east.phone")
    page.reload()
    checkpoint(page, app, "group-first", 1, "phone")
    page.locator("[data-team-swap]").press("Enter")
    checkpoint(page, app, "leave-first", 1, "phone")
    page.locator("#gt-route").select_option("commit-group")
    checkpoint(page, app, "commit-group", 1)


def layouts(page, app):
    for width in (1360, 390, 320):
        page.set_viewport_size({"width": width, "height": 850})
        for slug, step in (
            ("group-first", 1),
            ("a-sfc", 2),
            ("leave-first", 2),
            ("commit-group", 2),
            ("commit-leave", 1),
            ("rollback-group", 3),
        ):
            page.goto(f"{app}{TEAM}{slug}~{step}")
            checkpoint(page, app, slug, step)
            if slug in PAIR:
                button = page.locator("[data-team-check][aria-pressed=true]")
                button.click()
                expect(page.locator(".gt-picked")).to_be_in_viewport()
                page.locator(".gt-back").click()
                expect(button).to_be_focused()
                expect(button).to_be_in_viewport()
            overflow = page.evaluate("""() => [...document.querySelectorAll('#work *')].filter(n=>{
              const r=n.getBoundingClientRect();
              return r.width && (r.left < -1 || r.right > innerWidth+1 ||
                (n.clientWidth && n.scrollWidth > n.clientWidth+2));
            }).map(n=>[n.tagName,n.className,n.scrollWidth,n.clientWidth])""")
            assert not overflow and page.evaluate(
                "document.documentElement.scrollWidth<=innerWidth"
            ), (slug, step, width, overflow)


def rejected(page, url):
    page.goto("about:blank")
    page.goto(url)
    expect(page.locator(RETRY)).to_be_visible()
    expect(page.locator("#gt-state, [data-team-cell], [data-team-pending]")).to_have_count(0)


def recovery(page, app):
    for token in (
        "unknown~1",
        "group-first~-1",
        "group-first~3",
        "commit-group~4",
        "a-scf~1~0",
        "group-first~1?cell=east.control_only",
        "leave-first~1?cell=south.phone",
        "commit-group~1?cell=east.phone",
    ):
        rejected(page, app + TEAM + token)
    # Touch only the first in-memory asset assignment. A retry can load clean evidence.
    page.add_init_script("""Object.defineProperty(window,'GRANT_COMPARISON',{
      configurable:true,set(data){
        delete window.GRANT_COMPARISON;
        const t=data.team;
        if(location.hash.includes('commit-group')){
          const [a,b]=t.transactions.map(x=>x.pending[0].readers.A);
          [a['east.service'],b['east.service']]=[b['east.service'],a['east.service']];
        }else if(location.hash.includes('rollback-group')){
          t.transactions[2].after=t.transactions[0].after;
        }else{
          const b=t.samples[t.separate[2].states[1]].readers.B;
          b.cells='F'+b.cells.slice(1);
        }
        window.GRANT_COMPARISON=data;
      }
    });""")
    for slug, step in (("group-first", 1), ("commit-group", 1), ("rollback-group", 3)):
        rejected(page, f"{app}{TEAM}{slug}~{step}")
        page.locator(RETRY).press("Enter")
        checkpoint(page, app, slug, step)
        assert page.evaluate("window.GRANT_COMPARISON.team") == LIVE


def run(browser, app):
    errors = []
    context = browser.new_context(
        offline=app == PAGE, reduced_motion="reduce", viewport={"width": 1280, "height": 900}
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
        traverse(page, app)
        compare_orders(page, app)
        layouts(page, app)
        recovery(context.new_page(), app)
        assert not errors, errors
    finally:
        context.close()
    print(
        "file" if app == PAGE else "loopback",
        "· 16 team routes, 50 full checkpoints, 8 pending steps, 6 fields across both orders, "
        "focus, mobile and recovery passed",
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
