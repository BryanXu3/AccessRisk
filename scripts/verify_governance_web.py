"""Exercise the synthetic governance console offline and over an isolated local HTTP server."""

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
WEB = ROOT / "web"
PAGE = (WEB / "governance.html").as_uri()
SHELL_ASSETS = (
    "governance.html",
    "governance.css",
    "governance.js",
    "governance-data.js",
    "governance-directory.css",
    "governance-directory.js",
    "enterprise-map.css",
    "enterprise-map.js",
    "least-privilege-data.js",
    "pooled-data.js",
)
SERVE = """
import sys
from pathlib import Path
from accessrisk.replay_server import ReplayServer
with ReplayServer(0, root=Path(sys.argv[1])) as srv:
    print(srv.server_port,flush=True)
    srv.serve_forever()
"""


@contextmanager
def server():
    with TemporaryDirectory(prefix="accessrisk-governance-") as tmp:
        target = Path(tmp)
        (target / "web").mkdir()
        for pattern in (
            "governance*",
            "transition-*.js",
            "joint*.js",
            "schedule.html",
            "enterprise-map*",
            "least-privilege-data.js",
            "pooled-data.js",
            "public-groups-data.js",
            "catalog-changes-data.js",
            "grant-acceptance-data.js",
            "grant-comparison-data.js",
            "field-trials-data.js",
            "row-trials-data.js",
            "case-pairing-data.js",
            "approval-queue-data.js",
            "influence-data.js",
            "shared-review-data.js",
            "purpose-review-data.js",
            "index.html",
        ):
            for asset in WEB.glob(pattern):
                shutil.copyfile(asset, target / "web" / asset.name)
        with subprocess.Popen(
            [sys.executable, "-B", "-c", SERVE, tmp],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as process:
            try:
                port = process.stdout.readline().strip()
                if not port.isdigit():
                    raise RuntimeError(process.stderr.read()[:500])
                yield f"http://127.0.0.1:{port}"
            finally:
                process.terminate()
                process.wait(timeout=12)


def layout(page):
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), page.url
    assert page.evaluate("""()=>[...document.querySelectorAll('dialog[open] input,dialog[open] select,.g-hero, .g-panel, .g-tools, .g-btn, .g-specs, #gov-breakdown')].every(el=>{
      const box=el.getBoundingClientRect();
      return !box.width || (box.left>=-1 && box.right<=innerWidth+1);
    })"""), page.url


def capture(page, directory, name):
    if directory:
        page.screenshot(path=directory / f"{name}.png", full_page=True)


def click(page, action):
    page.locator(f'button[data-op="{action}"]:visible').first.click()


def check_flow(page, live):
    click(page, "flow")
    for key, needle in (
        ("normal", "1 条模拟回执"),
        ("expired", "有效期已结束"),
        ("changed", "旧结论作废"),
        ("shared", "独立复核资格"),
        ("self", "独立复核资格"),
    ):
        page.locator("#gov-scenario").select_option(key)
        box = page.locator("#gov-flow-result")
        expect(box).to_contain_text(needle)
        expect(box).to_contain_text("本机独立重放" if live else "离线示例")
        if key != "normal":
            expect(box).to_contain_text("0 条模拟回执")
        layout(page)
    page.keyboard.press("Escape")
    expect(page.locator("dialog[open]")).to_have_count(0)


