"""Compare the displayed whole-order batches to the two-budget dynamic program."""

import argparse
import csv
import io
import json
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT = (ROOT / "web/waves.html").as_uri()
WIDTHS = (
    320,
    355,
    360,
    375,
    390,
    430,
    500,
    540,
    541,
    600,
    740,
    741,
    768,
    900,
    901,
    1000,
    1024,
    1140,
    1280,
    1440,
)
EXAMPLE = "#expanded/duties/6/3"
MATRIX = r"""rows=>rows.map(({arm,priority,erp,boards})=>{
  const q=s=>document.querySelector(s);
  if (q(".switches [aria-current=true]").id!==arm) q("#"+arm).click();
  if (q(".choices [aria-current=true]").id!==priority) q("#"+priority).click();
  for (const [input,v] of [[q("#erp"),erp],[q("#boards"),boards]]) {
    if (input.valueAsNumber!==v) {
      input.valueAsNumber=v;
      input.dispatchEvent(new Event("input",{bubbles:true}));
    }
  }
  const current=q(".choices [aria-current=true]");
  const employees=[...document.querySelectorAll("#list button")];
  const group=(condition)=>employees.filter(condition).map(n=>n.dataset.id).sort();
  const chosen=e=>e.dataset.chosen==="true";
  const example=group(chosen);
  if(employees.length!==12 || employees.some(n=>n.hidden)) throw Error("missing roster entries");
  const [used_erp,used_boards]=current.querySelector(".cost").textContent.match(/\d+/g).map(Number);
  const [gaps,excess]=[...current.querySelectorAll(".score b")].map(e=>Number(e.textContent));
  const [count,size,extra,missing,left]=[...document.querySelectorAll("#usage b")].map(e=>Number(e.textContent));
  const required=group(n=>n.querySelector(".status").textContent==="本批必选");
  const possible=group(n=>chosen(n)||n.querySelector(".status").textContent==="同分备选");
  if(size!==required.length || extra!==35-excess || missing!==3-gaps) throw Error("unaccounted residuals");
  const conflicts=Number(example.includes("RCQ7"));
  if(conflicts!==1-left) throw Error("conflict count");
  return {arm:q(".switches [aria-current=true]").id,priority:current.id,erp:q("#erp").valueAsNumber,
    boards:q("#boards").valueAsNumber,used_erp,used_boards,conflicts,
    people:parseInt(current.querySelector("strong").textContent),excess,gaps,count,example,required,possible};
})"""


def matrix(page):
    rows = json.loads(subprocess.check_output([sys.executable, "-ISB", HERE / "run.py", "--all"]))
    assert len(rows) == 676
    for i in range(0, len(rows), 52):
        part = rows[i : i + 52]
        # Send only limits and policy to the page. Read results from visible choices and rows.
        queries = [
            {k: v for k, v in row.items() if k in ("arm", "priority", "erp", "boards")}
            for row in part
        ]
        actual = page.evaluate(MATRIX, queries)
        for expected, got in zip(part, actual, strict=True):
            assert got == expected, (expected, got)


def exports(page, url, out):
    for state in [
        EXAMPLE,
        "#expanded/coverage/6/3",
        "#fixed/duties/12/12",
        "#expanded/duties/12/12",
        "#fixed/coverage/0/0",
        "#fixed/duties/3/4",
    ]:
        page.goto(url + state)
        page.wait_for_function(
            "()=>document.querySelector('.choices [aria-current=true]').getAttribute('href')===location.hash"
        )
        page.locator("[data-filter=chosen]").click()
        with page.expect_download() as download:
            page.locator("#csv").click()
        item = download.value
        data = item.path().read_bytes()
        assert data.startswith(b"\xef\xbb\xbf")
        rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
        assert len({r["代号"] for r in rows}) == len(rows) == 12
        assert all(len(r) == 29 and None not in r and all(r.values()) for r in rows)
        assert sum(int(r["现有项数"]) for r in rows) == 62
        assert sum(int(r["严格目标项数"]) for r in rows) == 27
        chosen = sorted(r["代号"] for r in rows if r["本批"] == "是")
        assert (
            sorted(page.locator("#list button:visible").evaluate_all("l=>l.map(e=>e.dataset.id)"))
            == chosen
        )
        hold = next(r for r in rows if r["代号"] == "HB6XF")
        assert ("待审批" == hold["排期"]) == state.startswith("#fixed")
        assert "限华东" in hold["候选调整顺序"]
        assert next(r for r in rows if r["代号"] == "RCQ7")["候选调整顺序"].startswith(
            "1. Grafana 退出华南编辑团队"
        )
        if out:
            (out / item.suggested_filename).write_bytes(data)
        item.delete()
        page.locator("[data-filter=all]").click()


