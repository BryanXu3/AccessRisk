"""Exercise local forms with throwaway synthetic drafts. Requires Playwright for testing only."""

import argparse
import copy
import json
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from research.blind_review import design, panel
from research.blind_review.form import render

FAKE_REASON = '仅供界面测试，保留“引号”、{花括号}、"键":、& 和 <文字>。'
ATTACK = '</script><img src="https://invalid.invalid/" onerror="window.injection=1"><script>'


def as_bytes(value):
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def save_download(page, button, target):
    with page.expect_download() as event:
        page.locator(button).click()
    download = event.value
    assert download.suggested_filename == target.name
    download.save_as(target)
    return json.loads(target.read_text(encoding="utf-8"))


def upload(page, data):
    page.locator("#file").set_input_files(
        {"name": "synthetic.json", "mimeType": "application/json", "buffer": data}
    )


def restore(page, data):
    upload(page, as_bytes(data))
    expect(page.locator("#prompt")).to_be_visible()
    page.locator("#confirm").click()
    expect(page.locator("#prompt")).to_be_hidden()


def verify_layout(page, screenshots, engine, seat):
    for width, height in ((1440, 900), (1280, 760), (1024, 768), (390, 844), (320, 680)):
        page.set_viewport_size({"width": width, "height": height})
        expect(page.locator("#openList")).to_be_visible(visible=width <= 1150)
        assert page.evaluate("""() => [document.body, ...document.querySelectorAll(
            '#sheet,.paper,.options,.matrix,footer,.tools')].every(el =>
            el.scrollWidth <= el.clientWidth + 1)""")
        if screenshots and seat == "A":
            page.screenshot(path=screenshots / f"{engine}-{width}.png")
        if width == 390:
            page.locator("#openList").click()
            expect(page.locator("#drawer")).to_be_visible()
            page.locator(".person").nth(1).click()
            expect(page.locator("#drawer")).to_be_hidden()
            page.locator("#previous").click()
        if width == 320:
            page.locator("#rules").click()
            expect(page.locator("#guide")).to_be_visible()
            assert page.locator(".rulebook").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
            page.locator("#guide .close").click()
    page.set_viewport_size({"width": 1440, "height": 900})
    expect(page.locator("#rail #people")).to_be_visible()


def verify_materials(page, cases):
    rubric_text = "".join(
        line.lstrip("# ").removeprefix("- ").replace("|", "").replace("`", "")
        for line in design.RUBRIC.read_text(encoding="utf-8").splitlines()
        if not line.startswith("| ---")
    )
    assert "".join(page.locator(".rulebook").text_content().split()) == "".join(rubric_text.split())
    assert page.locator(".person b").all_text_contents() == [row["id"] for row in cases]
    for index, row in enumerate(cases):
        # Replay every case through the actual row button and compare against the allowlist.
        page.locator(".person").nth(index).evaluate("button => button.click()")
        assert page.locator("#employee").text_content() == row["id"]
        assert page.locator("#team").text_content() == row["department"] + "  /  " + row["job"]
        assert page.locator("#memo").text_content() == row["memo"]
        assert page.locator("#stamp span").all_text_contents() == [
            "清单签章 " + row["confirmed_on"],
            "完整" if row["complete"] else "资料不完整",
            "另有财务职责" if row["joint_finance"] else "无财务兼岗",
        ]
        for key in ["tickets", "receipts"]:
            assert page.locator(f"#{key} li:not(.absent)").all_text_contents() == row[key]
        assert not page.locator('input[type="radio"]:checked').count()
        assert page.locator("#reason").input_value() == ""
    page.locator("#search").fill(cases[0]["id"].lower())
    expect(page.locator(".person")).to_have_count(1)
    page.locator(".person").click()
    page.locator("#search").fill("")


