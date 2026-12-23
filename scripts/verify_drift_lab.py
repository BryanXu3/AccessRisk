"""Exercise the offline V3 scenario cards and clock-sensitivity grid in local Chrome."""

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PAGE = (ROOT / "web/drift-lab.html").as_uri()
VERDICTS = {
    "alignment_unknown": "证据不足",
    "aligned_access": "授权一致",
    "permission_drift": "权限漂移",
}
GRID_LABELS = {
    "alignment_unknown": "未知",
    "aligned_access": "一致",
    "permission_drift": "漂移",
}
STATES = {
    "unknown": "未知",
    "allowed": "允许",
    "no_path": "未发现有效路径",
    "read": "已证实读取",
}


def assert_layout(page):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert page.evaluate(
        """() => {
            const grid = document.querySelector("#clock-grid").getBoundingClientRect();
            return grid.left >= 0 && grid.right <= window.innerWidth;
        }"""
    )


def check_scenarios(page, scenarios):
    assert len(scenarios) == page.locator("#scenarios a").count() == 6
    for scenario in scenarios:
        href = "#" + scenario["id"]
        active = page.locator(f'#scenarios a[href="{href}"]')
        active.click()
        expect(active).to_have_attribute("aria-current", "true")
        expect(page.locator("#scenario-title")).to_have_text(scenario["title"])
        expect(page.locator("#origin")).to_have_text(scenario["origin"])
        expect(page.locator("#revisions .result code")).to_have_text(
            [row["classification"] for row in scenario["revisions"]]
        )
        if scenario["id"] == "native":
            expect(page.locator("#compare-control")).to_be_hidden()
        else:
            expect(page.locator(".baseline")).to_have_count(2)
            page.locator("#compare").uncheck()
            expect(page.locator(".baseline")).to_have_count(0)
            page.locator("#compare").check()
            expect(page.locator(".baseline")).to_have_count(2)
        assert_layout(page)


def check_grid_result(page, row):
    grid = page.locator("#clock-grid")
    offset, band = row["offset_ms"], row["band_ms"]
    delta = abs(offset)
    relation = "=" if delta == band else "<" if delta < band else ">"
    selected = grid.locator('button[aria-pressed="true"]')
    expect(selected).to_have_count(1)
    expect(selected).to_have_attribute(
        "aria-label", f"撤权偏移 {offset}，容差 {band}，{GRID_LABELS[row['final']]}"
    )
    output = page.locator("#grid-output")
    expect(output.locator("strong")).to_have_text(f"相距 {delta} ms {relation} 容差 {band} ms")
    expect(output.locator("p").first).to_have_text(
        f"IAM · {STATES[row['iam']]} / 数据库 · {STATES[row['outcome']]} / "
        f"{VERDICTS[row['first']]} → {VERDICTS[row['final']]}"
    )
    expect(output.locator("p").last).to_have_text(row["reason"])


def check_grid(page, sensitivity):
    assert len(sensitivity) == 84
    grid = page.locator("#clock-grid")
    toggle = page.locator("#receipt-toggle")
    for receipt in (True, False):
        toggle.set_checked(receipt)
        rows = [row for row in sensitivity if row["receipt"] is receipt]
        buttons = grid.locator("button")
        assert len(rows) == buttons.count() == 42
        assert len({(row["offset_ms"], row["band_ms"]) for row in rows}) == 42
        counts = Counter(row["final"] for row in rows)
        expected_counts = " · ".join(f"{label} {counts[key]}" for key, label in GRID_LABELS.items())
        expect(page.locator("#grid-counts")).to_have_text(f"补证后 {expected_counts}")
        for row in rows:
            offset, band = row["offset_ms"], row["band_ms"]
            button = grid.get_by_role(
                "button",
                name=f"撤权偏移 {offset}，容差 {band}，{GRID_LABELS[row['final']]}",
                exact=True,
            )
            expect(button).to_have_text(GRID_LABELS[row["final"]])
            expect(button).to_have_class(row["final"])
            button.click()
            check_grid_result(page, row)
        assert_layout(page)

    offset, band = 151, 150
    grid.get_by_role("button", name=f"撤权偏移 {offset}，容差 {band}，未知", exact=True).click()
    for receipt in (True, False):
        toggle.set_checked(receipt)
        row = next(
            row
            for row in sensitivity
            if (row["receipt"], row["offset_ms"], row["band_ms"]) == (receipt, offset, band)
        )
        check_grid_result(page, row)
        assert_layout(page)


