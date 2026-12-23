"""Run the read-only rehearsal in Chrome using local, synthetic inputs only."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from contextlib import nullcontext
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

if __package__:
    from .verify_governance_web import PAGE, ROOT, server
else:
    from verify_governance_web import PAGE, ROOT, server

EXAMPLES = ROOT / "examples/access-review"
MIB = 1024 * 1024
WIDTHS = (1440, 1280, 1031, 1024, 840, 620, 390, 320)
WRITE_GUARD = """(() => {
  window.writes=[];
  for (const [obj,key] of [[Storage.prototype,"setItem"],[Storage.prototype,"removeItem"],
      [Storage.prototype,"clear"],[URL,"createObjectURL"],[navigator,"sendBeacon"],
      [indexedDB,"open"]]) {
    obj[key]=function(){ window.writes.push(key); throw new Error("Unexpected write"); };
  }
})()"""


def check_write_guard(browser):
    """Probe storage on a separate offline origin served entirely by Playwright."""
    probe = browser.new_page(offline=True, service_workers="block")
    probe.route("**/*", lambda r: r.fulfill(content_type="text/html", body="<!doctype html>"))
    probe.add_init_script(WRITE_GUARD)
    probe.goto("http://127.0.0.1/guard")
    assert probe.evaluate("window.writes") == []
    blocked = probe.evaluate("""() => {
      try { localStorage.setItem("probe", "synthetic"); }
      catch (error) { return error.message === "Unexpected write"; }
      return false;
    }""")
    assert blocked and probe.evaluate("localStorage.getItem('probe')") is None
    assert probe.evaluate("window.writes") == ["setItem"]
    probe.close()


def alternative():
    """Exercise a real second report, including a historical gap and a person without cases."""
    with TemporaryDirectory(prefix="accessrisk-intake-") as directory:
        root = Path(directory)
        source = root / "csv"
        shutil.copytree(EXAMPLES / "csv", source)

        def extend(table, *lines):
            path = source / f"{table}.csv"
            path.write_text(path.read_text().rstrip() + "\n" + "\n".join(lines) + "\n")

        requests = source / "requests.csv"
        requests.write_text(requests.read_text().replace("order_admin,all,180", "orders,home,30"))
        extend(
            "people",
            "P010,D10,J10,west,track,active,510",
            "P011,D10,J11,west,nation,active,240",
            "P012,D10,J12,west,outbound,active,240",
            "P013,D10,J13,south,track,active,240",
            "P014,D10,J14,south,identity,active,240",
            "P015,D10,J15,north,track,active,240",
            "P016,D10,J16,east,identity,active,240",
            "P017,D10,J17,east,track,active,240",
            "P018,D10,J18,east,identity,active,240",
            "P019,D10,J19,east,track,active,240",
        )
        extend(
            "grants",
            "P010,G311,direct,orders,home,-150,-100",
            "P010,G312,group,orders,home,-50,10",
            "P014,G201,direct,orders,home,-19,9",
            "P014,G202,group,contacts,home,-20,15",
            "P015,G010,direct,orders,home,-112,15",
            "P016,G401,direct,board,home,-130,90",
            "P016,G402,group,orders,home,-130,30",
            "P017,G501,direct,orders,home,-130,15",
            "P017,G502,group,orders,home,-120,5",
            "P018,G601,direct,service,home,-160,60",
            "P019,G701,direct,orders,home,-180,90",
        )
        extend(
            "activity",
            "P010,coverage,oms,,,180",
            "P010,success,oms,order_lookup,west,120",
            "P010,denied,oms,order_lookup,west,50",
            "P010,login,oms,,,0",
            "P015,coverage,oms,,,120",
            "P015,success,oms,order_lookup,north,99",
            "P016,coverage,oms,,,180",
            "P016,coverage,bi,,,180",
            "P016,success,oms,order_lookup,east,1",
            "P017,coverage,oms,,,180",
            "P017,success,oms,order_lookup,east,2",
            "P018,coverage,oms,,,180",
            "P018,coverage,crm,,,180",
            "P018,coverage,bi,,,180",
            "P018,success,oms,order_lookup,east,1",
            "P018,success,crm,contact_masked,east,2",
            "P019,coverage,oms,,,200",
        )
        extend(
            "requests",
            "R012,request,P010,orders,home,30,",
            "R013,request,P011,audit,all,7,",
            "R014,request,P012,customer_ops,home,2,",
            "R015,request,P013,legacy,home,5,",
            "R016,request,P014,orders|contacts,home,30,",
            "R017,inventory,P016,,home,0,G401",
            "R018,inventory,P017,,home,0,G501",
            "R019,inventory,P018,,home,0,G601",
            "R020,inventory,P019,,home,0,G701",
        )
        return build(source)


def build(source):
    report = source.parent / "result.json"
    subprocess.run(
        [
            sys.executable,
            "-B",
            "scripts/rehearse_access.py",
            "--input",
            source,
            "--output",
            report,
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    return report.read_bytes()


def revised_schedule():
    with TemporaryDirectory(prefix="accessrisk-dates-") as tmp:
        source = Path(tmp) / "csv"
        shutil.copytree(EXAMPLES / "handover", source)
        # Follow the date exercise. Independently keep reconciliation on a second path.
        grants = source / "grants.csv"
        grants.write_text(
            grants.read_text().replace("orders,east,-90,7", "orders,east,-90,10").rstrip()
            + "\nP104,G002,direct,settle,home,-30,20\n"
        )
        # Renewing an already covered area cannot remedy another area's missing grant.
        requests = source / "requests.csv"
        requests.write_text(requests.read_text().rstrip() + "\nR111,request,P102,audit,east,7,\n")
        return build(source)


def revised_boundary():
    """Follow the exercise that ends both callback grants at the task deadline."""
    with TemporaryDirectory(prefix="accessrisk-boundary-") as tmp:
        source = Path(tmp) / "csv"
        shutil.copytree(EXAMPLES / "boundary", source)
        grants = source / "grants.csv"
        grants.write_text(grants.read_text().replace("callback,home,0,365", "callback,home,0,1"))
        return build(source)


def layout(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    overflow = page.evaluate("""() => [...document.querySelectorAll('.gi-root, .gi-root *')]
      .filter(el => {
        if (!el.clientWidth || el.closest("details:not([open])") && !el.closest("summary")) return false;
        const box=el.getBoundingClientRect();
        return box.left < -1 || box.right > innerWidth+1 || el.scrollWidth > el.clientWidth+1;
      }).map(el => [el.id || el.className || el.tagName, el.clientWidth, el.scrollWidth])""")
    assert not overflow, (page.viewport_size, overflow)
    text = page.inner_text(".gi-root")
    assert all(v not in text for v in ("undefined", "[object Object]", "NaN", "NO_ECHO"))


def choose(page, key):
    if page.locator("#gi-picker").is_visible():
        page.select_option("#gi-picker", key)
    else:
        page.click(f'.gi-item[data-id="{key}"]')
    expect(page.locator(".gi-title small")).to_contain_text(key)


def lens(page, key):
    page.click(f'[data-view="{key}"]')


def check_calendar(page, c, stamp):
    s = c["facts"]["schedule"]
    panel = page.locator(".gi-calendar")
    assert panel.count() == int(bool(s))
    if not s:
        return
    if panel.get_attribute("open") is None:
        panel.locator("summary").first.click()
    h = s["horizon"]
    lines = sorted(s["lines"], key=lambda x: x["offset"])
    assert all(x["offset"] + x["days"] == h for x in lines)
    assert sum(x["days"] * x["count"] for x in lines) == s["staged"]
    costs = [s["immediate"], s["staged"], s["immediate"] - s["staged"]]
    expect(panel.locator(".gi-cost b")).to_have_text(list(map(str, costs)))
    for el, x in zip(panel.locator(".gi-window").all(), lines, strict=True):
        start = stamp + timedelta(days=x["offset"])
        expect(el).to_contain_text(f"{start} 起，至 {stamp + timedelta(days=h)} 前")
        expect(el).to_contain_text(f"{x['count']} 项 × {x['days']} 天")
        width, active = el.locator(".gi-track").evaluate(
            "e=>[e.clientWidth,e.firstChild.clientWidth]"
        )
        assert width > 0 and abs(active - width * x["days"] / h) <= 1
    assert panel.locator(".gi-overlap").count() == int(bool(s["overlap"]))
    assert [day for p in s["periods"] for day in range(p["start"], p["end"])] == list(range(h))
    for el, p in zip(panel.locator(".gi-period").all(), s["periods"], strict=True):
        assert p["held"] + p["supplement"] == c["counts"]["required"]
        expect(el).to_contain_text(f"原有必需 {p['held']} 项　新补必需 {p['supplement']} 项")
        expect(el).to_contain_text(f"允许附带 {p['optional']} 项　新旧重叠 {p['duplicate']} 项")


def check_terms(page, c, stamp):
    before, retained = (c["facts"]["term"][k] for k in ("before", "retained"))
    proof = page.locator(".gi-proof")
    assert proof.count() == int(bool(before["items"]))
    if not before["items"]:
        assert before == retained == {"items": 0, "item_days": 0, "extra_days": 0, "paths": []}
        return
    proof.locator("summary").press("Enter")
    for stats in (before, retained):
        label = f"{stats['items']} 项 · 最长 {stats['extra_days']} 天 · {stats['item_days']} 项天"
        expect(page.locator(".gi-term")).to_contain_text(label)
    grants = {g["id"]: g for g in c["grants"]}
    for el, path in zip(page.locator(".gi-term-path").all(), before["paths"], strict=True):
        ident = path["grant"]
        expiry = stamp + timedelta(days=grants[ident]["end"])
        cutoff = expiry - timedelta(days=path["extra_days"])
        expect(el.locator("b")).to_contain_text(ident)
        expect(el).to_contain_text(
            f"与本单重叠 {path['items']} 项，{cutoff} 至 {expiry} 前，共 {path['extra_days']} 天"
        )
        state = "拟移除" if ident in c["remove"] else "仍有效"
        expect(el.locator(".gi-tag")).to_have_text(state)


def verify_cases(page, report, *, basic=False):
    assert report["schema"] == "access-review/4"
    stamp = date.fromisoformat(report["as_of"])
    assert page.locator(".gi-item").count() == len(report["cases"])
    for c in report["cases"]:
        choose(page, c["id"])
        n = c["counts"]
        expect(page.locator(".gi-title h2")).to_contain_text(c["subject"])
        expect(page.locator(".gi-verdict h3")).to_have_text(c["decision"]["title"])
        if c["mode"] == "inventory":
            regions = {"east": "华东", "south": "华南", "west": "西区", "north": "华北"}
            chosen = "、".join(regions[k] for k in c["selected_areas"])
            expect(page.locator(".gi-proposal b")).to_contain_text(chosen)
        keys = ["before", "selected", "added" if c["mode"] == "request" else "lost", "after"]
        assert page.locator(".gi-number b").all_text_contents() == [str(n[k]) for k in keys]
        assert page.locator(".gi-plan").count() == len(c["facts"]["solution"]["plans"])
        check_calendar(page, c, stamp)
        check_terms(page, c, stamp)
        lens(page, "sources")
        assert page.locator(".gi-grant").count() == len(c["grants"])
        lens(page, "usage")
        assert page.locator(".gi-activity").count() == len(c["activity"])
        if basic and c["id"] == "R005":
            assert c["decision"]["code"] == "check_term"
            expect(page.locator(".gi-term")).to_contain_text("撤前 6 项 · 最长 90 天 · 540 项天")
            expect(page.locator(".gi-term-sum")).to_have_text("6 项 · 最长 60 天 · 360 项天")
        if basic and c["id"] == "R006":
            export = page.locator(".gi-activity").filter(has_text="导出订单明细")
            assert export.locator(".gi-probes b").all_text_contents() == [
                "1 天前",
                "未见记录",
                "1 次",
                "180 / 90 天",
            ]
        if basic and c["id"] == "R007":
            assert "缺少日志" in page.inner_text(".gi-records")
        if c["id"] == "R010":
            assert "400 / 365 天" in page.inner_text(".gi-records")
        if c["id"] == "R012":
            assert "另有 1 次" in page.inner_text(".gi-records")
            assert "未见记录" in page.inner_text(".gi-records")
            assert "2026-12-23" in page.inner_text(".gi-plan")
        if c["id"] in ("R017", "R018", "R019", "R020"):
            prior, shortened, idle, code = {
                "R017": (4, 0, False, "prior_gap"),
                "R018": (6, 6, False, "mixed_gap"),
                "R019": (0, 10, False, "keep"),
                "R020": (0, 6, True, "dormant"),
            }[c["id"]]
            change = c["facts"]["removal"]
            assert c["decision"]["code"] == code
            assert (change["prior_missing"], change["shortened"], change["all_idle"]) == (
                prior,
                shortened,
                idle,
            )
            gap = page.locator(".gi-gap")
            expect(gap).to_contain_text(f"撤前已有 {prior} 项")
            expect(gap).to_contain_text(f"缩短 {shortened} 项")
            if c["id"] == "R018":
                assert (n["lost"], n["missing_now"], n["expiring"]) == (0, 0, 6)
                expect(gap).to_contain_text("15 天 → 5 天")
                page.click(".gi-interval summary")
                expect(gap).to_contain_text("订单号")
            if c["id"] == "R019":
                assert c["facts"]["dormant"] and not idle
                expect(gap).to_contain_text("未全部达到")
        lens(page, "scope")
        assert page.locator("#gi-set option").count() == len(n)
        for key in ("outside_after", "requested", "missing", "residual"):
            page.select_option("#gi-set", key)
            assert page.locator(".gi-permission").count() == len(c["sets"][key])
            assert page.locator(".gi-columns li").count() == n[key]
        layout(page)


def browse(page, sample, mode, shots):
    expect(page.locator(".gi-origin")).to_contain_text("预置样本")
    verify_cases(page, sample, basic=True)
    choose(page, "R001")
    page.focus('.gi-item[data-id="R001"]')
    page.keyboard.press("ArrowDown")
    expect(page.locator(".gi-title small")).to_contain_text("R002")
    page.focus(".gi-jump")
    page.keyboard.press("Enter")
    expect(page.locator(".gi-title small")).to_contain_text("R001")
    page.focus('[data-view="scope"]')
    page.keyboard.press("ArrowRight")
    expect(page.locator('[data-view="sources"]')).to_be_focused()
    page.keyboard.press("End")
    expect(page.locator('[data-view="usage"]')).to_be_focused()
    page.fill("#gi-find", "p002")
    expect(page.locator(".gi-index")).to_have_text("2 / 11")
    page.fill("#gi-find", "G020")
    expect(page.locator(".gi-title small")).to_contain_text("R005")
    page.fill("#gi-find", "导出订单明细")
    expect(page.locator(".gi-index")).to_have_text("4 / 11")
    page.fill("#gi-find", "zzzz")
    expect(page.locator(".gi-empty")).to_be_visible()
    page.click('[data-gi="clear"]')
    page.select_option("#gi-mode", "inventory")
    expect(page.locator(".gi-index")).to_have_text("6 / 11")
    page.select_option("#gi-mode", "")
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 980})
        choose(page, "R001")
        expect(page.locator("#gi-set")).to_have_value("outside_added")
        page.locator(".gi-permission summary").first.click()
        layout(page)
        if shots and width in (1440, 390, 320):
            shots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=shots / f"intake-{mode}-{width}.png", full_page=True)
        page.click(".gi-guide summary")
        page.click(".gi-meta summary")
        assert "scripts/rehearse_access.py" in page.inner_text(".gi-guide")
        assert sample["input_sha256"] in page.inner_text(".gi-meta")
        choose(page, "R006")
        layout(page)
        choose(page, "R008")
        assert "发起付款与复核付款" in page.inner_text(".gi-verdict")
        layout(page)
        page.click(".gi-meta summary")
        page.click(".gi-guide summary")


def upload(raw):
    return {"name": "NO_ECHO.json", "mimeType": "application/json", "buffer": raw}


def tamper(sample, path, value):
    item = deepcopy(sample)
    keys = path.split(".")
    location = item
    for part in keys[:-1]:
        location = location[int(part) if part.isdecimal() else part]
    last = keys[-1]
    key = int(last) if last.isdecimal() else last
    assert key not in location or location[key] != value or type(location[key]) is not type(value)
    location[key] = value
    return json.dumps(item, ensure_ascii=False).encode()


def corrupted(sample, raw):
    for path, value in (
        ("synthetic", False),
        ("read_only", 1),
        ("schema", "access-review/1"),
        ("cases.4.facts.term.before.item_days", 900),
        ("cases.4.facts.term.before.paths.0.extra_days", 60),
        ("cases.4.facts.term.retained.extra_days", 90),
        ("cases.10.selected_areas", ["south"]),
        ("cases.0.selected_areas", ["east", "south", "south"]),
        ("cases.0.facts.schedule.immediate", 181),
        ("cases.0.facts.schedule.staged", True),
        ("cases.0.facts.schedule.lines.0.offset", 1),
        ("cases.0.facts.schedule.periods.0.supplement", 7),
        ("cases.0.facts.schedule.split", 0),
        ("cases.7.facts.schedule", {}),
        ("policy_revision", "0" * 64),
        ("catalog_sha256", "f" * 64),
        ("input_sha256", "not-a-hash"),
        ("as_of", "2027-01-01"),
        ("totals.cases", 0),
        ("totals.grants", 10),
        ("totals.request", 0),
        ("totals.unlinked", 1),
        ("totals.login", 0),
        ("totals.coverage", 0),
        ("totals.denied", 2),
        ("totals.people", False),
        ("decisions.narrow", 1),
        ("decisions.extra", 0),
        ("cases.0.subject", "P000"),
        ("cases.1.id", "R001"),
        ("cases.0.scope", "other"),
        ("cases.0.roles", ["orders", "orders"]),
        ("cases.0.days", True),
        ("cases.0.remove", ["G001"]),
        ("cases.1.department", "D20"),
        ("cases.0.facts.too_long", False),
        ("cases.0.facts.solution.plans.0.start", "2030-01-01"),
        ("cases.0.facts.solution.plans.0.roles", ["order_admin"]),
        ("cases.2.facts.solution.plans.0.extra", 1),
        ("cases.7.facts.conflicts", []),
        ("cases.0.facts.removal", {}),
        ("cases.4.facts.removal.prior_missing", 1),
        ("cases.5.facts.removal.shortened", 0),
        ("cases.5.facts.removal.intervals.0.before", 29),
        ("cases.5.facts.removal.intervals.0.after", 1),
        ("cases.5.facts.removal.intervals.0.fields", []),
        ("cases.5.facts.removal.all_idle", True),
        ("cases.0.counts.outside_after", 52),
        ("cases.0.sets.added.0.fields.0", "customer.phone"),
        ("cases.4.grants.0.active", False),
        ("cases.4.grants.0.via", "supervisor"),
        ("cases.4.remove", ["G999"]),
        ("cases.4.grants.0.end", 0),
        ("cases.5.activity.0.usage", "used"),
        ("cases.5.activity.0.sources", ["G002"]),
        ("cases.5.activity.0.last_login_days", 5),
        ("cases.5.activity.0.denied", 99),
        ("cases.5.activity.1.last_success_days", 180),
        ("cases.9.activity.1.threshold", 90),
        ("cases.0.decision.detail", '<img src="/NO_ECHO" onerror="window.__reflected=1">'),
        ("cases.0.decision.code", "ready"),
        ("cases.0.sets.added.0.secret", "NO_ECHO"),
        ("__proto__", {"NO_ECHO": True}),
        ("constructor", {}),
    ):
        yield path, tamper(sample, path, value)
    yield "empty", b""
    yield "oversize", raw.ljust(MIB, b" ")
    yield "truncated", raw[:-3]
    yield "utf8", b"\xff"
    yield "duplicate", b'{"schema":0,' + raw[1:]
    yield "escaped duplicate", rb'{"\u0073chema":0,' + raw[1:]
    yield "nested duplicate", raw.replace(b'"required":6', b'"required":7,"required":6', 1)
    yield "number type", raw.replace(b'"required":6', b'"required":6e0', 1)
    yield "nesting", b"[" * 10000 + b"]" * 10000


def imports(page, raw, other):
    load = page.locator('[data-gi="load"]')
    # Register before focusing so Chrome can enable chooser interception before Enter.
    with page.expect_file_chooser() as opening:
        load.focus()
        expect(load).to_be_focused()
        page.keyboard.press("Enter")
    chooser = opening.value
    assert chooser.element.get_attribute("id") == "gi-file"
    chooser.set_files(upload(other))
    expect(page.locator(".gi-origin.local")).to_be_visible()
    expect(page.locator(".gi-verdict h3")).to_have_text("可提交复核")
    assert page.input_value("#gi-file") == ""
    assert "未签名" in page.inner_text(".gi-notice")
    layout(page)
    verify_cases(page, json.loads(other), basic=True)
    page.click('[data-gi="reset"]')
    expect(page.locator(".gi-origin")).to_contain_text("预置样本")
    for version in (2, 3):
        legacy = json.loads(raw)
        legacy["schema"] = f"access-review/{version}"
        for case in legacy["cases"]:
            del case["facts"]["term"], case["facts"]["fill_conflict"]
            if version == 2:
                del case["selected_areas"]
        page.set_input_files("#gi-file", upload(json.dumps(legacy, ensure_ascii=False).encode()))
        expect(page.locator(".gi-error")).to_contain_text(
            "同版脚本从四张表重新生成 access-review/4"
        )
        expect(page.locator(".gi-origin")).to_contain_text("预置样本")
        expect(page.locator(".gi-origin.local")).to_have_count(0)
    page.set_input_files("#gi-file", upload(raw.ljust(MIB - 1, b" ")))
    expect(page.locator(".gi-origin.local")).to_be_visible()
    expect(page.locator(".gi-error")).to_be_hidden()
    choose(page, "R011")
    expect(page.locator(".gi-proposal b")).to_contain_text("华东")
    expect(page.locator(".gi-proposal b")).not_to_contain_text("华南")
    expect(page.locator(".gi-proposal p")).to_contain_text("华南")
    bad = 2
    for label, case in corrupted(json.loads(raw), raw):
        page.set_input_files("#gi-file", upload(case))
        error = page.locator(".gi-error")
        expect(error, label).to_be_visible()
        if label == "schema":
            expect(error).to_contain_text("同版脚本从四张表重新生成 access-review/4")
        if label == "cases.0.decision.detail":
            expect(error).to_contain_text("决定说明与本页版本不一致")
        expect(page.locator(".gi-origin")).to_contain_text("预置样本")
        assert "NO_ECHO" not in page.inner_text(".gi-root")
        assert page.locator(".gi-root img").count() == 0
        assert not page.evaluate("window.__reflected || ({}).NO_ECHO")
        bad += 1
    page.set_input_files("#gi-file", upload(other))
    expect(page.locator(".gi-origin.local")).to_be_visible()
    expect(page.locator(".gi-error")).to_be_hidden()
    return bad


def delay_next_import(page, raw):
    page.evaluate("""() => {
      const read=FileReader.prototype.readAsArrayBuffer;
      FileReader.prototype.readAsArrayBuffer=function(file) {
        FileReader.prototype.readAsArrayBuffer=read;
        window.releaseRead = () => new Promise(done=>{
          this.addEventListener('loadend',done,{once:true});
          read.call(this,file);
        });
      };
    }""")
    page.set_input_files("#gi-file", upload(raw))
    expect(page.locator('.gi-body[aria-busy="true"]')).to_be_visible()


def check_races(page, raw, other):
    delay_next_import(page, other)
    page.set_input_files("#gi-file", upload(raw))
    expect(page.locator(".gi-index")).to_have_text("11 / 11")
    page.evaluate("window.releaseRead()")
    expect(page.locator(".gi-index")).to_have_text("11 / 11")
    expect(page.locator(".gi-origin.local")).to_be_visible()
    delay_next_import(page, other)
    page.click('[data-gi="reset"]')
    page.evaluate("window.releaseRead()")
    expect(page.locator(".gi-origin")).to_contain_text("预置样本")
    delay_next_import(page, other)
    page.locator('[data-page="request"]').click()
    expect(page.locator(".g-verdict h2")).to_have_text("建议缩小申请")
    page.locator('[data-page="intake"]').click()
    expect(page.locator(".gi-index")).to_have_text("11 / 11")
    page.evaluate("window.releaseRead()")
    expect(page.locator(".gi-origin")).to_contain_text("预置样本")
    page.set_input_files("#gi-file", upload(other))
    expect(page.locator(".gi-origin.local")).to_be_visible()
    page.click(".gi-footer a")
    expect(page.locator(".g-verdict h2")).to_have_text("建议缩小申请")
    page.go_back()
    expect(page.locator(".gi-origin")).to_contain_text("预置样本")
    assert page.input_value("#gi-find") == ""
    layout(page)


def handovers(page, sample, changed, mode, shots):
    delay_next_import(page, changed)
    page.locator('.gi-samples [href="#intake/handover"]').press("Enter")
    expect(page.locator(".gi-origin")).to_contain_text("分期与交接")
    page.evaluate("window.releaseRead()")
    assert page.url.endswith("#intake/handover")
    expect(page.locator(".gi-index")).to_have_text("10 / 10")
    page.fill("#gi-find", "华北")
    expect(page.locator(".gi-index")).to_have_text("3 / 10")
    page.fill("#gi-find", "")
    verify_cases(page, sample)
    assert [c["decision"]["code"] for c in sample["cases"]] == [
        "stage",
        "narrow",
        "ready",
        "stage",
        "handover",
        "sod",
        "prior_gap",
        "mixed_gap",
        "missing",
        "renew",
    ]
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 980})
        for key, amounts in [
            ("R101", [300, 258, 42]),
            ("R102", [28, 28, 0]),
            ("R104", [112, 60, 52]),
            ("R105", [70, 70, 0]),
        ]:
            choose(page, key)
            page.locator(".gi-goto").press("Enter")
            expect(page.locator(".gi-calendar>summary")).to_be_focused()
            expect(page.locator(".gi-cost b")).to_have_text(list(map(str, amounts)))
            if key == "R102":
                expect(page.locator(".gi-plan").first).to_contain_text("原申请 16 项")
                expect(page.locator(".gi-plan").first).to_contain_text("华北补开 4 项")
            if key == "R104":
                expect(page.locator(".gi-calendar")).to_contain_text("华东已有全期覆盖")
            if key == "R105":
                expect(page.locator(".gi-overlap")).to_contain_text("华东")
            page.locator(".gi-periods summary").press("Enter")
            layout(page)
            if shots and width in (1440, 390, 320) and key in ("R101", "R105"):
                page.evaluate("window.scrollTo(0,0)")
                page.screenshot(path=shots / f"handover-{mode}-{key}-{width}.png", full_page=True)
    page.click(".gi-guide summary")
    expect(page.locator(".gi-guide")).to_contain_text("examples/access-review/handover")
    layout(page)
    page.set_input_files("#gi-file", upload(changed))
    expect(page.locator(".gi-origin.local")).to_be_visible()
    expect(page.locator(".gi-cost b")).to_have_text(["300", "240", "60"])
    choose(page, "R105")
    expect(page.locator(".gi-gap")).to_contain_text("缩短 0 项")
    expect(page.locator(".gi-verdict h3")).to_have_text("交接时不可兼任")
    choose(page, "R111")
    expect(page.locator(".gi-verdict h3")).to_have_text("申请未覆盖任务")
    expect(page.locator(".gi-window")).to_contain_text("华北")
    for item, key, value in [(0, "split", False), (3, "lines", []), (4, "overlap", [])]:
        damaged = deepcopy(sample)
        damaged["cases"][item]["facts"]["schedule"][key] = value
        page.set_input_files("#gi-file", upload(json.dumps(damaged).encode()))
        expect(page.locator(".gi-error")).to_contain_text("与本页规则不符")
        expect(page.locator(".gi-index")).to_have_text("10 / 10")
    page.click('.gi-samples [href="#intake"]')
    expect(page.locator(".gi-index")).to_have_text("11 / 11")
    page.go_back()
    expect(page.locator(".gi-index")).to_have_text("10 / 10")
    page.go_forward()
    expect(page.locator(".gi-index")).to_have_text("11 / 11")


def boundary_cases(page, sample, revised, mode, shots):
    first = page.locator('.gi-samples [href="#intake"]')
    second = page.locator('.gi-samples [href="#intake/handover"]')
    third = page.locator('.gi-samples [href="#intake/boundary"]')
    delay_next_import(page, revised)
    third.press("Enter")
    expect(third).to_have_attribute("aria-current", "page")
    page.evaluate("window.releaseRead()")
    assert page.url.endswith("#intake/boundary")
    expect(page.locator(".gi-origin")).to_have_text("角色与期限 · 预置样本")
    expect(page.locator(".gi-index")).to_have_text("8 / 8")
    expect(page.locator(".gi-title small")).to_contain_text("R005")
    assert [c["decision"]["code"] for c in sample["cases"]] == [
        "substitute",
        "sod",
        "sensitive",
        "mixed_gap",
        "check_term",
        "redundant",
        "check_term",
        "excess",
    ]
    verify_cases(page, sample)
    page.fill("#gi-find", "check_term")
    expect(page.locator(".gi-index")).to_have_text("2 / 8")
    expect(page.locator(".gi-choices")).to_have_count(0)
    expect(page.locator(".gi-term-sum")).to_have_text("6 项 · 最长 364 天 · 2184 项天")
    page.fill("#gi-find", "")
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 980})
        choose(page, "R005")
        expect(page.locator(".gi-term h3")).to_contain_text("1 天任务的 6 项必需权限")
        expect(page.locator(".gi-days strong")).to_have_text(["364 天", "0 天"])
        expect(page.locator(".gi-guidance")).to_contain_text("若 G002 没有其他批准依据")
        expect(page.locator(".gi-option span")).to_have_text(["留组授权 G002", "留直接授权 G001"])
        proof = page.locator(".gi-proof")
        proof.locator("summary").press("Enter")
        expect(proof).to_contain_text("2026-12-14 至 2027-12-13 前，共 364 天")
        expect(proof).to_contain_text("成功操作不能代替批准记录")
        expect(page.locator(".gi-term-path .gi-tag")).to_have_text("仍有效")
        layout(page)
        if shots and width in (1440, 390, 320):
            page.evaluate("window.scrollTo(0,0)")
            page.screenshot(path=shots / f"boundary-{mode}-R005-{width}.png", full_page=True)
        short = page.locator('.gi-option[data-id="R005"]')
        long = page.locator('.gi-option[data-id="R006"]')
        short.focus()
        page.keyboard.press("Tab")
        expect(long).to_be_focused()
        page.keyboard.press("Enter")
        expect(long).to_be_focused()
        expect(long).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#gi-picker")).to_have_value("R006")
        expect(page.locator(".gi-verdict h3")).to_have_text("可合并重复路径")
        expect(proof.locator("summary")).to_contain_text("试撤后 0 项 · 最长 0 天 · 0 项天")
        proof.locator("summary").press("Space")
        expect(page.locator(".gi-term-path .gi-tag")).to_have_text("拟移除")
        layout(page)
        short.press("Space")
        expect(short).to_be_focused()
        expect(page.locator(".gi-verdict h3")).to_have_text("核对任务结束后的授权")
        choose(page, "R001")
        expect(page.locator(".gi-fill")).to_contain_text("华东的发起付款与复核付款会冲突")
        expect(page.locator(".gi-swap")).to_contain_text("付款经办 → 付款复核")
        expect(page.locator(".gi-plan b")).to_have_text("付款复核")
        layout(page)
        choose(page, "R002")
        expect(page.locator(".gi-verdict")).to_contain_text("冲突区域")
        expect(page.locator(".gi-fill, .gi-swap, .gi-plan")).to_have_count(0)
        choose(page, "R004")
        expect(page.locator(".gi-prior")).to_contain_text("华东 · 复核付款 4 项")
        expect(page.locator(".gi-gap")).to_contain_text("两个数字不能直接相加")
        expect(page.locator(".gi-interval")).to_contain_text("查看资金对账 · 6 项")
        expect(page.locator(".gi-interval b")).to_have_text("45 天 → 0 天")
        page.locator(".gi-interval summary").press("Enter")
        layout(page)
        choose(page, "R008")
        expect(page.locator(".gi-term")).to_contain_text("新申请的 365 天单独核对")
        expect(page.locator(".gi-verdict h3")).to_have_text("拒绝扩大权限")
        layout(page)
    page.locator(".gi-guide summary").press("Enter")
    expect(page.locator(".gi-guide")).to_contain_text("examples/access-review/boundary")
    expect(page.locator(".gi-guide")).to_contain_text("P003,G002,group,callback,home,0,1")
    layout(page)
    page.set_input_files("#gi-file", upload(revised))
    expect(page.locator(".gi-origin.local")).to_be_visible()
    for key in ("R005", "R006"):
        choose(page, key)
        expect(page.locator(".gi-verdict h3")).to_have_text("可合并重复路径")
        expect(page.locator(".gi-days strong")).to_have_text(["0 天", "0 天"])
        expect(page.locator(".gi-guidance")).to_contain_text("同时到期")
        expect(page.locator(".gi-proof")).to_have_count(0)
        layout(page)
    choose(page, "R007")
    expect(page.locator(".gi-verdict h3")).to_have_text("现有权限已足够")
    expect(page.locator(".gi-term")).to_have_count(0)
    choose(page, "R008")
    expect(page.locator(".gi-verdict h3")).to_have_text("拒绝扩大权限")
    page.locator('[data-gi="reset"]').press("Enter")
    expect(page.locator(".gi-days strong")).to_have_text(["364 天", "0 天"])
    bad = 0
    for path, value in (
        ("0.facts.fill_conflict", []),
        ("0.facts.fill_conflict.0.2", "south"),
        ("1.facts.fill_conflict", [["pay_submit", "pay_approve", "east"]]),
        ("3.facts.fill_conflict", [["pay_submit", "pay_approve", "east"]]),
        ("3.decision.code", "seasonal"),
        ("4.facts.term.before.items", 5),
        ("4.facts.term.retained.extra_days", 365),
        ("4.facts.term.retained.item_days", 2190),
        ("4.facts.term.retained.paths.0.items", 5),
        ("4.facts.term.retained.paths.0.grant", "G001"),
        ("4.facts.term.retained.paths.0.extra_days", 365),
        ("4.decision.code", "redundant"),
        ("5.facts.term.retained", sample["cases"][4]["facts"]["term"]["retained"]),
        ("6.facts.term.retained.paths", []),
        ("6.decision.code", "covered"),
        ("7.decision.code", "check_term"),
    ):
        page.set_input_files("#gi-file", upload(tamper(sample, "cases." + path, value)))
        expect(page.locator(".gi-error"), path).to_contain_text("与本页规则不符")
        expect(page.locator(".gi-origin")).to_have_text("角色与期限 · 预置样本")
        expect(page.locator(".gi-title small")).to_contain_text("R005")
        bad += 1
    second.press("Enter")
    expect(page.locator(".gi-index")).to_have_text("10 / 10")
    third.press("Enter")
    expect(page.locator(".gi-index")).to_have_text("8 / 8")
    first.press("Enter")
    expect(page.locator(".gi-index")).to_have_text("11 / 11")
    page.set_input_files("#gi-file", upload(json.dumps(sample, ensure_ascii=False).encode()))
    expect(page.locator(".gi-origin.local")).to_be_visible()
    verify_cases(page, sample)
    page.go_back()
    expect(page.locator(".gi-title small")).to_contain_text("R005")
    expect(page.locator(".gi-origin")).to_have_text("角色与期限 · 预置样本")
    page.go_forward()
    expect(page.locator(".gi-index")).to_have_text("11 / 11")
    return bad


def verify(browser, origin, shots, raw, other, staged, changed, edge, revised):
    remote = origin is not None
    mode = "http" if remote else "file"
    page = browser.new_page(
        viewport={"width": 1440, "height": 980},
        offline=not remote,
        reduced_motion="reduce",
        service_workers="block",
    )
    page.set_default_timeout(6000)
    attempts, errors, assets = [], [], {}
    page.on("request", lambda r: attempts.append((r.url, r.method)))
    page.on("response", lambda r: assets.update({r.url: r.status}))
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("download", lambda _: errors.append("Unexpected download"))
    page.on("websocket", lambda _: errors.append("Unexpected socket"))
    page.on("popup", lambda _: errors.append("Unexpected popup"))
    page.add_init_script(WRITE_GUARD)
    if remote:
        page.route(
            "**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort()
        )
    url = origin + "/governance.html" if remote else PAGE
    page.goto(url + "#intake/boundary")
    expect(page.locator(".gi-title small")).to_contain_text("R005")
    expect(page.locator(".gi-index")).to_have_text("8 / 8")
    page.goto(url + ("#intake/handover" if remote else "#intake"))
    if remote:
        expect(page.locator(".gi-index")).to_have_text("10 / 10")
        page.click('.gi-samples [href="#intake"]')
        expect(page.locator(".gi-index")).to_have_text("11 / 11")
    expect(page.locator(".gi-index")).to_have_text("11 / 11")
    page.wait_for_load_state("networkidle")
    assert page.evaluate("window.writes") == []
    if remote:
        for name in ("governance-intake.js", "governance-intake.css", "governance-intake-data.js"):
            assert assets.get(origin + "/" + name) == 200, (name, assets)
    # The shell loads its local service status before any file is read.
    before = len(attempts)
    browse(page, json.loads(raw), mode, shots)
    handovers(page, staged, changed, mode, shots)
    bad = boundary_cases(page, edge, revised, mode, shots)
    bad += imports(page, raw, other)
    check_races(page, raw, other)
    assert page.url.endswith("#intake")
    assert page.evaluate("window.writes") == []
    assert not attempts[before:], attempts[before:]
    assert all(
        u.startswith(origin + "/" if remote else "file:") and m == "GET" for u, m in attempts
    )
    assert not errors, errors
    page.close()
    print(
        f"{mode}: 11 + 10 + 8 bundled cases, 20 + 11 + 8 + 8 local cases, "
        f"{bad + 3} refusals, 8 widths, no import requests."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    options = parser.parse_args()
    raw = (EXAMPLES / "report.json").read_bytes()
    other = alternative()
    staged = json.loads((EXAMPLES / "handover.json").read_bytes())
    changed = revised_schedule()
    edge = json.loads((EXAMPLES / "boundary.json").read_bytes())
    revised = revised_boundary()
    lines = (ROOT / "web/governance-intake-data.js").read_text().splitlines()
    for line, (name, record) in zip(
        lines,
        [
            ("ACCESS_REHEARSAL", json.loads(raw)),
            ("ACCESS_HANDOVERS", staged),
            ("ACCESS_BOUNDARIES", edge),
        ],
        strict=True,
    ):
        assert json.loads(line.removeprefix("window." + name + " = ").removesuffix(";")) == record
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        check_write_guard(browser)
        for local in (True, False):
            with nullcontext() if local else server() as origin:
                verify(
                    browser, origin, options.screenshots, raw, other, staged, changed, edge, revised
                )
        browser.close()


if __name__ == "__main__":
    main()