def check_examples(page, snapshot, width, shots):
    page.goto(PAGE + "#request/wide")
    for key, case in snapshot["cases"].items():
        report = case["report"]
        page.goto(PAGE + "#" + report["input"]["mode"] + "/" + key)
        expect(page.locator(".g-verdict h2")).to_have_text(report["decision"]["title"])
        expect(page.locator(".g-foot code")).to_have_text(report["evidence"][:12])
        if key in ("overlap", "duplicate"):
            term = page.locator(".g-term")
            expect(term).to_contain_text("6 项，最长 90 天")
            expect(term).to_contain_text("540 项天")
            expect(term).to_contain_text(
                "已有 2 条来源" if key == "overlap" else "从 2 条变为 1 条"
            )
            expect(term.locator("a")).to_have_attribute("href", "#intake/boundary")
            expect(page.locator(".g-verdict [data-op=flow]")).to_have_count(0)
        panel = page.locator(".g-peer")
        if not report["peers"]["size"]:
            expect(panel).to_contain_text("没有其他在职同岗人员")
            expect(panel.locator(".g-peer-scope")).to_have_count(0)
        else:
            for entry in report["peers"]["coverage"]:
                row = panel.locator(f'[data-cohort="{entry["action"]}"]')
                expect(row.locator("td").last).to_have_text(
                    f"{entry['holders']} / {report['peers']['size']}"
                )
        if key == "wide":
            row = panel.locator('[data-cohort="order_export"]')
            expect(row.locator("td")).to_have_text(["6 / 9", "0 / 9"])
            expect(panel.locator("thead th").last).to_have_text("四区")
            panel.locator("summary").focus()
            page.keyboard.press("Enter")
            expect(panel.locator("details dl").first.locator("dd")).to_have_text(
                ["6 人", "0 人", "0 人", "0 人"]
            )
            layout(page)
            if shots:
                panel.screenshot(path=shots / f"{width}-peer-scope.png")
            page.keyboard.press("Enter")
        if key == "seasonal":
            click(page, "rationale")
            expect(page.locator("dialog")).to_contain_text("仅本区对账、付款复核按 365 天")
            page.keyboard.press("Escape")
        layout(page)
        if key in ("wide", "unused", "duplicate"):
            capture(page, shots, f"{width}-{key}")
        if key == "renew":
            click(page, "schedule")
            expect(page.locator(".g-period-summary")).to_contain_text("162 项天")
            expect(page.locator("#g-day-reading")).to_contain_text("原有路径 6 项")
            page.locator("[data-day='4']").click()
            expect(page.locator("#g-day-reading")).to_contain_text("建议补足 6 项")
            page.locator("#g-day").press("ArrowLeft")
            expect(page.locator("#g-day-reading")).to_contain_text("建议补足 0 项")
            page.locator("#g-day").press("End")
            expect(page.locator("#g-day-reading")).to_contain_text("第 30 天")
            layout(page)
            if shots:
                page.locator("dialog").screenshot(path=shots / f"{width}-schedule.png")
            page.keyboard.press("Escape")
    page.goto(PAGE + "#request/wide")
    click(page, "narrow")
    expect(page.locator(".g-update")).to_contain_text("对照结果")
    expect(page.locator("#gov-case")).to_have_value("")
    expect(page.locator(".g-verdict h2")).to_have_text("可提交复核")
    expect(page.locator(".g-verdict-top")).to_contain_text("净新增 6 项")
    check_flow(page, False)
    click(page, "reset")
    expect(page.locator("#gov-case")).to_have_value("wide")
    expect(page.locator(".g-range-title b")).to_have_text("60")
    click(page, "custom")
    expect(page.locator("#g-adjust [type=submit]")).to_be_disabled()
    layout(page)
    page.keyboard.press("Escape")
    page.locator("#gov-case").select_option("bundle")
    expect(page.locator(".g-plan strong")).to_have_text("客户核对、订单只读")
    click(page, "rationale")
    expect(page.locator("dialog")).to_contain_text("3 项超出必需")
    page.keyboard.press("Escape")
    page.goto(PAGE + "#inventory/unused")
    expect(page.locator(".g-duration-label strong")).to_have_text("30 天 → 0 天")
    page.locator(".g-duration summary").click()
    expect(page.locator(".g-duration [data-field]")).to_have_count(6)
    layout(page)
    page.locator(".g-duration summary").click()
    expect(page.locator(".g-use-item").first).to_contain_text("119 天前")
    page.locator('[data-tab="sources"]').click()
    expect(page.locator("#gov-breakdown")).to_contain_text("历史客服组")
    page.locator('[data-tab="difference"]').click()
    page.locator("#gov-set").select_option("outside_before")
    expect(page.locator(".g-capability")).to_have_count(2)
    page.locator(".g-more").last.locator("summary").click()
    page.locator('[data-field="customer.phone"]').click()
    expect(page).to_have_url(PAGE + "#map/customer.phone")
    expect(page.locator("#work")).to_contain_text("字段血缘")
    page.goto(PAGE + "#directory")
    page.fill("#g-find", "E104")
    expect(page.locator(".g-directory-row")).to_have_count(1)
    page.select_option("#g-role", "orders")
    page.locator(".g-directory-row .g-person").click()
    expect(page.locator(".g-paths")).to_have_count(2)
    page.goto(PAGE + "#research")
    expect(page.locator(".g-statline")).to_contain_text("1,202,429")
    expect(page.locator(".g-study").nth(1)).to_contain_text("PostgreSQL")
    layout(page)