def check_scope_study(page, conditions):
    assert len(conditions) == 9
    assert len({condition["id"] for condition in conditions}) == len(conditions)
    active_scenario = page.locator("#scenario-title").inner_text()
    jump = page.locator('a[href="#scope-study"]')
    jump.focus()
    jump.press("Enter")
    expect(page).to_have_url(PAGE + "#scope-study")
    expect(page.locator("#scenario-title")).to_have_text(active_scenario)
    expect(page.locator("#scope-title")).to_have_text("同租户变更都相关吗？")
    group = page.get_by_role("group", name="实验条件")
    expect(group.get_by_role("radio")).to_have_count(len(conditions))
    first = group.get_by_role("radio", name=conditions[0]["title"], exact=True)
    second = group.get_by_role("radio", name=conditions[1]["title"], exact=True)
    expect(first).to_be_checked()
    first.focus()
    first.press("ArrowDown")
    expect(second).to_be_checked()
    expect(page.locator("#scope-change")).to_have_text(conditions[1]["change"])
    second.press("ArrowUp")
    expect(first).to_be_checked()
    for condition in conditions:
        radio = group.get_by_role("radio", name=condition["title"], exact=True)
        radio.check()
        expect(radio).to_have_value(condition["id"])
        expect(page.locator("#scope-change")).to_have_text(condition["change"])
        expect(page.locator("#scope-lesson")).to_have_text(condition["lesson"])
        for stage in ("early", "late"):
            result = condition[stage]
            card = page.locator(f'.scope-stage[data-stage="{stage}"]')
            expected = "水位已覆盖容差上界" if result["covered"] else "水位未覆盖容差上界"
            expect(card.locator(".scope-coverage")).to_have_text(expected)
            for method, label, count in (
                ("tenant", "临近变更", result["nearby"]),
                ("path", "路径相关变更", result["relevant"]),
            ):
                row = card.locator(f'[data-method="{method}"]')
                verdict = row.locator(".result")
                expect(verdict).to_have_text(VERDICTS[result[method]])
                expect(verdict).to_have_class(f"result {result[method]}")
                expect(row.locator(".scope-count")).to_have_text(f"{label} {count} 条")
        assert_layout(page)

    page.goto("about:blank")
    page.goto(PAGE + "#scope-study")
    expect(page.locator("#scope-title")).to_be_in_viewport()
    expect(page.locator("#scenario-title")).to_have_text("原始记录")


def main():
    report = json.loads(
        subprocess.check_output(
            [sys.executable, ROOT / "scripts/learn_drift.py", "--json"],
            cwd=ROOT,
        )
    )
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome", headless=True)
        for width in (1360, 320):
            errors, requests = [], []
            page = browser.new_page(viewport={"width": width, "height": 940}, offline=True)
            page.on("pageerror", lambda error, errors=errors: errors.append(str(error)))
            page.on("request", lambda request, requests=requests: requests.append(request.url))
            page.goto(PAGE + "#no-receipt")
            expect(page.locator("#scenario-title")).to_have_text("缺少应用回执")
            check_scenarios(page, report["scenarios"])
            check_grid(page, report["sensitivity"])
            check_scope_study(page, report["scope_study"])
            assert not errors, errors
            assert all(url.startswith("file:") for url in requests), requests
            page.close()
            print(f"{width}px: offline scenarios, 84 grid cells and path-scope results passed.")
        browser.close()


if __name__ == "__main__":
    main()
