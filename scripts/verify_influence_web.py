"""Verify the field influence lab in Chrome, offline and on isolated loopback."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_governance_web import PAGE, SHELL_ASSETS, WEB, layout, server

from accessrisk.enterprise_catalog import build_catalog

LIVE = "http://127.0.0.1:18860"
SNAPSHOT = "influence-data.js"
ASSETS = (
    *SHELL_ASSETS,
    "governance-influence.css",
    "governance-influence.js",
    SNAPSHOT,
)
WIDTHS = (1440, 1024, 768, 390, 320)
PREFIX = "#influence/"
DEFAULT = "payment.order_id~cash_reconcile"
EXAMPLES = {
    DEFAULT: "匹配不到付款",
    "relink~order_lookup": "客户的绑定关系",
    "phone_prefix~order_lookup": "末四位",
    "orders.order_id~order_summary": "非空订单号",
}
EXTRAS = {
    "relink": ("orders.customer_id", 12, {"order_lookup", "order_export", "legacy_export"}),
    "phone_prefix": (
        "customer.phone",
        9,
        {"phone_plain", "order_export", "contact_export", "legacy_export"},
    ),
    "bank_prefix": ("payment.bank_account", 12, {"pay_submit", "pay_approve"}),
}
BUCKETS = {
    "effect": "无路径，有变化",
    "both": "有路径，有变化",
    "path": "有路径，未变",
    "neither": "无路径，未变",
}


def outcome(group, action, path, trials):
    """Expected results for the fixed one-to-one joins and four populated regions."""
    if group in EXTRAS:
        return 0, trials if action in EXTRAS[group][2] else 0
    if group in {"customer.customer_id", "orders.customer_id"}:
        if action in {"order_lookup", "order_export", "cash_reconcile", "legacy_export"}:
            return trials, 0
        if action == "order_summary":
            return 0, trials
    if action == "order_lookup" and group in {"orders.order_id", "service_ticket.order_id"}:
        return trials, 0
    if action == "cash_reconcile" and group in {"orders.order_id", "payment.order_id"}:
        return trials, 0
    # Replacing a non-null ID with another non-null ID preserves COUNT(order_id).
    if group == "orders.order_id" and action == "order_summary":
        return 0, 0
    return 0, trials if path else 0


def bucket(row):
    if row["count"] or row["same"]:
        return "both" if row["path"] else "effect"
    return "path" if row["path"] else "neither"


class Reference:
    def __init__(self, assets):
        catalog = build_catalog()
        for name, prefix in (
            ("governance-data.js", "window.GOVERNANCE = "),
            ("least-privilege-data.js", "window.LEAST_PRIVILEGE = "),
            (
                "pooled-data.js",
                "// 由 scripts/verify_pooled_postgres.py --write-web 生成。\nwindow.POOLED_STUDY = ",
            ),
        ):
            raw = assets[name]
            assert raw.startswith(prefix.encode()) and raw.endswith(b";\n"), name
            data = json.loads(raw[len(prefix.encode()) : -2])
            if name == "governance-data.js":
                assert data["synthetic"] is True and data["catalog"] == catalog

        self.fields = {f["id"]: f for f in catalog["fields"]}
        self.actions = {a["id"]: a for a in catalog["actions"]}
        tables = [a for a in catalog["assets"] if a["kind"] == "table"]
        self.sources = [field for table in tables for field in table["fields"]]
        assert len(tables) == 5 and len(self.sources) == 22 and len(self.actions) == 11
        assert len(self.fields) == 63
        self.groups = [*self.sources, *EXTRAS]
        self.labels = {
            field: table["title"] + " · " + self.fields[field]["title"]
            for table in tables
            for field in table["fields"]
        }
        self.labels.update(
            relink="同区换客户", phone_prefix="手机号只改首位", bank_prefix="账号只改首位"
        )
        self.paths = {}
        for source in self.fields:
            reach = {source}
            while added := {e["dst"] for e in catalog["lineage"] if e["src"] in reach} - reach:
                reach.update(added)
            self.paths[source] = reach

        self.rows = {}
        self.buckets = {k: [] for k in BUCKETS}
        for group in self.groups:
            if group in EXTRAS:
                source, trials, _ = EXTRAS[group]
                mode = group
            else:
                source = group
                trials = 1 if source.startswith("audit_event.") else 12
                mode = "baseline"
            for action, info in self.actions.items():
                path = not self.paths[source].isdisjoint(info["fields"])
                count, same = outcome(group, action, path, trials)
                case = group + "~" + action
                self.rows[case] = row = {
                    "mode": mode,
                    "source": source,
                    "action": action,
                    "path": path,
                    "trials": trials,
                    "count": count,
                    "same": same,
                }
                if mode == "baseline":
                    self.buckets[bucket(row)].append(case)
        assert [len(b) for b in self.buckets.values()] == [12, 40, 1, 189]
        assert sum(r["trials"] for r in self.rows.values() if r["mode"] == "baseline") == 2420
        rows = sorted(self.rows.values(), key=lambda r: (r["mode"], r["source"], r["action"]))
        assert len(rows) == 275
        self.report = {"schema": 1, "synthetic": True, "rows": rows}
        # Compare the complete assignment before any browser can execute it.
        body = json.dumps(self.report, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        assert assets[SNAPSHOT] == f"window.ACCESS_INFLUENCE={body};\n".encode(), SNAPSHOT

    def first(self, group):
        cases = [group + "~" + action for action in self.actions]
        priority = {"effect": 0, "both": 1, "path": 1, "neither": 2}
        return min(cases, key=lambda case: priority[bucket(self.rows[case])])

    def map_targets(self, field):
        """Follow only paths from a physical column through this field to an output."""
        inputs = [k for k in self.sources if field in self.paths[k]]
        outputs = [
            k
            for k, info in self.actions.items()
            if not self.paths[field].isdisjoint(info["fields"])
        ]
        if field in self.sources or not outputs:
            return inputs
        targets = [f"{source}~{action}" for source in inputs for action in outputs]
        assert all(self.rows[key]["path"] for key in targets)
        return targets

    def description(self, case):
        group, action = case.split("~")
        return self.labels[group] + " → " + self.actions[action]["title"]


def current(page, app, ref, case):
    group, action = case.split("~")
    row = ref.rows[case]
    source = row["source"]
    info = ref.actions[action]
    selected = f'.inf-list[data-group="{group}"] [data-action="{action}"][aria-pressed=true]'
    state = page.locator(selected).evaluate(
        r"""active => {
            const lab = active.closest('#influence');
            const all = (s, root=lab) => [...root.querySelectorAll(s)];
            const one = (s, root=lab) => root.querySelector(s);
            const text = el => el.textContent.trim();
            const visible = el => el.checkVisibility({visibilityProperty:true,opacityProperty:true});
            const button = el => visible(el) && !el.disabled && el.tabIndex >= 0;
            const pressed = el => el.getAttribute('aria-pressed');
            const rows = all('.inf-list button').filter(button).map(el => [
                el.dataset.action, pressed(el), text(one('span', el)), text(one('.inf-path', el)),
                text(one('b', el)), el.getAttribute('aria-label'),
                all('.inf-strip i', el).filter(visible).map(i=>i.className)
            ]);
            const cols = all('.inf-cols a').filter(visible).map(a => [
                a.getAttribute('href'), text(a), a.classList.contains('on')
            ]);
            const forbidden = /\d{7,}|[\w.+-]+@[\w.-]+\.\w+|INFLUENCE_SENTINEL|\bSELECT\b[^<>]*\bFROM\b/i;
            return {
                url:location.href, source:one('#inf-source').value, action:one('#inf-action').value,
                title:document.title, back:one('a[data-back]').getAttribute('href'),
                rows, cols, total:text(one('[data-total]')), method:text(one('[data-method]')),
                examples:all('[data-example]').filter(button).map(b=>[b.dataset.example,pressed(b)]),
                buckets:all('[data-bucket]').filter(button).map(b=>[
                    b.dataset.bucket, text(one('span',b)), text(one('b',b)), b.classList.contains('related')
                ]),
                header:text(one('.inf-receipt header span')), finding:text(one('.inf-receipt h2')),
                route:all('.inf-route code').filter(visible).map(text),
                path:!one('.inf-route > span').classList.contains('broken'),
                stats:all('.inf-stats div').filter(visible).map(d=>[text(one('span',d)),text(one('strong',d))]),
                projection:text(one('.inf-why h3')), reason:text(one('.inf-why p')),
                caution:all('.inf-caution').filter(visible).length,
                unsafe:forbidden.test(lab.innerHTML) || !!one('a[download], input, form, a:not([href^="#map/"])')
            };
        }"""
    )
    assert state["url"] == app + PREFIX + case, (case, state["url"])
    assert (state["source"], state["action"]) == (group, action), case
    assert state["route"] == [source, action] and state["back"] == "#map/" + source, case
    assert state["path"] == row["path"] and not state["unsafe"], case
    title = info["title"]
    experiment = "主实验" if row["mode"] == "baseline" else "附加实验"
    assert state["header"].split() == [experiment, "·", title], case
    assert state["title"] == f"{ref.labels[group]} · {title} · 字段影响实验", case
    assert state["reason"] and state["method"] and EXAMPLES.get(case, "") in state["reason"], case
    method = {
        "relink": "同一区域",
        "phone_prefix": "9 个",
        "bank_prefix": "末四位",
        "customer.phone": "尾号不同",
        "payment.bank_account": "尾号不同",
        "customer.region": "大区",
    }.get(group, "10,000" if ref.fields[source]["type"] == "INTEGER" else "固定后缀")
    assert method in state["method"], (case, state["method"])
    assert state["examples"] == [[k, str(case == k).lower()] for k in EXAMPLES], case
    assert state["buckets"] == [
        [k, label, f"{len(ref.buckets[k])} 组", row["mode"] == "baseline" and bucket(row) == k]
        for k, label in BUCKETS.items()
    ], (case, state["buckets"])
    counts = row["count"], row["same"], row["trials"] - row["count"] - row["same"]
    assert state["stats"] == [
        [name, str(n)]
        for name, n in zip(("行数变化", "仅内容变化", "未见变化"), counts, strict=True)
    ], (case, state["stats"])
    assert (
        state["finding"]
        == {
            "effect": "没有取值路径，查询结果却变了",
            "both": "查询返回的行数变了" if row["count"] else "行数没变，内容变了",
            "path": "目录有取值路径，这次没变",
            "neither": "这次没有观察到变化",
        }[bucket(row)]
    ), (case, state["finding"])
    assert state["caution"] == int(not info["complete"]), case
    assert state["projection"] == f"查询输出的 {len(info['fields'])} 列", case
    assert state["cols"] == [
        ["#map/" + f, ref.fields[f]["title"] + (" ✓" if on else ""), on]
        for f in info["fields"]
        for on in [f in ref.paths[source]]
    ], (case, state["cols"])
    total = 0
    for (key, item), actual in zip(ref.actions.items(), state["rows"], strict=True):
        result = ref.rows[group + "~" + key]
        count, same, n = result["count"], result["same"], result["trials"]
        total += int(count + same > 0)
        path = "有" if result["path"] else "无"
        expected = [
            key,
            str(key == action).lower(),
            item["title"],
            path,
            f"{count + same} / {n}",
            f"{item['title']}，{path}取值路径，{n} 次中行数变化 {count} 次，仅内容变化 {same} 次",
            ["inf-amount"] * count + ["inf-values"] * same + ["inf-none"] * (n - count - same),
        ]
        assert actual == expected, (case, actual, expected)
    assert state["total"] == f"{total} / 11 项有变化", (case, state["total"])


def deep_links(page, app, ref):
    for index, case in enumerate(ref.rows):
        # Create a fresh document before reaching Chrome's navigation rate limit.
        if index % 66 == 0:
            page.goto("about:blank")
        page.goto(app + PREFIX + case)
        current(page, app, ref, case)
    for invalid in ("__proto__", "orders.state~unknown", "INFLUENCE_SENTINEL", DEFAULT + "~x"):
        page.goto(app + PREFIX + invalid)
        expect(page).to_have_url(app + PREFIX + DEFAULT)
        current(page, app, ref, DEFAULT)
    assert page.evaluate("window.ACCESS_INFLUENCE") == ref.report


def navigation(page, app, ref):
    page.goto("about:blank")
    page.goto(app + "#research")
    assert page.evaluate("window.ACCESS_INFLUENCE === undefined")
    entry = page.locator(f'#work a[href="{PREFIX + DEFAULT}"]')
    entry.press("Enter")
    current(page, app, ref, DEFAULT)
    history = [DEFAULT]
    for case in [*list(EXAMPLES)[1:], DEFAULT]:
        control = page.locator(f'[data-example="{case}"]')
        control.press("Enter")
        current(page, app, ref, case)
        expect(control).to_be_focused()
        history.append(case)

    page.locator(".inf-examples button").last.focus()
    for index, action in enumerate(ref.actions):
        control = page.locator(f'.inf-list [data-action="{action}"]')
        page.keyboard.press("Tab")
        expect(control).to_be_focused()
        page.keyboard.press("Enter" if index % 2 == 0 else "Space")
        case = "payment.order_id~" + action
        current(page, app, ref, case)
        expect(control).to_be_focused()
        history.append(case)

    source = page.locator("#inf-source")
    source.select_option("service_ticket.note")
    history.append(ref.first("service_ticket.note"))
    current(page, app, ref, history[-1])
    picker = page.locator("#inf-pick")
    expect(picker).to_be_hidden()
    for category, cases in ref.buckets.items():
        control = page.locator(f'[data-bucket="{category}"]')
        control.press("Enter")
        expect(picker).to_be_focused()
        expect(page.locator('[data-bucket][aria-pressed="true"]')).to_have_attribute(
            "data-bucket", category
        )
        options = picker.evaluate("el => Array.from(el.options, o => [o.value, o.text])")
        assert sorted(options) == sorted([k, ref.description(k)] for k in cases), category
        case = options[-1][0]
        picker.select_option(case)
        page.locator("[data-pick]").press("Space")
        current(page, app, ref, case)
        expect(page.locator(".inf-receipt")).to_be_focused()
        history.append(case)

    for case in reversed(history[:-1]):
        page.go_back()
        current(page, app, ref, case)
    page.go_back()
    expect(page).to_have_url(app + "#research")
    expect(entry).to_be_visible()
    for case in history:
        page.go_forward()
        current(page, app, ref, case)
    page.reload()
    current(page, app, ref, history[-1])
    assert source.evaluate("el => Array.from(el.options, o => [o.value, o.text])") == [
        [k, ref.labels[k]] for k in ref.groups
    ]
    for group in ref.groups:
        source.select_option(group)
        current(page, app, ref, ref.first(group))


def maps(page, app, ref):
    field = page.locator(".emap-current")
    origin = page.locator("#influence [data-map-origin]")
    back = page.locator("#influence [data-back]")
    for n, key in enumerate(ref.fields):
        if n % 12 == 0:
            page.goto("about:blank")
        address = "#map/" + key
        page.goto(app + address)
        expect(field).to_have_attribute("data-em-node", key)
        targets = ref.map_targets(key)
        expect(page.locator(".emap-influence")).to_have_count(len(targets))
        for target in targets:
            entry = page.locator(f'.emap-influence[href="{PREFIX + target}"]')
            expect(entry).to_be_visible()
            entry.press("Enter")
            case = ref.first(target) if target in ref.sources else target
            current(page, app, ref, case)
            expect(back).to_be_visible()
            if key in ref.sources:
                expect(origin).to_be_hidden()
            else:
                expect(origin).to_be_visible()
                expect(origin).to_have_attribute("href", address)
                expect(origin).to_contain_text(ref.fields[key]["title"])
            page.go_back()
            expect(page).to_have_url(app + address)
            expect(field).to_have_attribute("data-em-node", key)
    page.goto("about:blank")
    for case in [*EXAMPLES, "bank_prefix~cash_reconcile", "phone_prefix~legacy_export"]:
        page.goto(app + PREFIX + case)
        current(page, app, ref, case)
        row = ref.rows[case]
        links = [(back, row["source"])]
        for target in ref.actions[row["action"]]["fields"]:
            links.append((page.locator(f'.inf-cols a[href="#map/{target}"]'), target))
        for link, target in links:
            expect(link).to_be_visible()
            link.press("Enter")
            expect(page).to_have_url(app + "#map/" + target)
            expect(field).to_have_attribute("data-em-node", target)
            page.go_back()
            current(page, app, ref, case)


def filtered_origin(page, app, ref):
    """The selected employee evidence and the experiment's input are different destinations."""
    page.goto("about:blank")
    field = "order_export_file.phone"
    address = f"#map/{field}?mode=download&area=east&action=order_export&filter=plain&tab=events"
    case = "customer.phone~order_export"
    origin = page.locator("#influence [data-map-origin]")
    back = page.locator("#influence [data-back]")

    def check_map():
        expect(page).to_have_url(app + address)
        expect(page.locator(".emap-current")).to_have_attribute("data-em-node", field)
        expect(page.locator("[data-em-region]")).to_have_value("east")
        expect(page.locator("[data-em-action]")).to_have_value("order_export")
        for name, value in (("mode", "download"), ("filter", "plain"), ("tab", "events")):
            expect(page.locator(f'[data-em-{name}="{value}"]')).to_have_attribute(
                "aria-pressed", "true"
            )
        events = page.locator("[data-em-event]")
        expect(events).to_have_count(3)
        assert events.evaluate_all("els=>els.map(el=>el.dataset.emEvent).sort()") == [
            "E103-A3",
            "E105-A3",
            "E108-A2",
        ]

    def check_lab():
        current(page, app, ref, case)
        expect(origin).to_be_visible()
        expect(origin).to_have_attribute("href", address)
        expect(back).to_be_visible()
        expect(back).to_have_attribute("href", "#map/customer.phone")
        fits(page)

    page.goto(app + address)
    check_map()
    page.locator(".emap-influence").press("Enter")
    check_lab()
    page.go_back()
    check_map()
    page.go_forward()
    check_lab()
    page.reload()
    check_lab()
    origin.click()
    check_map()
    page.go_back()
    check_lab()
    back.click()
    expect(page).to_have_url(app + "#map/customer.phone")
    expect(page.locator("[data-em-holder]")).to_have_count(12)


