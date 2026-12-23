"""Cross-check the synthetic employee directory in offline and loopback Chrome."""

import argparse
import json
import re
import shutil
from collections import defaultdict
from itertools import batched, product
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qsl

from playwright.sync_api import expect, sync_playwright
from verify_governance_web import PAGE, WEB, capture, layout, server

CONTROLS = {
    "role": "#g-role",
    "mode": "#g-path-mode",
    "office": "#g-office",
    "area": "#g-area",
    "action": "#g-action",
    "field": "#g-column",
    "status": "#g-employee-status",
}
PHONE = "order_export_file.phone"
TRANSFER = {
    "role": "order_admin",
    "office": "south",
    "area": "east",
    "action": "order_export",
    "field": PHONE,
    "mode": "entry",
}
WIDTHS = (1440, 1031, 768, 390, 320)


def expand(roles, role, parents=()):
    """Walk an entry role down to each directly assigned action."""
    assert role not in parents, (parents, role)
    via = (*parents, role)
    for action in roles[role]["actions"]:
        yield action, via
    for child in roles[role]["includes"]:
        yield from expand(roles, child, via)


def authorizations(company, person):
    current = []
    days = defaultdict(set)
    for grant in person["grants"]:
        start, end = grant["start"], grant["end"]
        scope = grant["scope"]
        regions = (
            company["regions"]
            if scope == "all"
            else [person["region"] if scope == "home" else scope]
        )
        for action, via in expand(company["roles"], grant["role"]):
            for area in regions:
                days[area, action].update(range(start, min(1, end)))
                if start <= 0 < end:
                    current.append((grant["id"], area, action, via))
    # Each successful operation needs uninterrupted coverage from its date through today.
    successes = [
        e
        for e in person["audit"]
        if e["result"] == "success"
        and days[e["region"], e["action"]].issuperset(range(-e["age"], 1))
    ]
    return current, successes


class Directory:
    def __init__(self, folder):
        raw = (folder / "governance-data.js").read_text()
        snapshot = json.loads(raw.removeprefix("window.GOVERNANCE = ").removesuffix(";\n"))
        assert snapshot["synthetic"] is True
        company = snapshot["company"]
        self.people = company["people"]
        self.areas = company["regions"]
        self.actions = company["actions"]
        self.roles = company["roles"]
        self.fields = sorted({f for action in self.actions.values() for f in action["fields"]})
        self.statuses = sorted({p["status"] for p in self.people.values()})
        assert (len(self.roles), len(self.areas), len(self.actions)) == (12, 4, 11)
        self.grants = {k: authorizations(company, p) for k, p in self.people.items()}

    def expected(self, query, term):
        role, mode, field = (query.get(k) for k in ("role", "mode", "field"))
        rows = []
        grants = successes = departed = 0
        for key, person in sorted(self.people.items()):
            if query.get("office", person["region"]) != person["region"]:
                continue
            if query.get("status", person["status"]) != person["status"]:
                continue
            profile = " ".join(person[k] for k in ("id", "name", "department", "job"))
            if term.strip().lower() not in profile.lower():
                continue
            matched = set()
            paths, audit = self.grants[key]
            for grant, area, action, via in paths:
                if query.get("area", area) != area or query.get("action", action) != action:
                    continue
                if field and field not in self.actions[action]["fields"]:
                    continue
                allowed = {"entry": via[:1], "inherited": via[1:]}.get(mode, via)
                if role and role not in allowed:
                    continue
                matched.add((grant, area, action))
            if not matched and query.keys() & {"role", "area", "action", "field"}:
                continue
            rows.append([key, [list(path) for path in sorted(matched)]])
            grants += len({g for g, _, _ in matched})
            departed += person["status"] == "left"
            capabilities = {(area, action) for _, area, action in matched}
            successes += any(
                (event["region"], event["action"]) in capabilities
                and (not field or field in event["fields"])
                for event in audit
            )
        counts = [len(rows), len(self.people), grants, successes]
        if departed:
            counts.append(departed)
        return counts, rows

    def cases(self):
        for role in ["", *self.roles]:
            modes = ("", "entry", "inherited") if role else ("",)
            for mode, area, action in product(modes, ["", *self.areas], ["", *self.actions]):
                yield {"role": role, "mode": mode, "area": area, "action": action}
        for field in self.fields:
            for action in ["", *self.actions]:
                yield {"field": field, "action": action}
            for role in self.roles:
                yield {"field": field, "role": role}
        for office, status in product(["", *self.areas], ["", *self.statuses]):
            if office or status:
                yield {"office": office, "status": status}


