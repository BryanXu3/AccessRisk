"""Check the governance map against synthetic grants and successful audits."""

import json
from collections import defaultdict
from contextlib import contextmanager
from itertools import batched
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from accessrisk.replay_server import ReplayServer

WEB = Path(__file__).resolve().parents[1] / "web"
PAGE = (WEB / "governance.html").as_uri() + "#map/customer.phone"
WIDTHS = (1440, 1031, 768, 390, 320)
INVALID_SELECTIONS = (
    "area=east&area=south",
    "mode=all&%6dode=download",
    "area=east&role=orders",
    "tab=unknown",
    "filter=unregistered",
    "mode=external",
    "area=missing",
    "action=unknown",
    "action=",
    "area=east&&tab=roles",
    "?area=east",
    "area=south&",
    "area=east&tab=roles?",
    "__proto__=example",
)


@contextmanager
def replay():
    with TemporaryDirectory(prefix="enterprise-map-") as folder:
        root = Path(folder)
        (root / "web").mkdir()
        for name in (
            "governance.html",
            "governance.css",
            "governance.js",
            "governance-data.js",
            "governance-directory.js",
            "governance-directory.css",
            "enterprise-map.css",
            "enterprise-map.js",
            "least-privilege-data.js",
            "pooled-data.js",
        ):
            copyfile(WEB / name, root / "web" / name)
        cases = root / "results/triage-v5/cases.json"
        cases.parent.mkdir(parents=True)
        cases.write_text('[{"id":"synthetic-map"}]')
        with ReplayServer(0, root=root) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}"
            finally:
                server.shutdown()
                thread.join(timeout=5)


def expected(data):
    """Rebuild the selected branch without consulting the precomputed field index."""
    company = data["company"]
    parents, children = defaultdict(set), defaultdict(set)
    for edge in data["catalog"]["lineage"]:
        children[edge["src"]].add(edge["dst"])
        parents[edge["dst"]].add(edge["src"])

    def closure(key, edges):
        visited, pending = set(), {key}
        while pending:
            current = pending.pop()
            visited.add(current)
            pending.update(edges[current] - visited)
        return visited

    includes = {key: set(role["includes"]) for key, role in company["roles"].items()}
    paths = {key: closure(key, includes) for key in includes}
    expanded = {
        key: {a for inherited in group for a in company["roles"][inherited]["actions"]}
        for key, group in paths.items()
    }
    sources = {
        key
        for asset in data["catalog"]["assets"]
        if asset["kind"] == "table"
        for key in asset["fields"]
    }
    assert len(sources) == 22
    cases = {}
    for column in data["catalog"]["fields"]:
        key = column["id"]
        branch = closure(key, children)
        actions = {
            action
            for action, row in company["actions"].items()
            if branch.intersection(row["fields"])
        }
        exports = {k for k in actions if company["actions"][k]["operation"] == "export"}
        activity, events = {}, []
        for person in company["people"].values():
            held = {
                k
                for grant in person["grants"]
                if grant["active"]
                for k in expanded[grant["role"]]
                if k in actions
            }
            successes = [
                e
                for e in person["audit"]
                if e["result"] == "success" and branch.intersection(e["fields"])
            ]
            events.extend(e["id"] for e in successes)
            if not held:
                continue
            dates = [e["date"] for e in successes]
            export_dates = [e["date"] for e in successes if e["action"] in exports]
            stats = {}
            if actions - exports:
                stats["current"] = [len(dates), max(dates, default=None)]
            if held & exports or export_dates:
                stats["export"] = [len(export_dates), max(export_dates, default=None)]
            activity[person["id"]] = stats
        roles = [k for k in expanded if actions & expanded[k]]
        members = {}
        for role in roles:
            entry, inherited = set(), set()
            for person in company["people"].values():
                for grant in person["grants"]:
                    if grant["start"] <= 0 < grant["end"] and role in paths[grant["role"]]:
                        (entry if grant["role"] == role else inherited).add(person["id"])
            members[role] = [len(entry), sorted(entry | inherited)]
        ancestors = closure(key, parents)
        nodes = branch | ancestors
        # Join-only inputs can still open the source experiment without a projected column.
        suffixes = {""} if key in sources or not actions else {"~" + code for code in actions}
        cases[key] = {
            "nodes": sorted(nodes),
            "influence": sorted(
                f"#influence/{source}{suffix}"
                for source in ancestors & sources
                for suffix in suffixes
            ),
            "holders": sorted(activity),
            "activity": activity,
            "events": sorted(events),
            "roles": sorted(roles),
            "members": members,
            "actions": sorted(actions),
            "edges": sum(
                e["src"] in nodes and e["dst"] in nodes for e in data["catalog"]["lineage"]
            ),
            "below": sorted(branch - {key}),
        }
    assert len(cases) == 63
    assert cases["legacy_report.old_memo"]["influence"] == []
    assert cases["order_masked.phone"]["influence"] == ["#influence/customer.phone~order_lookup"]
    assert cases["reconciliation.delta_minor"]["influence"] == [
        "#influence/orders.amount_minor~cash_reconcile",
        "#influence/payment.paid_minor~cash_reconcile",
    ]
    return cases


