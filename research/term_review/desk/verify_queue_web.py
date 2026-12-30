"""Check the bundled queue and temporary offline reports, or a public queue.html with --url."""

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, urldefrag, urlsplit

from playwright.sync_api import Error, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from research.term_review.desk.controls import exercise
from research.term_review.desk.run import WEB, reference, render

WIDTHS = (320, 360, 390, 409, 410, 430, 620, 621, 768, 800, 801, 960, 1040, 1041, 1280, 1440)


def page_for(browser, url, errors):
    remote = url.startswith(("https:", "http:"))
    page = browser.new_page(offline=not remote, service_workers="block")
    page.set_default_timeout(5000)
    page.set_default_navigation_timeout(30000)

    def restrict(route):
        req = route.request
        if req.method == "GET" and req.url == url and req.resource_type == "document":
            route.continue_()
        else:
            errors.append(req.url)
            route.abort()

    page.route("**/*", restrict)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("download", lambda _: errors.append("Unexpected download"))
    page.on("popup", lambda _: errors.append("Unexpected popup"))
    page.goto(url)
    expect(page.locator("main")).to_be_visible()
    policy = page.locator('meta[http-equiv="Content-Security-Policy"]').get_attribute("content")
    for token in (
        "default-src 'none'",
        "connect-src 'none'",
        "form-action 'none'",
        "base-uri 'none'",
        "script-src 'sha256-",
        "style-src 'sha256-",
    ):
        assert token in policy, token
    assert "'unsafe-inline'" not in policy and "'unsafe-eval'" not in policy
    expect(page.locator("form, [src], [download], [style], iframe, object")).to_have_count(0)
    if page.locator("#mode").inner_text().startswith("合成案例"):
        icon = quote((WEB.parent / "access-risk.svg").read_text(encoding="utf-8").strip(), safe="")
        expect(page.locator("link")).to_have_count(1)
        expect(page.locator("link[rel=icon]")).to_have_attribute(
            "href", "data:image/svg+xml," + icon
        )
    else:
        expect(page.locator("link")).to_have_count(0)
    return page


def fit(page):
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 820})
        problems = page.evaluate("""() => {
            const bad = [];
            if (document.documentElement.scrollWidth > innerWidth + 1) bad.push('document');
            for (const el of document.querySelectorAll(
                '.bar, .overview, .toolbar, .filters, .person, .intro, .review, .section-title, ' +
                'table, th, td, #steps li, .facts, .facts dl > div, #reason, #waiting'
            )) {
                const box = el.getBoundingClientRect();
                if (box.width && (box.left < -1 || box.right > innerWidth + 1 ||
                    el.scrollWidth > el.clientWidth + 1)) bad.push(el.className || el.id || el.tagName);
            }
            return bad;
        }""")
        assert not problems, (page.url, width, problems)


def print_one(page, selected, another):
    page.emulate_media(media="print")
    for selector in ("aside", "#people", "#more", ".pager", ".method"):
        expect(page.locator(selector)).to_be_hidden()
    text = page.locator("body").inner_text()
    assert selected in text and another not in text
    expect(page.locator("#reason")).to_be_visible()
    expect(page.locator("#evidence-title")).to_be_visible()
    page.emulate_media(media="screen")