# Change the actual selects, then read the rendered employee rows and every evidence tuple.
# Null samples observe the current page without touching any controls.
OBSERVE = """
([selectors, samples]) => {
  const one = s => document.querySelector(s);
  const controls = Object.entries(selectors);
  return samples.map(sample => {
    if (sample) for (const [key, selector] of controls) {
      const el = one(selector), value = sample[key] || "";
      if (el.value === value) continue;
      el.value = value;
      if (el.disabled || el.value !== value || el.selectedOptions[0].disabled)
        throw new Error("Unavailable filter: " + selector + "=" + value);
      el.dispatchEvent(new Event("change", {bubbles:true}));
    }
    const chosen = controls.map(([k,s]) => [k,one(s).value]).filter(([,v]) => v);
    const rows = [...document.querySelectorAll(".g-directory-row")].map(row => [
      row.dataset.employee,
      [...row.querySelectorAll("details[data-dir-evidence] [data-dir-grant]")].map(el => [
        el.dataset.dirGrant, el.dataset.dirRegion, el.dataset.dirAction
      ]).sort()
    ]).sort();
    return [location.hash, Object.fromEntries(chosen), one("#g-find").value,
            one("#g-found").textContent, rows];
  });
}
"""


def compare(ref, observed, query, term=""):
    fragment, selected, search, found, rows = observed
    route, _, params = fragment.partition("?")
    assert route == "#directory" and sorted(parse_qsl(params, keep_blank_values=True)) == sorted(
        query.items()
    ), (query, fragment)
    assert (selected, search) == (query, term), (fragment, selected, search)
    counts, expected = ref.expected(query, term)
    assert rows == expected, (fragment, term, rows, expected)
    assert list(map(int, re.findall(r"\d+", found))) == counts, (fragment, term, found, counts)


def matrix(page, ref):
    cases = [{k: v for k, v in query.items() if v} for query in ref.cases()]
    previous = {}
    # Reload between batches to exercise deep links without re-fetching assets for each case.
    for batch in batched(cases, 300):
        page.reload()
        check(page, ref, previous)
        observed = page.evaluate(OBSERVE, [CONTROLS, batch])
        for query, result in zip(batch, observed, strict=True):
            compare(ref, result, query)
        previous = batch[-1]
    print(f"{len(cases)} directory filters checked against grants and role definitions", flush=True)


def check(page, ref, query, term=""):
    compare(ref, page.evaluate(OBSERVE, [CONTROLS, [None]])[0], query, term)
    layout(page)
    bad = page.evaluate("""() => [...document.querySelectorAll(
      '#work input,#work select,#g-found,#g-clear,.g-directory-row,details summary,' +
      '.gd-proof,.gd-proof-audit,[data-dir-grant],.gd-columns a'
    )].filter(el => {
      const b = el.getBoundingClientRect();
      return b.width && (b.left < -1 || b.right > innerWidth+1);
    }).map(el => el.outerHTML.slice(0,110))""")
    assert not bad, (page.url, page.viewport_size, bad)


def employee(page, key):
    return page.locator(f'.g-directory-row[data-employee="{key}"]')


def screenshot(page, shots, name):
    if shots:
        page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
        capture(page, shots, name)