def verify_controls(page, folder, seat):
    ballot = page.locator("#submit")
    page.locator("#review").click()
    expect(ballot).to_be_disabled()
    page.locator("#summary .close").click()
    page.locator("#flag").click()
    page.locator('[data-filter="flagged"]').click()
    expect(page.locator(".person")).to_have_count(1)
    page.locator('[data-filter="all"]').click()
    page.locator('#verdict label:has([value="assess"])').click()
    page.locator('#matrix label:has([name="A.self"][value="must"])').click()
    page.locator('#matrix label:has([name="B.view"][value="may"])').click()
    page.locator('#matrix label:has([name="B.peer"][value="none"])').click()
    page.locator('#verdict label:has([value="defer"])').click()
    page.locator("#prompt [data-close]").click()
    expect(page.locator('input[value="assess"]')).to_be_checked()
    expect(page.locator("#matrix input:checked")).to_have_count(3)
    page.locator("#reason").fill(FAKE_REASON)
    expect(page.locator("#saveState")).to_have_class("state dirty")
    assert not page.evaluate("window.dispatchEvent(new Event('beforeunload', {cancelable: true}))")
    page.locator("#next").click()
    page.locator('#verdict label:has([value="defer"])').click()
    expect(page.locator("#permissions")).to_be_hidden()
    page.locator("#reason").fill("仅供测试。")
    expect(page.locator("#answered")).to_have_text("已答 1 / 48")
    page.locator('[data-filter="open"]').click()
    expect(page.locator(".person")).to_have_count(47)
    page.locator("#pending").click()
    expect(page.locator("#position")).to_have_text("第 03 / 48 单")
    page.locator("#previous").click()
    page.locator("#previous").click()
    draft = save_download(page, "#draft", folder / f"AccessRisk-{seat}-draft.json")
    assert draft["schema"] == "accessrisk.draft.v1"
    assert draft["entries"][0]["reason"] == FAKE_REASON
    expect(page.locator("#saveState")).to_have_class("state")
    assert page.evaluate("window.dispatchEvent(new Event('beforeunload', {cancelable: true}))")
    page.locator('#verdict label:has([value="defer"])').click()
    page.locator("#confirm").click()
    expect(page.locator("#matrix input:checked")).to_have_count(0)
    page.locator("#clear").click()
    page.locator("#prompt [data-close]").click()
    expect(page.locator("#reason")).to_have_value(FAKE_REASON)
    page.locator("#clear").click()
    page.locator("#confirm").click()
    expect(page.locator("#reason")).to_have_value("")
    expect(page.locator("#answered")).to_have_text("已答 0 / 48")
    restore(page, draft)
    expect(page.locator("#matrix input:checked")).to_have_count(3)
    expect(page.locator("#reason")).to_have_value(FAKE_REASON)
    expect(page.locator("#flag")).to_have_attribute("aria-pressed", "true")
    page.locator("#reason").fill("测" * 501)
    expect(page.locator("#reasonError")).to_be_visible()
    page.locator("#reason").fill("测" * 499 + "🍐")
    expect(page.locator("#reasonError")).to_be_hidden()
    page.locator("#reason").fill(FAKE_REASON)
    upload(page, as_bytes(draft))
    page.locator("#prompt [data-close]").click()
    expect(page.locator("#reason")).to_have_value(FAKE_REASON)
    return draft


def invalid_drafts(draft):
    def modified(**kwargs):
        altered = copy.deepcopy(draft)
        altered["entries"][0].update(kwargs)
        return as_bytes(altered)

    raw = as_bytes(draft)
    yield b""
    yield b"x" * (256 * 1024 + 1)
    yield b"\xff"
    yield b"{" + raw
    yield b'{"schema":null,' + raw[1:]
    yield raw.replace(b'"reason":', b'"re\\u0061son":"duplicate","reason":', 1)
    yield raw.replace(b'"flag":', b'"__proto__":{},"flag":', 1)
    yield as_bytes({**draft, "schema": panel.FORM})
    yield as_bytes({**draft, "seat": "B" if draft["seat"] == "A" else "A"})
    yield as_bytes({**draft, "packet_sha256": "0" * 64})
    yield as_bytes({**draft, "cursor": len(draft["entries"])})
    yield as_bytes({**draft, "entries": list(reversed(draft["entries"]))})
    yield modified(flag=1)
    yield modified(choices=["none"] * 9)
    yield modified(choices=["other"] * 10)
    yield modified(verdict="defer")
    yield modified(reason="a\u200db")
    yield modified(reason="x\ny")
    yield modified(reason="x" * 501)
    yield modified(reason=" trailing ")
    yield modified(reason={"constructor": 1})