def demo(page, url):
    source = json.loads(page.locator("#source").text_content())
    assert source == reference(), "The public queue differs from this checkout"
    expect(page.locator("#mode")).to_have_text("合成案例 · 只读")
    expect(page.locator("#identity")).to_have_text("T06")
    expect(page).to_have_url(url + "#T06")
    expect(page.locator("#people a")).to_have_count(14)
    expect(page.locator("#workload")).to_have_text("6 人需处理")
    expect(page.locator("#coverage")).to_have_text("已核 13 人，1 人待补证 · 超额 7 项，缺失 0 项")
    expect(page.locator("#waiting")).to_have_text("2 人待重审，等待期间超额 5 项")
    expect(page.locator("#reason")).to_contain_text("W63")
    expect(page.locator("#reason")).to_contain_text("缺少华南 · 查看看板")
    expect(page.locator("#extra")).to_have_text("超额 2 项")
    expect(page.locator("#rights tr").nth(0)).to_contain_text("华南 · 本人报价")
    expect(page.locator("#rights tr").nth(1)).to_contain_text("华南 · 待分配报价")
    expect(page.locator("#steps")).not_to_contain_text("退出华南查看团队")
    print_one(page, "T06", "T07")
    fit(page)

    # Exercise shareable deep links, browser history and roving keyboard focus.
    page.locator('a[href="#T07"]').click()
    expect(page.locator("#reason")).to_contain_text("华南个人直授")
    expect(page.locator("#extra")).to_have_text("超额 3 项")
    expect(page.locator("#steps strong")).to_have_text(["公司范围改为华东", "移除华南个人直授"])
    page.go_back()
    expect(page.locator("#identity")).to_have_text("T06")
    page.go_forward()
    expect(page.locator("#identity")).to_have_text("T07")
    active = page.locator("#people [aria-current]")
    active.press("ArrowDown")
    expect(page.locator("#identity")).to_have_text("T05")
    expect(active).to_be_focused()
    expect(page.locator("#steps strong")).to_have_text(["退出华南查看团队"])
    expect(page.locator("#done li")).to_have_text(["公司范围改为华东"])
    active.press("Home")
    expect(page.locator("#identity")).to_have_text("T06")

    for row in source["rows"]:
        key = row["id"]
        page.goto(url + "#" + key)
        expect(page.locator("#identity")).to_have_text(key)
        expect(active).to_contain_text(row["cue"])
        expect(page.locator("#more a")).to_have_attribute("href", f"term.html#{key}/0")
        link = page.locator("#role-study a")
        if key == "T12":
            expect(link).to_have_attribute("href", "split.html#bulk/1")
        else:
            expect(link).to_have_count(0)
        expect(page.locator("#reason")).to_have_text(row["reason"])
        expect(page.locator("#advice")).to_have_text(row["advice"])
        if row["status"] == "hold":
            expect(page.locator("#unknown")).to_be_visible()
            expect(page.locator("table")).to_be_hidden()
            continue
        for field in ("extra", "missing"):
            expect(page.locator("#" + field)).to_contain_text(f"{len(row[field])} 项")
        displayed = page.locator("#rights th").all_text_contents()
        expected = set(row["allowed"] + row["current"])
        assert set(displayed) == {source["catalog"][k] for k in expected}, key

    expect(page.locator("#rights")).to_contain_text("可附带")
    page.select_option("#department", "渠道销售部")
    expect(page.locator("#job option")).to_have_text(["全部岗位", "客户代表", "小组接单员"])
    page.select_option("#job", "客户代表")
    expect(page.locator("#identity")).to_have_text("T12")
    expect(page.locator("#steps li")).to_have_count(0)
    page.select_option("#department", "销售运营部")
    expect(page.locator("#job")).to_have_value("")
    expect(page.locator("#job option")).to_have_text(["全部岗位", "跨区接单员"])
    page.select_option("#status", "renew")
    expect(page.locator(".person")).to_have_count(2)
    page.fill("#query", " w63 ")
    expect(page.locator("#size")).to_have_text("筛选后 1 人")
    expect(page.locator("#identity")).to_have_text("T06")
    page.fill("#query", "unknown")
    expect(page.locator("#detail")).to_be_hidden()
    expect(page.locator("#empty")).to_be_visible()
    page.locator("#clear").click()
    expect(page.locator("#query")).to_be_focused()
    page.select_option("#status", "pending")
    expect(page.locator(".person")).to_have_count(6)
    page.select_option("#status", "hold")
    expect(page.locator("#coverage")).not_to_contain_text("0 项")
    expect(page.locator("#extra")).to_have_text("超额待核")
    expect(page.locator("#missing")).to_have_text("缺失待核")
    fit(page)
    page.locator("#reset").click()
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator("#picker")).to_be_hidden()
    page.locator("#toggle").press("Enter")
    page.locator('a[href="#T03"]').click()
    expect(page.locator("#picker")).to_be_hidden()
    expect(page.locator("#headline")).to_be_focused()
    expect(page.locator("#steps")).to_contain_text("可用权限不变")
    page.locator("#prev").click()
    expect(page.locator("#identity")).to_have_text("T05")
    page.locator("#next").click()
    expect(page.locator("#identity")).to_have_text("T03")
    page.locator("#toggle").click()
    page.locator("#status").press("Escape")
    expect(page.locator("#picker")).to_be_hidden()
    page.close()