def fits(page):
    layout(page)
    overflow = page.locator("#influence *").evaluate_all(
        """els => els.filter(el => {
            const box = el.getBoundingClientRect();
            return box.width && box.height && (box.left < -1 || box.right > innerWidth + 1 ||
                (el.clientWidth && el.scrollWidth > el.clientWidth + 2));
        }).map(el => [el.tagName, el.id, el.className, el.clientWidth, el.scrollWidth])"""
    )
    assert not overflow, (page.viewport_size, page.url, overflow[:6])
    assert page.locator(".inf-strip i").evaluate_all(
        """els => els.length && els.every(el => {
            const box = el.getBoundingClientRect();
            return box.width >= 2 && box.height >= 8;
        })"""
    ), (page.viewport_size, page.url, "invisible trial marks")


def layouts(page, app, ref, folder):
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        filtered_origin(page, app, ref)
        page.goto("about:blank")
        page.goto(app + PREFIX + DEFAULT)
        current(page, app, ref, DEFAULT)
        action = page.locator("#inf-action")
        narrow = width <= 1110
        assert action.is_visible() == narrow, width
        receipt = page.locator(".inf-receipt")
        board = page.locator(".inf-board")
        if narrow:
            assert receipt.bounding_box()["y"] < board.bounding_box()["y"], width
            expect(action).to_have_accessible_name("核对的功能")
            assert action.evaluate("el => Array.from(el.options, o => o.value)") == list(
                ref.actions
            )
            for key in ref.actions:
                action.select_option(key)
                current(page, app, ref, "payment.order_id~" + key)
            control = page.locator('[data-action="cash_reconcile"]')
            control.click()
            current(page, app, ref, DEFAULT)
            expect(receipt).to_be_focused()
            expect(receipt).to_be_in_viewport()
            control = page.locator('[data-action="order_export"]')
            control.press("Enter")
            current(page, app, ref, "payment.order_id~order_export")
            expect(control).to_be_focused()
        else:
            assert board.bounding_box()["x"] < receipt.bounding_box()["x"], width
        for case in EXAMPLES:
            page.locator(f'[data-example="{case}"]').click()
            current(page, app, ref, case)
            fits(page)
            if folder:
                page.evaluate("window.scrollTo(0, 0)")
                page.screenshot(path=folder / f"influence-{case}-{width}.png", full_page=True)
        for group in ref.groups:
            page.locator("#inf-source").select_option(group)
            current(page, app, ref, ref.first(group))
            fits(page)
        page.locator('[data-bucket="neither"]').click()
        expect(page.locator("#inf-pick")).to_be_focused()
        summary = page.locator(".inf-study summary")
        expect(summary).to_contain_text("220 个单元格到 2,420 次比较")
        summary.press("Enter")
        details = page.locator(".inf-study details[open]")
        expect(details).to_be_visible()
        for text in ("12 次同区换客户", "9 次手机号", "12 次收款账号", "未执行付款", "不能证明"):
            expect(details).to_contain_text(text)
        fits(page)
        assert page.evaluate("window.ACCESS_INFLUENCE") == ref.report


