"""Check the offline or published role split against the audited Odoo observations."""

import argparse
import sys
from pathlib import Path
from urllib.parse import urldefrag, urljoin

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.term_intake import strict_json
from research.role_split.audit import OBSERVED, study

PUBLISHED = "https://bryanxu3.github.io/AccessRisk/"
WIDTHS = (320, 375, 390, 620, 621, 770, 771, 1020, 1021, 1160, 1161, 1366, 1536)
SCRIPTS = {"split.js", "split-data.js", "term.js", "term-evidence.js", "handoff-data.js"}
ASSETS = SCRIPTS | {
    "access-risk.svg",
    "split.html",
    "split.css",
    "queue.html",
    "term.html",
    "term.css",
}
OPERATIONS = {"read": "读取", "write": "修改", "create": "新建", "unlink": "删除"}
GROUPS = {"sales": "个人销售", "narrow": "本人只读"}


def check_view(page, data, path, index):
    fragment = f"#{path}/{index}"
    expect(page.locator("#steps [aria-current=step]")).to_have_attribute("href", fragment)
    expect(page.locator("#paths [aria-current=page]")).to_have_attribute("data-path", path)
    assert page.url.endswith(fragment)
    stage = data["paths"][path][index]
    rows = page.locator("#people li").evaluate_all("""els => els.map(el => {
        const record = document.querySelector('#records [data-person="' + el.dataset.person + '"]');
        const ids = selector => [...el.querySelectorAll(selector + ' i')].map(i => +i.dataset.row);
        const numbers = cls => [...record.querySelectorAll(cls + ' .ids')]
            .flatMap(node => node.textContent.match(/[0-9]+/g).map(Number));
        return {
            staff: el.querySelector('.identity').innerText,
            initial: ids('.before .on'), read: ids('.after .on'), unavailable: ids('.after .off'),
            groups: el.querySelector('.after small').innerText,
            impact: el.querySelector('.effect').innerText,
            account: record.querySelector('.account').textContent,
            denied: record.querySelector('.search').textContent.includes('模型拒绝查询'),
            search_ids: numbers('.search'), read_ids: numbers('.read'),
            acl: record.querySelector('.acl').lastChild.textContent
        };
    })""")
    for row, person, before, sample in zip(
        rows, data["people"], data["stages"]["base"], data["stages"][stage], strict=True
    ):
        tickets = set(person["tickets"]) - {"W142"}  # A dashboard-only ticket.
        assert all(s in row["staff"] for s in (person["id"], person["job"], *tickets))
        assert "W142" not in row["staff"]
        assert person["erp"] in row["account"]
        assert sorted(row["initial"]) == before["read_ids"]
        assert sorted(row["read"]) == row["read_ids"] == sample["read_ids"]
        lost = set(before["read_ids"]) - set(sample["read_ids"])
        assert sorted(row["unavailable"]) == sorted(lost)
        assert row["search_ids"] == sample["search_ids"]
        assert row["denied"] == (sample["search_status"] == "model_denied")
        assert row["groups"] == (
            " + ".join(GROUPS[g] for g in sample["groups"]) or "未加入这两个组"
        )
        assert row["acl"] == ("、".join(OPERATIONS[o] for o in sample["operations"]) or "无")
        impact = "消除超额" if lost else "读取不变"
        if sample["missing"]:
            impact = "缺少必需权限"
        elif sample["extra"]:
            impact = "仍有超额"
        elif sample["optional_dropped"]:
            impact = "收回可选权限"
        assert row["impact"] == impact, (page.url, row)


def check_width(page, width):
    page.set_viewport_size({"width": width, "height": 840})
    issues = page.evaluate("""() => {
        const boxes = [...document.querySelectorAll(
            'html, .bar, .chart, nav, nav a, .row, .reading, .pair > span, .finding, .log, footer'
        )];
        const issues = boxes.filter(el => {
            const box = el.getBoundingClientRect();
            return box.width && (box.left < -1 || box.right > innerWidth + 1 ||
                el.scrollWidth > el.clientWidth + 1);
        }).map(el => el.tagName + '.' + el.className);
        for (const row of document.querySelectorAll('li.row')) {
            const levels = [...row.querySelectorAll('.marks i')].map(el => el.getBoundingClientRect().top);
            if (levels.length !== 8 || Math.max(...levels) - Math.min(...levels) > 1)
                issues.push(row.dataset.person + ': misaligned marks');
        }
        return issues;
    }""")
    assert not issues, (page.url, width, issues)