def check_transfer_report(page, app):
    """A worker's current office cannot overwrite the areas of their old grants."""
    page.goto(app + "#inventory/transfer")
    expect(page.locator(".g-source .g-person")).to_contain_text("华南")
    for both in (False, True):
        if both:
            click(page, "custom")
            page.locator('#g-options input[value="E108-G2"]').check()
            page.click("#g-adjust [type=submit]")
        areas = ["east", "south"] if both else ["east"]
        expected = "华东、华南" if both else "华东"
        expect(page.locator(".g-source .g-specs strong").nth(1)).to_have_text(expected)
        with page.expect_download() as event:
            click(page, "save")
        payload = json.loads(event.value.path().read_text())
        event.value.delete()
        report = payload["report"]
        assert payload["subject"]["region"] == "south"
        assert report["scope"] == areas and report["input"]["scope"] == "home"
        assert {row["region"] for row in report["sets"]["selected"]} == set(areas)
        assert report["counts"]["selected"] == (21 if both else 15)
        if both:
            assert payload["source"] == "本机复算"
            assert all(
                row["region"] == "east" or row["action"] == "order_lookup"
                for row in report["sets"]["selected"]
            )
    page.route(
        "**/api/governance",
        lambda route: route.fulfill(json=report | {"scope": ["south"]}),
        times=1,
    )
    click(page, "custom")
    page.click("#g-adjust [type=submit]")
    expect(page.locator("#g-adjust .g-message")).to_contain_text("区域与选定来源不一致")
    expect(page.locator(".g-source .g-specs strong").nth(1)).to_have_text("华东、华南")
    page.keyboard.press("Escape")