def transfer(page, app, ref, width, shots):
    page.goto(app + "#directory")
    expect(page.locator("#g-path-mode")).to_be_disabled()
    check(page, ref, {})
    for key, value in TRANSFER.items():
        page.select_option(CONTROLS[key], value)
    check(page, ref, TRANSFER)
    before = page.url
    person = employee(page, "E108")
    expect(person.locator(".g-person")).to_contain_text("华南")
    expect(person.locator(".gd-proof-head")).to_contain_text("华东")
    expect(person.locator("[data-dir-grant]")).to_contain_text("旧岗权限组")
    expect(person.locator(".gd-mark a")).to_have_attribute("href", "#map/" + PHONE)
    screenshot(page, shots, f"{width}-directory-transfer")
    if width <= 768:
        page.locator(".gd-skip").click()
        expect(page.locator("#g-found")).to_be_focused()
        expect(page.locator("#g-found")).to_be_in_viewport()
    page.locator('#work button[data-op="custom"]').click()
    expect(page.locator("#g-subject")).to_have_value("E108")
    layout(page)
    page.keyboard.press("Escape")
    expect(page.locator("dialog[open]")).to_have_count(0)
    person.locator(".g-person").click()
    expect(page).to_have_url(app + "#person/E108")
    expect(page.locator(".g-source-item")).to_have_count(2)
    page.go_back()
    expect(page).to_have_url(before)
    expect(page.locator("#g-area")).to_have_value("east")
    check(page, ref, TRANSFER)
    page.reload()
    check(page, ref, TRANSFER)

    # Both grants belong to E108, but the old admin grant never covers southern data.
    page.select_option("#g-area", "south")
    check(page, ref, TRANSFER | {"area": "south"})
    expect(page.locator("#g-directory-list .g-empty")).to_be_visible()
    page.select_option("#g-column", "")
    page.select_option("#g-action", "order_lookup")
    query = {"office": "south", "area": "south", "action": "order_lookup", "mode": "entry"}
    check(page, ref, query | {"role": "order_admin"})
    page.select_option("#g-role", "orders")
    check(page, ref, query | {"role": "orders"})
    expect(person.locator("[data-dir-grant]")).to_have_attribute("data-dir-grant", "E108-G2")
    page.select_option("#g-path-mode", "inherited")
    check(page, ref, query | {"role": "orders", "mode": "inherited"})
    page.select_option("#g-area", "east")
    check(page, ref, query | {"role": "orders", "mode": "inherited", "area": "east"})
    expect(person.locator("[data-dir-grant]")).to_have_attribute("data-dir-grant", "E108-G1")
    expect(person.locator(".gd-proof-audit")).to_contain_text("本期未见成功")
    page.locator("#g-clear").click()
    expect(page.locator("#g-find")).to_be_focused()
    check(page, ref, {})


def evidence(page, ref, width, shots):
    page.select_option("#g-role", "orders")
    duplicate = employee(page, "E104")
    duplicate.locator("details[data-dir-evidence] summary").click()
    expect(duplicate.locator(".gd-proof")).to_be_visible()
    check(page, ref, {"role": "orders"})
    for term in ("订单只读", "华东派单组", "订单客服", "宋乔", "E104"):
        page.fill("#g-find", term)
        check(page, ref, {"role": "orders"}, term)
    expect(duplicate.locator("[data-dir-grant]")).to_have_count(2)
    expect(duplicate.locator(".gd-proof-audit")).to_contain_text("无法判定实际走了哪条")
    screenshot(page, shots, f"{width}-directory-duplicate")
    duplicate.locator(".g-person").click()
    expect(page.locator(".g-back")).to_have_attribute("href", "#directory?role=orders")
    page.locator(".g-back").click()
    expect(page.locator("#g-find")).to_have_value("E104")
    check(page, ref, {"role": "orders"}, "E104")
    page.reload()
    check(page, ref, {"role": "orders"})
    page.locator("#g-clear").click()
    page.fill("#g-find", "E107")
    page.select_option("#g-action", "order_export")
    page.select_option("#g-column", PHONE)
    check(page, ref, {"action": "order_export", "field": PHONE}, "E107")
    person = employee(page, "E107")
    audit = person.locator(".gd-proof-audit")
    expect(person.locator(".gd-counts")).to_contain_text("有拒绝记录 · 未见成功")
    expect(audit).to_contain_text("本期未见成功")
    expect(audit).to_contain_text("拒绝 1 次")
    expect(audit.locator("time")).to_have_count(0)
    screenshot(page, shots, f"{width}-directory-denied")
    page.select_option("#g-action", "order_lookup")
    check(page, ref, {"action": "order_lookup", "field": PHONE}, "E107")
    page.select_option("#g-column", "")
    check(page, ref, {"action": "order_lookup"}, "E107")
    expect(audit).to_contain_text("最近成功")
    expect(audit).to_contain_text("E107-A1")
    expect(audit).not_to_contain_text("拒绝")
    page.locator("#g-clear").click()
    check(page, ref, {})