def navigate(page, url):
    page.goto(url + "#no-such-path/0")
    active = page.locator("#steps [aria-current=step]")
    expect(active).to_have_attribute("href", "#bulk/1")
    page.locator("#compare").press("Enter")
    expect(active).to_have_attribute("href", "#replace/1")
    page.go_back()
    expect(active).to_have_attribute("href", "#bulk/1")
    page.go_forward()
    expect(active).to_have_attribute("href", "#replace/1")
    page.locator("#paths [aria-current=page]").press("ArrowUp")
    expect(active).to_have_attribute("href", "#drop/1")
    expect(page.locator("#paths [data-path=drop]")).to_be_focused()
    active.press("ArrowRight")
    expect(active).to_have_attribute("href", "#drop/2")
    expect(active).to_be_focused()
    active.press("Home")
    expect(active).to_have_attribute("href", "#drop/0")
    active.press("End")
    expect(active).to_have_attribute("href", "#drop/2")
    page.reload()
    expect(active).to_have_attribute("href", "#drop/2")
    page.goto(url + "#replace/2")
    expect(active).to_have_attribute("href", "#bulk/1")


def round_trip(page, url):
    for destination in ("queue.html#T12", "term.html#T12/0"):
        page.locator(f'a[href="{destination}"]').click()
        expect(page).to_have_url(urljoin(url, destination))
        link = page.locator("#role-study a")
        expect(link).to_have_attribute("href", "split.html#bulk/1")
        link.click()
        expect(page).to_have_url(url + "#bulk/1")
        expect(page.locator("#steps [aria-current=step]")).to_have_attribute("href", "#bulk/1")


def verify(browser, root, published):
    data, _ = study(strict_json(OBSERVED))
    allowed = {urljoin(root, name) for name in ASSETS}
    errors = []
    page = browser.new_page(offline=not published, service_workers="block")
    page.set_default_timeout(5000)
    page.set_default_navigation_timeout(30000 if published else 5000)

    def check_request(request):
        if request.method != "GET" or urldefrag(request.url).url not in allowed:
            errors.append(request.url)

    page.on("request", check_request)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    url = urljoin(root, "split.html")
    page.goto(url + "#drop/1")
    expect(page.locator("main")).to_be_visible()
    assert page.evaluate("window.ACCESSRISK_SPLIT") == data, (
        "Viewer differs from the audited capture"
    )
    expect(page.locator("#day")).to_have_text(data["day"])
    expect(page.locator("#records")).to_be_hidden()
    page.locator("#evidence summary").press("Enter")
    expect(page.locator("#records")).to_be_visible()
    for name, steps in data["paths"].items():
        for index in range(len(steps)):
            page.goto(f"{url}#{name}/{index}")
            check_view(page, data, name, index)
            for width in WIDTHS if (name, index) == ("add", 1) else (320, 390, 1366):
                check_width(page, width)
    page.locator("#evidence summary").press("Space")
    expect(page.locator("#records")).to_be_hidden()
    navigate(page, url)
    for width in (1366, 320):
        check_width(page, width)
        round_trip(page, url)
    page.close()
    assert not errors, errors
    count = sum(map(len, data["paths"].values()))
    print(
        f"Role split · {browser.version} · {len(data['stages'])} checkpoints, {count} views, "
        f"{len(WIDTHS)} widths, keyboard, history and both T12 round trips passed"
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--browser", choices=("chrome", "chromium", "webkit"), default="chromium")
    sites = cli.add_mutually_exclusive_group()
    sites.add_argument(
        "--site", type=Path, default=ROOT / "web", help="Folder containing split.html"
    )
    sites.add_argument("--published", action="store_true", help="Check the live GitHub Pages site")
    args = cli.parse_args()
    root = PUBLISHED if args.published else args.site.resolve().as_uri().rstrip("/") + "/"
    with sync_playwright() as pw:
        if args.browser == "webkit":
            browser = pw.webkit.launch()
        else:
            browser = pw.chromium.launch(channel="chrome" if args.browser == "chrome" else None)
        try:
            verify(browser, root, args.published)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