def check_live(page, base, width, shots):
    app = base + "/governance.html"
    page.goto(base + "/")
    page.wait_for_url(app + "#request/wide")
    expect(page.locator("#gov-connection")).to_have_text("本机复算可用")
    click(page, "custom")
    page.select_option('#g-options [name="scope"]', "south")
    page.fill('#g-options [name="days"]', "30")
    with page.expect_response(base + "/api/governance") as submitted:
        page.click("#g-adjust [type=submit]")
    decision = submitted.value.json()
    assert decision["decision"]["code"] == "realign"
    assert decision["counts"]["missing"] == 6
    assert decision["counts"]["outside_added"] == 15
    expect(page.locator(".g-verdict h2")).to_have_text("申请范围与任务不符")
    expect(page.locator('.g-verdict [data-op="flow"]')).to_have_count(0)
    expect(page.locator(".g-peer thead th").last).to_have_text("华南")
    expect(page.locator('[data-cohort="order_export"] td')).to_have_text(["6 / 9", "0 / 9"])
    expect(page.locator(".g-peer details")).to_have_count(0)
    layout(page)
    capture(page, shots, f"{width}-realign")
    for key, area in (("outside_added", "华南"), ("missing", "华东")):
        page.locator(f'.g-gaps button[data-set="{key}"]').press("Enter")
        expect(page.locator("#gov-set")).to_have_value(key)
        expect(page.locator("#gov-set")).to_be_focused()
        expect(page.locator("#gov-breakdown")).to_contain_text(area)
        layout(page)
    with page.expect_response(base + "/api/governance") as waiting:
        click(page, "narrow")
    assert waiting.value.status == 200
    r = waiting.value.json()
    expect(page.locator(".g-update")).to_contain_text("本机已")
    assert r["counts"]["added"] == 6 and r["counts"]["after"] == 9
    expect(page.locator('.g-peer [data-cohort="order_lookup"] td')).to_have_text("8 / 9")
    expect(page.locator(".g-peer thead th").last).to_have_text("本区 · 华东")
    trial = page.url
    check_flow(page, True)
    page.locator(".g-more summary").first.click()
    page.locator('[data-field="order_masked.phone"]').click()
    expect(page).to_have_url(app + "#map/order_masked.phone")
    page.go_back()
    expect(page).to_have_url(trial)
    expect(page.locator("#gov-case")).to_have_value("")
    expect(page.locator(".g-foot code")).to_have_text(r["evidence"][:12])
    with page.expect_download() as event:
        click(page, "save")
    payload = json.loads(event.value.path().read_text())
    assert payload["synthetic"] is True and payload["report"] == r
    event.value.delete()
    click(page, "custom")
    page.select_option("#g-subject", "E201")
    page.locator('#g-options [value="checker"]').check()
    layout(page)
    capture(page, shots, f"{width}-roles")
    page.click("#g-adjust [type=submit]")
    expect(page.locator(".g-verdict h2")).to_have_text("职责冲突")
    expect(page.locator("#gov-case")).to_have_value("")
    click(page, "rationale")
    expect(page.locator("dialog")).to_contain_text("必须由不同人员")
    page.keyboard.press("Escape")
    page.locator("#gov-case").select_option("wide")
    expect(page).to_have_url(app + "#request/wide")
    expect(page.locator(".g-update")).to_have_count(0)
    expect(page.locator(".g-range-title b")).to_have_text("60")
    page.goto(app + "#inventory/duplicate")
    expect(page.locator(".g-duration h3")).to_contain_text("仍覆盖全部")
    click(page, "custom")
    page.locator('#g-options [value="E104-G2"]').check()
    page.click("#g-adjust [type=submit]")
    expect(page.locator(".g-verdict h2")).to_have_text("保留必要能力")
    expect(page.locator(".g-verdict-top")).to_contain_text("撤后剩余 0 项")
    expect(page.locator(".g-duration h3")).to_contain_text("6 项")
    click(page, "custom")
    page.locator("#g-subject").select_option("E101")
    page.click("#g-adjust [type=submit]")
    expect(page.locator(".g-verdict h2")).to_have_text("原有任务缺口")
    expect(page.locator(".g-duration")).to_contain_text("不撤也有 6 项")
    expect(page.locator(".g-duration-label")).to_have_count(0)
    layout(page)
    click(page, "custom")
    page.select_option("#g-subject", "E201")
    page.click("#g-adjust [type=submit]")
    expect(page.locator(".g-verdict h2")).to_have_text("交接时不可兼任")
    click(page, "schedule")
    expect(page.locator(".g-sequence-warning")).to_contain_text("不能先加后撤")
    expect(page.locator("#g-day-reading")).to_contain_text("建议补足 10 项")
    layout(page)
    page.keyboard.press("Escape")
    page.goto(app + "#request/sensitive")
    check_flow(page, True)
    check_transfer_report(page, app)
    page.goto(app + "#request/wide")
    page.route("**/api/governance", lambda route: route.fulfill(status=503, json={"error": "busy"}))
    click(page, "narrow")
    expect(page.locator("#gov-notice")).to_contain_text("原结果已保留")
    expect(page.locator(".g-range-title b")).to_have_text("60")
    page.unroute("**/api/governance")
    page.route(
        "**/api/governance", lambda route: route.fulfill(json=r | {"directory_revision": "stale"})
    )
    click(page, "narrow")
    expect(page.locator("#gov-connection")).to_contain_text("快照有更新")
    expect(page.locator(".g-range-title b")).to_have_text("60")
    page.unroute("**/api/governance")
    waiting = []
    page.route("**/api/governance", lambda route: waiting.append(route))
    with page.expect_request(base + "/api/governance"):
        click(page, "narrow")
    page.select_option("#gov-case", "audit")
    expect(page.locator(".g-person")).to_contain_text("E302")
    with page.expect_response(base + "/api/governance"):
        waiting[0].fulfill(json=r)
    page.evaluate(
        "()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))"
    )
    expect(page.locator(".g-person")).to_contain_text("E302")
    layout(page)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    shots = parser.parse_args().screenshots
    if shots:
        shots.mkdir(exist_ok=True, parents=True)
    snapshot = json.loads(
        (WEB / "governance-data.js").read_text().split(" = ", 1)[1].removesuffix(";\n")
    )
    with server() as base, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for width in (1440, 1031, 768, 390, 320):
            page = browser.new_page(viewport={"width": width, "height": 895})
            page.set_default_timeout(4700)
            errors = []
            page.on("pageerror", lambda error, errors=errors: errors.append(str(error)))
            page.on(
                "request",
                lambda req, errors=errors: (
                    errors.append(req.url)
                    if not req.url.startswith((base + "/", "file:", "data:"))
                    else None
                ),
            )
            check_examples(page, snapshot, width, shots)
            check_live(page, base, width, shots)
            assert not errors, errors
            page.close()
            print(width, "offline and live checks passed", flush=True)
        browser.close()


if __name__ == "__main__":
    main()
