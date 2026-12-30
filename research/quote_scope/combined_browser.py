"""Exercise the paired-account view and its evidence exports, locally or on Pages."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DEFAULT = (ROOT / "web/scope.html").as_uri()
ARCHIVE = Path(__file__).resolve().parent / "combined/results.json"
WIDTHS = (
    320,
    355,
    360,
    375,
    390,
    430,
    530,
    600,
    601,
    705,
    740,
    768,
    860,
    861,
    1000,
    1024,
    1280,
    1440,
)


def labels(keys):
    words = {"self": "本人报价", "pool": "待分配报价", "peer": "同事报价"}
    items = []
    for key in keys:
        zone, _, what = key.partition(".")
        area = {"A": "华东", "B": "华南"}[zone]
        if what in ("view", "edit"):
            items.append(("查看" if what == "view" else "编辑") + area + "看板")
        else:
            items.append(area + words.get(what, ""))
    return "、".join(items) or "无"


def cases(page, base, report):
    n = 0
    states = set()
    assert page.evaluate("window.QUOTE_COMBINED") == {
        k: report[k]
        for k in ("schema", "synthetic_owner_decisions", "people", "control", "summary")
    }
    for card in [*report["people"].values(), report["control"]]:
        mode = "late" if card["arm"] == "delayed" else "safe"
        uid = card["id"]
        erp = [x for x in card["required"] if not x.endswith((".view", ".edit"))]
        dashboards = [x for x in card["required"] if x not in erp]
        for step in card["steps"]:
            pos = step["step"]
            url = f"{base}#{uid}/expanded/combined/{mode}/{pos}"
            page.goto(url)
            expect(page.locator("#person")).to_have_text(uid)
            expect(page.locator("#pairSteps [aria-current]")).to_have_attribute(
                "data-observation", str(pos)
            )
            expect(page.locator("#combined")).to_have_attribute("data-path", mode)
            expect(page.locator("#combined")).to_have_attribute("data-step", str(pos))
            data = page.locator("#permissionRows tbody tr").evaluate_all(
                "rows=>rows.map(row=>[row.dataset.state,...Array.from(row.cells,c=>c.textContent)])"
            )
            assert len(data) == 5
            for j, (row, target, field) in enumerate(
                zip(
                    data,
                    [erp, erp, dashboards, card["directory"], card["directory"]],
                    ("orders", "lines", "dashboards", "read", "edit"),
                    strict=True,
                )
            ):
                actual = step[field]
                more, less = set(actual) - set(target), set(target) - set(actual)
                diff = " · ".join(
                    x
                    for x in (f"多 {len(more)}" if more else "", f"缺 {len(less)}" if less else "")
                    if x
                )
                state = ("diff" if j < 3 else "bad") if diff else "match"
                assert row[0] == state and row[2:] == [
                    labels(target),
                    labels(actual),
                    diff or "一致",
                ], (uid, pos, row, actual)
            assert json.loads(page.locator("#pairedProof pre").text_content()) == step
            assert page.locator("#pairedProof code").all_text_contents() == [
                card["erp"],
                card["board"],
            ]
            if uid == "HB6XF":
                assert page.locator("#southRef code").all_text_contents() == [
                    "initial",
                    step["refs"]["B"],
                ]
                msg = (
                    "未改变"
                    if mode == "safe" or not pos
                    else "已被修改"
                    if pos == 1
                    else "仍留有修改"
                )
                expect(page.locator("#southRef strong")).to_have_text(msg)
                if mode == "late" and pos:
                    expect(page.locator("#combinedDecision")).to_contain_text(
                        "联系人范围超出" if pos == 1 else "第 1 步已多读"
                    )
            else:
                expect(page.locator("#southRef, #pathSwitch")).to_have_count(0)
            states.add((card["erp"], pos))
            n += 1
        with page.expect_download() as outcome:
            page.locator("#exportPair").click()
        saved = outcome.value
        assert saved.suggested_filename == f"AccessRisk-{uid}-combined-{mode}-{pos}.md"
        txt = saved.path().read_text()
        assert all(x in txt for x in [uid, card["erp"], card["board"], "不具备审批或执行效力"])
        assert ("全程符合　否" in txt) == (mode == "late")
        assert txt.count("## 第 ") == len(card["steps"])
        for step in card["steps"]:
            assert f"华东 {step['refs']['A']}　华南 {step['refs']['B']}" in txt
        saved.delete()
        # Pace user-initiated exports. Chromium suppresses bursts of downloads.
        page.wait_for_timeout(180)
    assert len(states) == n == report["summary"]["checkpoints"] == 41


def interact(page, base):
    page.goto(base + "#HB6XF/fixed")
    page.locator("#compareOrder").press("Enter")
    expect(page.locator("#combinedDecision")).to_contain_text("成功修改")
    page.locator("#pathSwitch [aria-current]").press("ArrowLeft")
    expect(page.locator("#pathSwitch [aria-current]")).to_be_focused()
    expect(page.locator("#combinedDecision")).to_contain_text("南区报价已开放")
    page.locator("#pairSteps [aria-current]").press("ArrowRight")
    expect(page.locator("#pairSteps [aria-current]")).to_be_focused()
    expect(page.locator("#combined")).to_have_attribute("data-step", "2")
    page.locator("#pathSwitch [aria-current]").press("ArrowRight")
    expect(page.locator("#combined")).to_have_attribute("data-step", "3")
    page.go_back()
    expect(page.locator("#combined")).to_have_attribute("data-path", "safe")
    page.locator("#search").fill("RCQ7")
    page.locator("#search").press("Enter")
    expect(page.locator("#combined #person")).to_have_text("RCQ7")
    page.set_viewport_size({"width": 390, "height": 890})
    page.locator("#selectPerson").select_option("HB6XF")
    expect(page.locator("#combined #person")).to_have_text("HB6XF")
    page.locator("#next").click()
    expect(page.locator("#combined #person")).to_have_text("LY38P")
    page.locator("#arms [data-arm=keep]").click()
    expect(page.locator("#combined")).to_have_count(0)
    expect(page.locator("#matrix")).to_be_visible()
    page.locator("#pairAccess").click()
    expect(page.locator("#combined #person")).to_have_text("LY38P")
    page.goto(base + "#HB6XF/expanded/combined/late/1")
    page.reload()
    expect(page.locator("#southRef strong")).to_have_text("已被修改")
    page.locator("#pairedProof summary").press("Enter")
    expect(page.locator("#pairedProof pre")).to_be_visible()
    page.locator("#combined .renewal").click()
    expect(page.locator("#contactReview .duties")).to_be_visible()


def layout(page, base, out, name):
    for key in ("HB6XF/expanded/combined/late/1", "RCQ7/expanded/combined/safe/1"):
        page.goto(base + "#" + key)
        expect(page.locator("#combined #person")).to_have_text(key.split("/")[0])
        page.locator("#pairedProof").evaluate("node=>node.open=true")
        for w in WIDTHS:
            page.set_viewport_size({"width": w, "height": 970})
            bad = page.evaluate("""() => Array.from(document.querySelectorAll(
              'html,#review,#combined,#permissionRows,#permissionRows tr,#permissionRows td,'+
              '#permissionRows th,#pairSteps,#pairSteps a,.paired-state,.reference,.pairTotals,#pairedProof,.body,pre'
            )).filter(e=>e.clientWidth && e.scrollWidth>e.clientWidth+1)
              .map(e=>[e.id||e.tagName,e.scrollWidth,e.clientWidth])""")
            assert not bad, (key, w, bad)
            widths = page.locator("#permissionRows tbody tr:first-child > *").evaluate_all(
                "l=>l.map(e=>e.getBoundingClientRect().width)"
            )
            assert min(widths) >= (95 if w <= 600 else 62), (key, w, widths)
        page.locator("#pairedProof").evaluate("node=>node.open=false")
        if out:
            # WebKit screenshots try to inject a temporary stylesheet. Keep the page
            # under test untouched, including the assertions on its console output.
            photo = page.context.browser.new_page(
                offline=base.startswith("file:"), service_workers="block"
            )
            photo.goto(base + "#" + key)
            expect(photo.locator("#combined #person")).to_have_text(key.split("/")[0])
            for w in (1440, 390):
                photo.set_viewport_size({"width": w, "height": 970})
                photo.screenshot(
                    path=out / f"{name}-{key.split('/')[0]}-{w}.png",
                    full_page=True,
                    caret="initial",
                )
            photo.close()
    page.set_viewport_size({"width": 780, "height": 1040})
    page.goto(base + "#HB6XF/expanded/combined/late/4")
    page.emulate_media(media="print")
    expect(page.locator("#combinedDecision")).to_contain_text("过程未通过")
    expect(page.locator("#permissionRows")).to_be_visible()
    expect(page.locator("#exportPair")).to_be_hidden()
    expect(page.locator("#combined .printNote")).to_be_visible()
    if out and name == "chromium":
        page.pdf(path=out / "combined.pdf", prefer_css_page_size=True, print_background=True)
    page.emulate_media(media="screen")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    cli.add_argument("--url", default=DEFAULT)
    cli.add_argument("--screenshots", type=Path)
    args = cli.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True, parents=True)
    report = json.loads(ARCHIVE.read_bytes())
    errors = []
    with sync_playwright() as pw:
        browser = getattr(pw, args.browser).launch()
        page = browser.new_page(service_workers="block", offline=args.url.startswith("file:"))
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.set_default_timeout(6500)
        page.goto(args.url)
        expect(page.locator("main")).to_be_visible()
        cases(page, args.url, report)
        interact(page, args.url)
        layout(page, args.url, args.screenshots, args.browser)
        assert not errors, errors[:3]
        browser.close()
    print(args.browser, "PASS 41 checkpoints, 205 rows, 13 exports, 18 widths, keys, print")


if __name__ == "__main__":
    main()