def verify_download(page, folder, rows, draft):
    # Deliberately unrelated to the material. Only test structural validation and binding.
    complete = copy.deepcopy(draft)
    for i, entry in enumerate(complete["entries"]):
        entry["verdict"] = ("assess", "separate", "defer")[i % 3]
        entry["reason"] = FAKE_REASON
        entry["choices"] = [None] * 10 if i % 3 == 2 else ["must", "may"] + ["none"] * 8
    incomplete = copy.deepcopy(complete)
    incomplete["entries"][-1]["reason"] = ""
    restore(page, incomplete)
    page.locator("#review").click()
    expect(page.locator("#submit")).to_be_disabled()
    page.locator("#issues button").last.click()
    expect(page.locator("#position")).to_have_text("第 48 / 48 单")
    restore(page, complete)
    page.locator("#review").click()
    expect(page.locator("#submit")).to_be_enabled()
    seat = draft["seat"]
    output = folder / f"AccessRisk-{seat}-ballot.json"
    final = save_download(page, "#submit", output)
    assert final["schema"] == panel.FORM
    assert final["packet_sha256"] == design.digest(design.packet(rows, seat))
    assert [item["id"] for item in panel.local_sheet(rows, seat, output)] == panel.ordered_ids(
        rows, seat
    )
    for i, answer in enumerate(final["answers"]):
        assert answer["must"] == ([] if i % 3 == 2 else ["A.self"])
        assert answer["may"] == ([] if i % 3 == 2 else ["A.pool"])
        assert answer["reason"] == FAKE_REASON
    page.reload()
    expect(page.locator("#answered")).to_have_text("已答 0 / 48")
    expect(page.locator("#reason")).to_have_value("")


def run(browser, name, rows, seat, folder, screenshots):
    page = browser.new_page(offline=True, accept_downloads=True)
    page.set_default_timeout(4500)
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on(
        "request",
        lambda req: errors.append(req.url) if req.url.startswith(("http:", "https:")) else None,
    )
    cases = [design.work_order(row) for row in design.ordered_cases(rows, seat)]
    packet = folder / f"{seat}.html"
    html = render(rows, seat)
    assert html == render(rows, seat)
    packet.write_bytes(html)
    page.goto(packet.as_uri())
    csp = page.locator('meta[http-equiv="Content-Security-Policy"]').get_attribute("content")
    assert "default-src 'none'" in csp and "connect-src 'none'" in csp
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    verify_layout(page, screenshots, name, seat)
    verify_materials(page, cases)
    draft = verify_controls(page, folder, seat)
    for bad in invalid_drafts(draft):
        page.evaluate("document.getElementById('message').hidden = true")
        upload(page, bad)
        expect(page.locator("#message")).to_be_visible()
        assert page.locator("#message").text_content().startswith("无法导入")
        expect(page.locator("#prompt")).to_be_hidden()
        expect(page.locator("#reason")).to_have_value(FAKE_REASON)
    verify_download(page, folder, rows, draft)
    variant = copy.deepcopy(rows)
    first = design.ordered_cases(variant, seat)[0]
    first["memo"] = ATTACK + " & 中文 \u2028"
    first["private_sentinel"] = "private-field-must-stay-out"
    content = render(variant, seat)
    assert b"private-field-must-stay-out" not in content
    assert content.count(b"</script>") == 1
    special = folder / "escape.html"
    special.write_bytes(content)
    page.goto(special.as_uri())
    assert page.locator("#memo").text_content() == first["memo"]
    assert page.evaluate("!window.injection && !document.querySelector('img')")
    assert not errors, errors
    page.close()
    print(name, seat, "passed", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--screenshots", type=Path, help="Save blank A layouts in a fresh directory"
    )
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=False)
    rows = design.strict_json(design.BOOK)
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        for engine in [pw.chromium, pw.webkit]:
            with engine.launch() as browser:
                for seat in design.PANELS:
                    run(browser, engine.name, rows, seat, Path(folder), args.screenshots)


if __name__ == "__main__":
    main()