def links(page, app, ref, width, shots):
    page.goto(
        app + "#directory?role=order_admin&office=south&area=east&action=order_export"
        "&field=order_export_file.phone&mode=entry"
    )
    expect(page.locator("#g-role")).to_have_value("order_admin")
    check(page, ref, TRANSFER)
    page.select_option("#g-employee-status", "active")
    check(page, ref, TRANSFER | {"status": "active"})
    page.locator("[data-dir-reset]").click()
    check(page, ref, {})
    page.locator('.gd-presets a[href*="mode=inherited"]').click()
    expect(page.locator("#g-path-mode")).to_have_value("inherited")
    check(page, ref, {"role": "orders", "mode": "inherited"})
    page.select_option("#g-role", "")
    expect(page.locator("#g-path-mode")).to_be_disabled()
    check(page, ref, {})
    bad = [
        "role=orders&role=order_admin",
        "area=east&area=east",
        "role=orders&extra=x",
        "mode=inherited",
        "role=orders&mode=wrong",
        "role=constructor",
        "status=unknown",
        "office=home",
        "area=all",
        "action=bad",
        "field=missing.phone",
    ]
    for params in bad:
        page.goto(app + "#directory?" + params)
        expect(page.locator('#work [role="alert"]')).to_be_visible()
        expect(page.locator(".g-directory-row")).to_have_count(0)
        layout(page)
        if params == bad[0]:
            screenshot(page, shots, f"{width}-directory-invalid")
        page.locator("#g-clear").click()
        expect(page.locator("#g-find")).to_be_visible()
        check(page, ref, {})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    shots = parser.parse_args().screenshots
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="accessrisk-directory-") as temp, server() as base:
        folder = Path(temp)
        for pattern in (
            "governance*",
            "enterprise-map*",
            "least-privilege-data.js",
            "pooled-data.js",
        ):
            for asset in WEB.glob(pattern):
                shutil.copyfile(asset, folder / asset.name)
        ref = Directory(folder)
        filename = PAGE.rsplit("/", 1)[1]
        offline = (folder / filename).as_uri()
        errors = []

        def local(route):
            url = route.request.url
            if url.startswith((folder.as_uri() + "/", base + "/", "data:")):
                route.continue_()
            else:
                errors.append(url)
                route.abort()

        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(service_workers="block")
            context.route("**/*", local)
            context.on("weberror", lambda error: errors.append(str(error.error)))
            context.set_default_timeout(4500)
            for app in (offline, base + "/" + filename):
                for width in WIDTHS:
                    page = context.new_page()
                    page.set_viewport_size({"width": width, "height": 895})
                    output = shots if app == offline else None
                    transfer(page, app, ref, width, output)
                    evidence(page, ref, width, output)
                    links(page, app, ref, width, output)
                    if app != offline:
                        expect(page.locator("#gov-connection")).to_have_text("本机复算可用")
                    if width == WIDTHS[0]:
                        matrix(page, ref)
                    page.close()
                    assert not errors, errors
                    print(width, "offline" if app == offline else "loopback", "passed", flush=True)
            browser.close()


if __name__ == "__main__":
    main()