def malformed(ref):
    report, rows = ref.report, ref.report["rows"]
    yield {**report, "schema": "obsolete"}
    yield {**report, "synthetic": False}
    yield {**report, "record": "INFLUENCE_SENTINEL"}
    yield {**report, "rows": rows[:-1]}
    yield {**report, "rows": [rows[1], *rows[1:]]}
    for case, patch in (
        (DEFAULT, {"source": "INFLUENCE_SENTINEL"}),
        (DEFAULT, {"action": "__proto__"}),
        (DEFAULT, {"mode": "unknown"}),
        (DEFAULT, {"trials": 13}),
        (DEFAULT, {"count": -1}),
        (DEFAULT, {"count": 11}),
        (DEFAULT, {"count": 0.5}),
        (DEFAULT, {"same": 1}),
        (DEFAULT, {"path": True}),
        (DEFAULT, {"path": 0}),
        (DEFAULT, {"record": "INFLUENCE_SENTINEL"}),
        ("audit_event.actor_key~audit_view", {"trials": 12}),
        ("phone_prefix~order_lookup", {"trials": 12}),
        ("phone_prefix~phone_plain", {"same": 8}),
        ("bank_prefix~cash_reconcile", {"source": "customer.phone"}),
        ("relink~order_lookup", {"same": 0, "count": 12}),
    ):
        target = ref.rows[case]
        yield {**report, "rows": [{**r, **patch} if r is target else r for r in rows]}