def interact(page, url):
    page.goto(url + "#invalid/duties/2/3")
    expect(page).to_have_url(url + EXAMPLE)
    expect(page.locator("#insight")).to_contain_text("多办 1 人")
    page.locator('[data-id="HB6XF"]').click()
    page.locator("#coverage").press("Enter")
    expect(page.locator("#detail .what")).to_contain_text("换入 HB6XF")
    page.locator("#fixed").click()
    expect(page.locator("#detail .what")).to_contain_text("暂缓整个方案")
    page.locator("#boards").press("End")
    page.locator("#erp").press("End")
    expect(page).to_have_url(url + "#fixed/coverage/12/12")
    expect(page.locator("#coverage strong")).to_contain_text("11")
    page.locator("#expanded").click()
    expect(page.locator("#coverage strong")).to_contain_text("12")
    page.go_back()
    expect(page.locator("#coverage strong")).to_contain_text("11")
    page.locator("#reset").click()
    page.locator("#erp").press("ArrowLeft")
    expect(page.locator("#erpCount")).to_have_text("5 次")
    expect(page.locator("#coverage strong")).to_contain_text("5")
    page.locator("#reset").click()
    for row in page.locator("#list button").all():
        row.click()
        who = row.get_attribute("data-id")
        expect(page.locator("#person")).to_contain_text(who)
        expect(page.locator("#record")).to_have_attribute("href", f"scope.html#{who}/expanded")
        expect(page.locator("#path")).to_have_attribute(
            "href", f"scope.html#{who}/expanded/combined/safe/1"
        )
    page.set_viewport_size({"width": 390, "height": 850})
    page.locator('[data-id="RCQ7"]').click()
    expect(page.locator("#detail")).to_be_focused()
    expect(page.locator("ol li").first).to_contain_text("华南编辑团队")
    page.locator("#back").press("Enter")
    expect(page.locator('[data-id="RCQ7"]')).to_be_focused()
    page.locator("#why").click()
    expect(page.locator("#method .guide")).to_be_visible()
    expect(page).to_have_url(url + EXAMPLE)
    page.locator("#path").click()
    expect(page.locator("#combined #person")).to_have_text("RCQ7")
    page.locator('nav a[href^="waves.html"]').first.click()
    expect(page.locator("#person")).to_contain_text("HB6XF")


def layout(page, base, out, engine):
    for state in (EXAMPLE, "#fixed/duties/3/4", "#expanded/coverage/6/3", "#expanded/duties/0/12"):
        page.goto(base + state)
        page.wait_for_function(
            "()=>document.querySelector('.choices [aria-current=true]').getAttribute('href')===location.hash"
        )
        page.locator("#method").evaluate("e=>e.open=true")
        for w in WIDTHS:
            page.set_viewport_size({"width": w, "height": 905})
            issues = page.evaluate("""()=>Array.from(document.querySelectorAll('html,main,section,article,div,li,dd,p,h2,span,button,nav,.choices a'))
              .filter(e=>!e.matches(".sr") && e.clientWidth && (e.scrollWidth>e.clientWidth+2 || (!e.matches("html,li") && e.clientHeight && e.scrollHeight>e.clientHeight+2)))
              .map(e=>[e.id||e.className||e.tagName,e.clientWidth,e.scrollWidth,e.clientHeight,e.scrollHeight])""")
            assert not issues, (state, w, issues[:6])
            if w <= 900:
                assert page.evaluate(
                    "()=>document.querySelector('#usage').getBoundingClientRect().bottom<=document.querySelector('#detail').getBoundingClientRect().top+1"
                ), w
    page.goto(base + EXAMPLE)
    page.locator("[data-filter=out]").click()
    page.emulate_media(media="print")
    expect(page.locator("#list button:visible")).to_have_count(12)
    expect(page.locator("#csv")).to_be_hidden()
    if out and engine == "chromium":
        page.pdf(path=out / "waves.pdf", prefer_css_page_size=True, print_background=True)
    page.emulate_media(media="screen")
    if out:
        photo = page.context.browser.new_page(
            offline=base.startswith("file:"), service_workers="block"
        )
        photo.goto(base + EXAMPLE)
        expect(photo.locator("main")).to_be_visible()
        for w in (1440, 390):
            photo.set_viewport_size({"width": w, "height": 925})
            photo.screenshot(path=out / f"{engine}-waves-{w}.png", caret="initial", full_page=True)
        photo.close()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--url", default=DEFAULT)
    cli.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    cli.add_argument("--screenshots", type=Path)
    args = cli.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True, parents=True)
    errors = []
    with sync_playwright() as p:
        browser = getattr(p, args.browser).launch()
        page = browser.new_page(service_workers="block", offline=args.url.startswith("file:"))
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.set_default_timeout(9000)
        page.goto(args.url, timeout=45000)
        expect(page.locator("main")).to_be_visible()
        matrix(page)
        page.reload()
        exports(page, args.url, args.screenshots)
        interact(page, args.url)
        layout(page, args.url, args.screenshots, args.browser)
        assert not errors, errors[:4]
        browser.close()
    print(
        args.browser, "PASS 676 schedules, 12 paths, 6 CSVs, 20 widths, keyboard, history and print"
    )


if __name__ == "__main__":
    main()