# Re-render the same shell to catch stale field, tab, and filter state between route changes.
CHECK_BRANCHES = """
cases => {
  const container = document.querySelector('#work');
  const query = selector => container.querySelector(selector);
  const all = selector => [...container.querySelectorAll(selector)];
  const same = (a,b) => JSON.stringify(a) === JSON.stringify(b);
  const failures = [];
  const tabs = {holders:'holder', roles:'role', events:'event'};
  for (const [id, test] of Object.entries(cases)) {
    window.renderEnterpriseMap(container,id);
    const fail = message => failures.push([id,message]);
    const nodes = all('.emap-node');
    if (!same(nodes.map(el=>el.dataset.emNode).sort(),test.nodes)) fail('lineage');
    if (location.hash !== '#map/'+id) fail('default address');
    if (query('.emap-current').dataset.emNode !== id) fail('focus');
    if (all('.emap-edge').length !== test.edges) fail('edges');
    if (!same(all('.emap-select option').slice(1).map(el=>el.value).sort(),test.actions)) fail('actions');
    const boxes = nodes.map(el=>el.getBoundingClientRect());
    const stage = query('.emap-stage').getBoundingClientRect();
    for (const [i,box] of boxes.entries()) {
      if (box.top < stage.top || box.bottom > stage.bottom ||
          box.left < stage.left || box.right > stage.right) fail('clipped '+i);
      if (boxes.slice(i+1).some(r=>r.left<box.right && box.left<r.right &&
          r.top<box.bottom && box.top<r.bottom)) fail('overlap '+i);
    }
    for (const [name, attr] of Object.entries(tabs)) {
      const button = query('[data-em-tab="'+name+'"]');
      button.click();
      const links = all('.emap-influence');
      if (!same(links.map(a=>a.getAttribute('href')).sort(),test.influence) ||
          links.some(a=>!a.checkVisibility() || !a.textContent.trim())) fail(name+' influence links');
      if (!links.length && !query('.emap-experiments').textContent.includes('源字段')) fail('unknown origin');
      const ids = all('[data-em-'+attr+']').map(el=>el.getAttribute('data-em-'+attr)).sort();
      if (!same(ids,test[name])) fail(name);
      if (name==='roles') for (const row of all('[data-em-role]')) {
        const [n,members] = test.members[row.dataset.emRole];
        const counts = [...row.querySelectorAll('.emap-role-numbers b')].map(el=>Number(el.textContent));
        const people = [...row.querySelectorAll('[data-em-member]')].map(el=>el.dataset.emMember).sort();
        if (!same(counts,[n,members.length]) || !same(people,members)) fail('role members '+row.dataset.emRole);
      }
      if (name==='holders') for (const row of all('[data-em-holder]')) {
        const stats = {};
        for (const cell of row.querySelectorAll('summary [data-em-stat]')) {
          const n = cell.firstChild.textContent.match(/[0-9]+/);
          stats[cell.dataset.emStat] = [n ? Number(n[0]) : 0,cell.querySelector('time')?.dateTime ?? null];
          if (cell.scrollWidth>cell.clientWidth+1) fail('stat overflow');
        }
        if (!same(stats,test.activity[row.dataset.emHolder])) fail('usage '+row.dataset.emHolder);
      }
      if (+button.querySelector('span').textContent !== ids.length ||
          parseInt(query('.emap-count').textContent) !== ids.length) fail(name+' count');
      if (document.documentElement.scrollWidth>innerWidth) fail(name+' overflow');
    }
  }
  return failures;
}
"""