def private(browser, errors, directory):
    source = exercise()
    report = directory / "local.html"
    report.write_text(render(source), encoding="utf-8")
    url = report.as_uri()
    page = page_for(browser, url, errors)
    page.on("framenavigated", lambda frame: errors.append(frame.url) if frame.url != url else None)
    expect(page.locator("#mode")).to_have_text("本机报告 · 只读")
    expect(page.locator("a, [href], [action], [name=target]")).to_have_count(0)
    expect(page.locator("#people button")).to_have_count(100)
    expect(page.locator("#coverage")).to_have_text(
        "已核 80 人，20 人待补证 · 超额 100 项，缺失 10 项"
    )
    expect(page.locator("#waiting")).to_contain_text("50 项")
    page.locator("#people [aria-current]").press("End")
    expect(page.locator("#identity")).to_have_text("E_092")
    page.locator("#people [aria-current]").press("Home")
    for query, key in (("s_000", "E_000"), ("g_001", "E_001"), ("E_002", "E_002")):
        page.fill("#query", query)
        expect(page.locator("#identity")).to_have_text(key)
        expect(page.locator("#steps li")).to_have_count(int(key != "E_002"))
        expect(page.locator("#done li")).to_have_count(int(key[-1]))
        if key == "E_000":
            expect(page.locator("#steps strong")).to_have_text(["公司范围改为华东"])
            expect(page.locator("#rights")).to_contain_text("仍超额")
            expect(page.locator("#detail")).not_to_contain_text("退出华南查看团队")
    expect(page.locator("#headline")).to_contain_text("无需重复处理")
    page.fill("#query", "E_003")
    expect(page.locator("#reason")).to_contain_text("缺少本次交接记录")
    expect(page.locator("#tickets")).to_have_text("待核")
    expect(page.locator("#steps")).to_be_empty()
    page.fill("#query", "E_008")
    expect(page.locator("#missing")).to_have_text("缺失 1 项")
    expect(page.locator("#rights tr").first).to_contain_text("华东 · 查看看板")
    expect(page.locator("#rights tr").first).to_contain_text("补齐")
    print_one(page, "E_008", "E_009")
    page.locator("#reset").click()
    fit(page)
    page.set_viewport_size({"width": 320, "height": 700})
    page.locator("#toggle").click()
    page.fill("#query", "e_099")
    page.locator("#people button").click()
    expect(page.locator("#identity")).to_have_text("E_099")
    expect(page.locator("#unknown")).to_be_visible()
    expect(page.locator("a, [href]")).to_have_count(0)
    expect(page).to_have_url(url)
    assert not page.context.cookies()
    assert page.evaluate("localStorage.length + sessionStorage.length") == 0
    page.close()

    # These labels must remain text even if a private ID also exists in the public fixtures.
    data = reference()
    data["demo"] = False
    label = '</script><a href="#leak">local</a><script>window.injected=true</script>'
    data["rows"][5]["department"] = label
    isolated = directory / "isolated.html"
    isolated.write_text(render(data), encoding="utf-8")
    page = page_for(browser, isolated.as_uri(), errors)
    expect(page.locator("#identity")).to_have_text("T06")
    expect(page.locator("#office")).to_have_text(label)
    expect(page.locator("#people")).not_to_contain_text(data["rows"][5]["cue"])
    expect(page.locator("a, [href]")).to_have_count(0)
    assert not page.evaluate("window.injected")
    fit(page)
    page.close()


def public_url(value):
    url = urldefrag(value).url
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
        raise argparse.ArgumentTypeError("Provide a public HTTP(S) URL")
    if not parts.path.endswith("/queue.html"):
        raise argparse.ArgumentTypeError("The URL path must end in /queue.html")
    return url


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    engines = cli.add_mutually_exclusive_group()
    engines.add_argument("--webkit", action="store_true")
    engines.add_argument("--chrome", action="store_true")
    cli.add_argument("--url", type=public_url, help="Check only the hosted demonstration")
    args = cli.parse_args()
    with sync_playwright() as pw:
        if args.webkit:
            browser = pw.webkit.launch()
        else:
            try:
                browser = pw.chromium.launch(channel="chrome" if args.chrome else None)
            except Error as error:
                if args.chrome or "Executable doesn't exist" not in str(error):
                    raise
                browser = pw.chromium.launch(channel="chrome")
        errors = []
        url = args.url or WEB.as_uri()
        demo(page_for(browser, url, errors), url)
        if not args.url:
            with TemporaryDirectory() as directory:
                private(browser, errors, Path(directory).resolve())
        assert not errors, errors
        scope = (
            "hosted demo" if args.url else "offline demo, 100-person private queue and isolation"
        )
        print(f"Queue · {browser.version} · {len(WIDTHS)} widths · {scope} passed")
        browser.close()


if __name__ == "__main__":
    main()