def recovery(page, app, ref):
    case = "phone_prefix~legacy_export"

    def retry():
        alert = page.locator("#work [role=alert]")
        expect(alert).to_be_visible()
        expect(alert).to_contain_text("未能读取字段影响实验")
        expect(page.locator("#influence, .inf-receipt, #inf-source")).to_have_count(0)
        assert "INFLUENCE_SENTINEL" not in page.locator("#work").inner_html()
        expect(page.locator('#work a[href="#map/payment.order_id"]')).to_be_visible()
        page.locator('[data-op="retry-influence"]').press("Enter")
        current(page, app, ref, case)
        expect(alert).to_have_count(0)
        assert page.evaluate("window.ACCESS_INFLUENCE") == ref.report

    for n, data in enumerate(malformed(ref), 1):
        # Replace only the tab's in-memory object. Retrying must load the clean file.
        page.goto(app + "#research")
        page.evaluate("data => { window.ACCESS_INFLUENCE = data; }", data)
        page.goto(app + PREFIX + case)
        retry()
    if app != PAGE:
        page.route("**/" + SNAPSHOT, lambda route: route.abort(), times=1)
        page.goto("about:blank")
        page.goto(app + PREFIX + case)
        retry()
    return n


def verify(browser, app, ref, assets, folder=None):
    page = browser.new_page(
        offline=app == PAGE,
        service_workers="block",
        accept_downloads=False,
        reduced_motion="reduce",
        viewport={"width": 1440, "height": 900},
    )
    page.set_default_timeout(5500)
    base = app.rsplit("/", 1)[0] + "/"
    allowed = {base + name: content for name, content in assets.items()}
    if app != PAGE:
        allowed[base + "api/governance/status"] = None
    checked = {}
    errors = []

    def readonly(route):
        request = route.request
        url = request.url
        if request.method != "GET" or url not in allowed:
            errors.append(("blocked", request.method, request.resource_type))
            route.abort()
            return
        if app == PAGE:
            route.continue_()
            return
        response = route.fetch(max_redirects=0)
        etag = response.headers.get("etag")
        if response.status == 200 and (allowed[url] is None or response.body() == allowed[url]):
            checked[url] = etag
        elif not (
            response.status == 304
            and etag
            and request.headers.get("if-none-match") == etag == checked.get(url)
        ):
            errors.append(("unexpected asset", url, response.status))
            route.abort()
            return
        route.fulfill(response=response)

    def block_socket(socket):
        errors.append("blocked websocket")
        socket.close()

    page.context.route("**/*", readonly)
    page.context.route_web_socket("**/*", block_socket)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("download", lambda _: errors.append("unexpected download"))
    try:
        navigation(page, app, ref)
        maps(page, app, ref)
        deep_links(page, app, ref)
        layouts(page, app, ref, folder)
        count = recovery(page, app, ref)
    finally:
        page.close()
        assert not errors, errors
    print(
        app,
        f"{len(ref.rows)} deep links, 11 projections, 4 examples, {len(ref.fields)} map fields, "
        "original map and source returns, keyboard, history, "
        f"4 categories, 25 inputs × {len(WIDTHS)} widths, {count} malformed snapshots"
        + (" and HTTP failure" if app != PAGE else "")
        + " passed. Local GET only.",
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
    assets = {name: (WEB / name).read_bytes() for name in ASSETS}
    ref = Reference(assets)
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw, server() as base:
        browser = pw.chromium.launch(channel="chrome")
        try:
            verify(browser, PAGE, ref, assets, args.screenshots)
            verify(browser, base + "/governance.html", ref, assets)
            if args.live:
                verify(browser, LIVE + "/governance.html", ref, assets)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