def check_downloads(page):
    def holder(subject):
        return page.locator(f'[data-em-holder="{subject}"]')

    def stat(subject, kind, label, latest=None):
        cell = holder(subject).locator(f'[data-em-stat="{kind}"]')
        expect(cell).to_contain_text(label)
        if latest:
            expect(cell.locator("time")).to_have_attribute("datetime", latest)
        else:
            expect(cell.locator("time")).to_have_count(0)

    expect(page.locator("[data-em-holder]")).to_have_count(12)
    for detail in (
        "10 人有下载路径",
        "在职且功能已核验 8 人",
        "在职待核验 1 人",
        "离职残留 1 人",
        "4 人有导出成功记录（共 4 次）",
    ):
        expect(page.locator(".emap-caption")).to_contain_text(detail)
    stat("E103", "current", "操作成功 3 次", "2026-12-12")
    stat("E103", "export", "其中导出 1 次", "2026-08-16")
    stat("E107", "current", "操作成功 1 次", "2026-12-12")
    stat("E107", "export", "未见导出成功")
    stat("E107", "export", "有拒绝记录")
    stat("E106", "export", "日志覆盖不足")
    stat("E109", "export", "未见导出成功")
    expect(holder("E109").locator("summary")).to_contain_text("下载权限残留")
    expect(holder("E301").locator("summary")).to_contain_text("下载待核验")

    page.locator('[data-em-filter="plain"]').click()
    expect(page.locator("[data-em-holder]")).to_have_count(9)
    expect(page.locator('[data-em-tab="events"] span')).to_have_text("6")
    stat("E103", "current", "操作成功 2 次", "2026-08-16")
    stat("E107", "current", "未见操作成功")
    stat("E107", "export", "有拒绝记录")
    holder("E107").locator("summary").click()
    expect(holder("E107").locator(".emap-staff-events")).to_have_count(0)
    expect(holder("E107").locator(".emap-baseline")).to_contain_text("E107-A1")
    expect(holder("E107").locator(".emap-baseline")).to_contain_text("查看脱敏订单")
    page.locator('[data-em-tab="events"]').click()
    expect(page.locator("[data-em-event]")).to_have_count(6)
    expect(page.locator('[data-em-filter="all"] b')).to_have_text("16 条")
    expect(page.locator('[data-em-filter="plain"] b')).to_have_text("6 条")
    expect(page.locator('[data-em-filter="download"] b')).to_have_text("4 条")
    expect(page.locator('[data-em-event^="E107-"]')).to_have_count(0)
    expect(page.locator(".emap-event .emap-masked")).to_have_count(0)
    page.locator('[data-em-filter="download"]').click()
    expect(page.locator("[data-em-event]")).to_have_count(4)
    page.locator('[data-em-tab="holders"]').click()
    expect(page.locator("[data-em-holder]")).to_have_count(10)
    expect(page.locator("summary [data-em-stat=current]")).to_have_count(0)
    stat("E103", "export", "导出成功 1 次", "2026-08-16")
    stat("E107", "export", "未见导出成功")
    page.locator('[data-em-filter="unknown"]').click()
    expect(page.locator(".emap-caption")).to_contain_text("在职且功能已核验 0 人")
    expect(page.locator(".emap-caption")).to_contain_text("在职待核验 1 人")
    expect(holder("E301").locator("summary")).to_contain_text("下载待核验")

    page.locator('[data-em-mode="download"]').click()
    expect(page.locator('[data-em-filter="unknown"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator("[data-em-holder]")).to_have_count(1)
    expect(holder("E301")).to_be_visible()
    page.locator('[data-em-filter="all"]').click()
    expect(page.locator("summary [data-em-stat=current]")).to_have_count(0)
    stat("E103", "export", "导出成功 1 次", "2026-08-16")
    stat("E107", "export", "未见导出成功")
    holder("E107").locator("summary").click()
    expect(holder("E107").locator(".emap-staff-events")).to_have_count(0)
    stat("E107", "all", "操作成功 1 次", "2026-12-12")
    stat("E107", "all-export", "未见导出成功")
    holder("E103").locator("summary").click()
    expect(holder("E103").locator(".emap-staff-events code")).to_have_text("E103-A3")
    stat("E103", "all", "操作成功 3 次", "2026-12-12")
    stat("E103", "all-export", "其中导出 1 次", "2026-08-16")

    page.locator('[data-em-mode="unknown"]').click()
    expect(page.locator(".emap-caption")).to_contain_text("未见导出成功记录")
    stat("E301", "export", "未见导出成功")
    page.locator('[data-em-mode="all"]').click()
    page.locator(".emap-select select").select_option("order_lookup")
    expect(page.locator("summary [data-em-stat=export]")).to_have_count(0)
    stat("E103", "current", "操作成功 1 次", "2026-12-12")
    page.locator(".emap-select select").select_option("order_export")
    expect(page.locator(".emap-caption")).to_contain_text("3 人有导出成功记录（共 3 次）")
    stat("E103", "export", "导出成功 1 次", "2026-08-16")
    page.locator('[data-em-filter="left"]').click()
    expect(page.locator(".emap-caption")).to_contain_text("未见导出成功记录")
    expect(page.locator("summary time")).to_have_count(0)
    page.locator(".emap-select select").select_option("")
    page.locator('[data-em-filter="all"]').click()


def check_regions(page):
    region = page.locator("[data-em-region]")
    action = page.locator("[data-em-action]")
    order = page.locator('[data-em-role="orders"]')
    page.locator('[data-em-tab="roles"]').click()
    expect(page.locator('[data-em-filter="all"] b')).to_have_text("7 个")
    expect(order.locator(".emap-role-numbers b")).to_have_text(["3", "10"])
    expect(page.locator('[data-em-role="contacts"] .emap-role-numbers b')).to_have_text(["0", "1"])
    order.locator("summary").click()
    moved = order.locator('[data-em-member="E108"]')
    expect(moved).to_contain_text("入口 · 华南")
    expect(moved).to_contain_text("继承 · 华东")
    expect(order.locator('[data-em-member="E104"]')).to_have_count(1)
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    region.select_option("south")
    expect(order.locator(".emap-role-numbers b")).to_have_text(["1", "1"])
    page.locator('[data-em-tab="holders"]').click()
    action.select_option("order_lookup")
    expect(page.locator("[data-em-holder]")).to_have_count(1)
    expect(page.locator('[data-em-holder="E108"] summary')).to_contain_text("订单只读 · 华南")
    action.select_option("order_export")
    expect(page.locator("[data-em-holder]")).to_have_count(0)
    expect(page.locator('[data-em-tab="events"] span')).to_have_text("0")
    region.select_option("east")
    expect(page.locator("[data-em-holder]")).to_have_count(8)
    expect(page.locator('[data-em-tab="events"] span')).to_have_text("3")
    expect(page.locator('[data-em-holder="E108"] summary')).to_contain_text("订单管理 · 华东")
    page.locator('[data-em-filter="left"]').click()
    page.locator('[data-em-tab="roles"]').click()
    expect(page.locator(".emap-role-numbers a")).to_have_count(0)
    expect(page.locator(".emap-role-numbers b")).to_have_text(["1", "1"])
    page.locator('[data-em-filter="all"]').click()
    action.select_option("order_lookup")
    expect(order.locator(".emap-role-numbers b")).to_have_text(["2", "10"])
    expect(order.locator(".emap-role-numbers a").first).to_have_attribute(
        "href",
        "#directory?role=orders&mode=entry&area=east&action=order_lookup&field=order_masked.phone",
    )
    region.select_option("")
    action.select_option("")
    page.locator('[data-em-tab="holders"]').click()


def check_directory(page):
    page.locator('[data-em-tab="roles"]').click()
    for role, entry, area, field, employees in (
        ("orders", True, "", "order_masked.phone", ["E104", "E108", "E112"]),
        ("orders", False, "", "order_masked.phone", [f"E{i}" for i in range(103, 113)]),
        ("orders", True, "east", "order_masked.phone", ["E104", "E112"]),
        ("contacts", False, "", "customer_masked.phone", ["E403"]),
    ):
        page.locator("[data-em-region]").select_option(area)
        links = page.locator(f'[data-em-role="{role}"] .emap-role-numbers a')
        link = links.first if entry else links.last
        expect(link.locator("b")).to_have_text(str(len(employees)))
        link.click()
        expect(page.locator("#g-area")).to_have_value(area)
        expect(page.locator("#g-path-mode")).to_have_value("entry" if entry else "")
        expect(page.locator("#g-column")).to_have_value(field)
        rows = page.locator("#g-directory-list [data-employee]")
        expect(rows).to_have_count(len(employees))
        assert sorted(rows.evaluate_all("els=>els.map(e=>e.dataset.employee)")) == employees
        page.go_back()
        expect(page.locator(".emap-current")).to_have_attribute("data-em-node", "customer.phone")
        expect(page.locator("[data-em-region]")).to_have_value(area)
        expect(page.locator('[data-em-tab="roles"]')).to_have_attribute("aria-pressed", "true")
        expect(link.locator("b")).to_have_text(str(len(employees)))
    page.locator('[data-em-tab="holders"]').click()


def check_routes(page, cases):
    def click_node(key):
        page.locator(f'[data-em-node="{key}"]').click()
        expect(page.locator(".emap-current")).to_have_attribute("data-em-node", key)

    for child in cases["customer.phone"]["below"]:
        click_node(child)
        click_node("customer.phone")
    box = page.locator(".emap-search input")
    box.click()
    expect(page.locator("[data-em-result]")).to_have_count(len(cases))
    box.fill("not-a-field")
    expect(page.locator(".emap-hit")).to_contain_text("未找到")
    box.press("Escape")
    expect(page.locator(".emap-popup")).to_be_hidden()
    box.fill("客户主档")
    expect(page.locator("[data-em-result]")).to_have_count(5)
    box.fill("customer_masked.phone")
    box.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(page.locator(".emap-current")).to_have_attribute("data-em-node", "customer_masked.phone")
    expect(page.locator("[data-em-holder]")).to_have_count(1)
    expect(page.locator('[data-em-holder="E403"]')).to_be_visible()
    page.locator('[data-em-tab="events"]').click()
    expect(page.locator(".emap-empty")).to_contain_text("未见")
    click_node("customer.phone")
    expect(page.locator("[data-em-holder]")).to_have_count(12)
    page.locator('[data-em-tab="events"]').click()
    page.locator('[data-em-mode="download"]').click()
    expect(page.locator("[data-em-event]")).to_have_count(4)
    page.locator('[data-em-mode="unknown"]').click()
    expect(page.locator("[data-em-event]")).to_have_count(0)
    page.locator('[data-em-tab="holders"]').click()
    expect(page.locator("[data-em-holder]")).to_have_count(1)
    expect(page.locator('[data-em-holder="E301"]')).to_be_visible()
    click_node("legacy_report.phone_hint")
    expect(page.locator(".emap-readout")).to_contain_text("未获准")
    expect(page.locator(".emap-caption")).to_contain_text("在职待核验 1 人")
    expect(page.locator(".emap-evidence")).not_to_contain_text("可下载")
    click_node("customer.phone")
    page.locator(".emap-select select").select_option("order_lookup")
    expect(page.locator("[data-em-holder]")).to_have_count(10)
    expect(page.locator(".emap-staff .emap-plain")).to_have_count(0)
    page.locator(".emap-select select").select_option("order_export")
    page.locator('[data-em-tab="events"]').click()
    expect(page.locator("[data-em-event]")).to_have_count(3)
    expect(page.locator('[data-em-event^="E107-"]')).to_have_count(0)
    page.locator(".emap-select select").select_option("")
    page.locator('[data-em-tab="holders"]').click()
    page.locator('[data-em-filter="left"]').click()
    expect(page.locator("[data-em-holder]")).to_have_count(1)
    page.locator('[data-em-holder="E109"] summary').click()
    expect(page.locator(".emap-residual")).to_be_visible()
    expect(page.locator(".emap-staff-events")).to_contain_text("E109-A1")
    page.locator('.emap-expanded a[href="#person/E109"]').click()
    expect(page).to_have_url(PAGE.split("#")[0] + "#person/E109")
    page.go_back()
    expect(page.locator(".emap-current")).to_have_attribute("data-em-node", "customer.phone")
    expect(page).to_have_url(PAGE + "?filter=left")
    expect(page.locator("[data-em-holder]")).to_have_count(1)
    expect(page.locator('[data-em-holder="E109"]')).to_be_visible()
    page.locator("[data-em-reset]").click()
    expect(page).to_have_url(PAGE)
    expect(page.locator("[data-em-holder]")).to_have_count(12)


def check_selection(page):
    """Mode, action and scope must continue to describe the same evidence after navigation."""
    app = page.url.split("#")[0]
    start = app + "#map/customer.phone"
    region = page.locator("[data-em-region]")
    action = page.locator("[data-em-action]")
    conflict = page.locator(".emap-conflict")
    reset = page.locator("[data-em-reset]")

    def control(key, value):
        return page.locator(f'[data-em-{key}="{value}"]')

    def counts(holders, roles, events):
        expect(page.locator("[data-em-tab] span")).to_have_text(
            [str(n) for n in (holders, roles, events)]
        )
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")

    def defaults():
        expect(page).to_have_url(start)
        expect(action).to_have_value("")
        expect(region).to_have_value("")
        for key, value in (("mode", "all"), ("filter", "all"), ("tab", "holders")):
            expect(control(key, value)).to_have_attribute("aria-pressed", "true")
        expect(conflict).to_be_hidden()
        counts(12, 7, 16)

    page.goto("about:blank")
    page.goto(start)
    defaults()
    length = page.evaluate("history.length")
    region.select_option("south")
    action.select_option("order_export")
    counts(0, 0, 0)
    for mode in ("download", "download", "all"):
        control("mode", mode).click()
        prefix = "" if mode == "all" else "mode=download&"
        expect(page).to_have_url(start + "?" + prefix + "area=south&action=order_export")
        expect(region).to_have_value("south")
        expect(action).to_have_value("order_export")
        expect(conflict).to_be_hidden()
        counts(0, 0, 0)

    action.select_option("order_lookup")
    counts(1, 1, 1)
    expect(control("holder", "E108")).to_be_visible()
    control("mode", "download").click()
    assert page.evaluate("history.length") == length
    for refresh in (False, True):
        if refresh:
            page.reload()
        expect(page).to_have_url(start + "?mode=download&area=south&action=order_lookup")
        expect(action).to_have_value("order_lookup")
        expect(conflict).to_contain_text("当前血缘不含“查看脱敏订单”")
        expect(page.locator(".emap-influence")).to_have_count(0)
        counts(0, 0, 0)
    control("mode", "all").click()
    counts(1, 1, 1)
    control("mode", "download").click()
    reset.click()
    defaults()

    control("filter", "plain").click()
    action.select_option("order_lookup")
    expect(page).to_have_url(start + "?action=order_lookup&filter=plain")
    expect(control("filter", "plain")).to_have_attribute("aria-pressed", "true")
    expect(action).to_have_value("order_lookup")
    expect(conflict).to_be_visible()
    counts(0, 0, 0)
    reset.click()
    defaults()

    combined = start + "?mode=download&area=east&action=order_export&filter=plain&tab=roles"
    members = [f"E{i}" for i in (103, 105, 106, 107, 108, 109, 110, 111)]
    role = control("role", "order_admin")
    link = role.locator(".emap-role-numbers a").first

    def check_east():
        expect(page).to_have_url(combined)
        expect(region).to_have_value("east")
        expect(action).to_have_value("order_export")
        for key, value in (("mode", "download"), ("filter", "plain"), ("tab", "roles")):
            expect(control(key, value)).to_have_attribute("aria-pressed", "true")
        counts(8, 1, 3)
        expect(role.locator(".emap-role-numbers b")).to_have_text(["8", "8"])
        assert (
            role.locator("[data-em-member]").evaluate_all(
                "els=>els.map(e=>e.dataset.emMember).sort()"
            )
            == members
        )
        expect(link).to_have_attribute(
            "href",
            "#directory?role=order_admin&mode=entry&area=east&action=order_export"
            "&field=order_export_file.phone",
        )
        expect(page.locator(".emap-influence")).to_have_attribute(
            "href", "#influence/customer.phone~order_export"
        )

    region.select_option("east")
    action.select_option("order_export")
    control("mode", "download").click()
    control("filter", "plain").click()
    control("tab", "roles").click()
    check_east()
    role.locator("summary").click()
    control("mode", "download").click()
    control("filter", "plain").click()
    control("tab", "roles").click()
    expect(role.locator("details[open]")).to_have_count(1)
    link.click()
    rows = page.locator("#g-directory-list [data-employee]")
    expect(rows).to_have_count(8)
    assert rows.evaluate_all("els=>els.map(e=>e.dataset.employee).sort()") == members
    expect(page.locator("#g-found")).to_contain_text("3 人有成功操作")
    page.go_back()
    check_east()
    page.reload()
    check_east()
    control("node", "order_export_file.phone").click()
    expect(page).to_have_url(app + "#map/order_export_file.phone")
    expect(region).to_have_value("")
    expect(action).to_have_value("")
    expect(control("tab", "holders")).to_have_attribute("aria-pressed", "true")
    expect(control("filter", "all")).to_have_attribute("aria-pressed", "true")
    expect(control("mode", "all")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("[data-em-holder]")).to_have_count(8)
    page.go_back()
    check_east()
    page.goto(start + "?tab=roles&filter=plain&action=order_export&area=east&mode=download")
    check_east()
    reset.click()
    defaults()


def check_invalid_selection(page):
    start = page.url.split("#")[0] + "#map/order_masked.phone"
    for query in (*INVALID_SELECTIONS, "mode=download"):
        page.goto(start + "?" + query)
        expect(page.locator(".emap-invalid[role=alert]")).to_be_visible()
        expect(page.locator(".emap-current, .emap-rows, .emap-influence")).to_have_count(0)
        page.locator("[data-em-reset]").click()
        expect(page).to_have_url(start)
        expect(page.locator("[data-em-holder]")).to_have_count(10)

    # A real action outside this field's lineage is a valid but empty intersection.
    page.goto(start + "?action=order_export")
    expect(page.locator(".emap-conflict")).to_contain_text("导出订单明细")
    expect(page.locator("[data-em-action]")).to_have_value("order_export")
    expect(page.locator("[data-em-tab] span")).to_have_text(["0", "0", "0"])


def main():
    data = json.loads(
        (WEB / "governance-data.js").read_text().split(" = ", 1)[1].strip().removesuffix(";")
    )
    cases = expected(data)
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome", headless=True)
        errors, requests = [], []
        for width in WIDTHS:
            page = browser.new_page(
                viewport={"width": width, "height": 920}, reduced_motion="reduce", offline=True
            )
            page.set_default_timeout(3500)
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.on(
                "request",
                lambda req: requests.append(req.url) if req.url.startswith("http") else None,
            )
            page.goto(PAGE)
            expect(page.locator(".emap-current")).to_have_attribute(
                "data-em-node", "customer.phone"
            )
            if width in (1440, 390, 320):
                check_downloads(page)
                check_regions(page)
                check_directory(page)
                check_routes(page, cases)
                check_selection(page)
                check_invalid_selection(page)
            # Keep each document below Chrome's navigation rate limit for history changes.
            for group in batched(cases.items(), 20):
                page.goto("about:blank")
                page.goto(PAGE)
                failures = page.evaluate(CHECK_BRANCHES, dict(group))
                assert not failures, (width, failures[:8])
            page.close()
        with replay() as origin:
            page = browser.new_page(viewport={"width": 1280, "height": 920})
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith(origin + "/")
                    else route.abort()
                ),
            )
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.goto(origin + "/governance.html#map/customer.phone")
            expect(page.locator("#gov-connection")).to_have_attribute("data-live", "true")
            check_downloads(page)
            check_regions(page)
            check_directory(page)
            check_selection(page)
            check_invalid_selection(page)
            page.close()
        browser.close()
        assert not errors and not requests, (errors, requests)
    print(
        json.dumps(
            {
                "fields": len(cases),
                "influence_links": sum(len(c["influence"]) for c in cases.values()),
                "invalid_selections": len(INVALID_SELECTIONS) + 1,
                "widths": WIDTHS,
                "offline": True,
                "replay": True,
                "errors": errors,
            }
        )
    )


if __name__ == "__main__":
    main()
