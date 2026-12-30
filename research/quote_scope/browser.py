"""Check the offline quotation desk against every archived business checkpoint."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[2] / "web"
URL = (WEB / "scope.html").as_uri()
WIDTHS = (320, 355, 360, 375, 390, 430, 530, 640, 705, 768, 860, 861, 1000, 1024, 1280, 1440)


def check_routes(page, arm):
    # One page per condition avoids exhausting the WebKit history quota.
    page.goto(URL + "#" + "HB6XF/" + arm)
    return page.evaluate(
        """arm => {
        const q = selector => document.querySelector(selector);
        const data = window.QUOTE_SCOPE;
        const rows = data.rows.filter(r=>r.arm===arm);
        const check = (test, message) => {
          if (!test) throw Error(location.hash + ' ' + message);
        };
        const go = hash => {
          history.replaceState(null, '', '#' + hash);
          dispatchEvent(new HashChangeEvent('hashchange'));
        };
        const seen = step => [...step.orders.read,...step.dashboards];
        let count=0;
        for (const r of rows) {
          const base = r.id + '/' + arm;
          const before = seen(r.steps[0]);
          for (const s of r.steps) {
            go(base + '/' + s.step);
            const have = seen(s);
            check(q('#person').textContent===r.id && q('#selectPerson').value===r.id, 'employee');
            check(q('#arms [aria-current]').dataset.arm===arm, 'arm');
            check(q('#origin').getAttribute('href')==='blind.html#'+r.id+'/limit/sales', 'origin');
            check(q('#basis .memo').textContent==='“'+r.memo+'”', 'memo');
            check(r.plan.tickets.every(k=>q('#basis').textContent.includes(k)), 'tickets');
            check(!!q('.hold')===!!r.pending.length, 'approval');
            check(!r.pending.length || (s.step===0 && !q('#steps')), 'held account changed');
            check(r.pending.length || Number(q('#steps [aria-current]').dataset.step)===s.step, 'step');
            check(q('#raw pre').textContent===JSON.stringify(s,null,2), 'observation');
            const samples=(s.probe?.samples.length||0)+(s.reverse_probe?.samples.length||0);
            check(document.querySelectorAll('#raw tbody tr').length===samples, 'probe count');
            const cells=[...document.querySelectorAll('#matrix .cell')];
            check(cells.length===10 && new Set(cells.map(b=>b.dataset.key)).size===10, 'matrix');
            for (const b of cells) {
              const k=b.dataset.key, held=have.includes(k), old=before.includes(k);
              const required=r.plan.required.includes(k), allowed=r.plan.allowed.includes(k);
              const type = required ? (held ? (old ? 'retained':'added'):'missing')
                : allowed ? (held ? 'optional' : old ? 'released':'none')
                : held ? 'extra' : old ? 'removed':'none';
              check(b.classList.contains(type), k+' '+type);
              b.click();
              check(b.getAttribute('aria-pressed')==='true', 'selection');
              check(q('#cellInfo').textContent.includes(held?'当前已授予':'当前未授予'), 'cell');
            }
            check(document.documentElement.scrollWidth<=innerWidth+1,'overflow');
            count++;
          }
          go(base);
          check(q('#raw pre').textContent===JSON.stringify(r.steps.at(-1),null,2),'implicit end');
        }
        return [rows.length,count];
        }""",
        arm,
    )


def check_controls(page):
    result = page.evaluate("""()=>{
      const grid=window.QUOTE_SCOPE.controls.grid;
      const q=s=>document.querySelector(s);
      const selector=q('#context');
      let checks=0;
      for (const key of Object.keys(grid)) {
        q('[data-level="'+key+'"]').click();
        for(const ctx of ['A','B','AB']){
          selector.value=ctx;
          selector.dispatchEvent(new Event('change'));
          const item=grid[key][ctx];
          const goal=item.orders.read;
          for (const values of [item.orders.list,item.lines.list,item.lines.read]) {
            if(JSON.stringify(values)!==JSON.stringify(goal)) throw Error(key+' '+ctx+' reads');
          }
          const expected=goal.map(k=>(k[0]==='A'?'华东':'华南')+
            ({self:'本人报价',pool:'待分配报价',peer:'同事报价'})[k.slice(2)]).join('、') || '无';
          if(q('[data-level][aria-pressed=true]').dataset.level!==key ||
             !q('#gridResult').textContent.endsWith(expected)) throw Error(key+' '+ctx+' grid');
          checks++;
        }
      }
      return checks;
    }""")
    assert result == 48


def check_widths(page):
    page.goto(URL + "#HB6XF/expanded")
    page.locator("#compare").click()
    page.evaluate("document.querySelectorAll('details').forEach(x=>x.open=true)")
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 930})
        clipped = page.evaluate("""() => Array.from(document.querySelectorAll(
          'html,.intro,#arms,.totals,#comparison,#picker,#review,.identity,#steps,.scope,#matrix,'+
          '.cell,#raw,.sample,.body,pre,#study,#studyBody,.pair,.owners'
        )).filter(e=>e.clientWidth && e.scrollWidth>e.clientWidth+1)
          .map(e=>[e.id||e.className||e.tagName,e.scrollWidth,e.clientWidth])""")
        assert not clipped, (width, clipped)
    check_controls(page)


def interact(page, out):
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(URL + "#HB6XF/fixed")
    expect(page.locator(".hold")).to_be_visible()
    page.locator(".hold a").press("Enter")
    expect(page.locator("#steps [aria-current]")).to_have_attribute("data-step", "3")
    page.locator("#steps [aria-current]").press("ArrowLeft")
    expect(page.locator("#steps [aria-current]")).to_have_attribute("data-step", "2")
    expect(page.locator("#steps [aria-current]")).to_be_focused()
    page.go_back()
    expect(page.locator("#steps [aria-current]")).to_have_attribute("data-step", "3")
    page.locator("#search").fill("QTV67J")
    expect(page.locator("#people a")).to_have_count(1)
    page.locator("#search").press("Enter")
    expect(page.locator("#person")).to_have_text("HXY3F")
    page.locator("#arms [aria-current]").press("ArrowRight")
    expect(page.locator("#arms [aria-current]")).to_have_attribute("data-arm", "keep")
    expect(page.locator(".cell.optional")).to_have_count(1)
    page.locator("#people [aria-current]").press("ArrowUp")
    expect(page.locator("#person")).to_have_text("RCQ7")
    page.locator("#search").fill("not-an-id")
    expect(page.locator("#people a")).to_have_count(0)
    page.locator("#search").press("Escape")
    expect(page.locator("#people a")).to_have_count(12)
    page.set_viewport_size({"width": 320, "height": 810})
    page.locator("#selectPerson").select_option("LY38P")
    expect(page.locator("#person")).to_have_text("LY38P")
    page.locator("#previous").click()
    expect(page.locator("#person")).to_have_text("HB6XF")
    page.locator("#next").click()
    expect(page.locator("#person")).to_have_text("LY38P")
    page.locator("#raw summary").press("Enter")
    expect(page.locator("#raw pre")).to_be_visible()
    with page.expect_download() as info:
        page.locator("#export").click()
    download = info.value
    assert download.suggested_filename == "AccessRisk-LY38P-keep-2.md"
    text = download.path().read_text(encoding="utf-8")
    assert all(k in text for k in ("LY38P", "ER36P", "没有授权效力", "华东本人报价", "只读 12"))
    download.delete()
    page.goto(URL + "#invalid/unknown/999")
    expect(page.locator("#person")).to_have_text("HB6XF")
    expect(page.locator(".hold")).to_be_visible()
    page.set_viewport_size({"width": 780, "height": 1080})
    page.emulate_media(media="print")
    for key in ("HB6XF/fixed", "LY38P/expanded", "RCQ7/expanded/1", "HXY3F/keep"):
        page.goto(URL + "#" + key)
        expect(page.locator(".printNote")).to_be_visible()
        expect(page.locator("#matrix")).to_be_visible()
        expect(page.locator("#person")).to_have_text(key.split("/")[0])
        expect(page.locator(".tools")).to_be_hidden()
        expect(page.locator("#picker")).to_be_hidden()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    if out and page.context.browser.browser_type.name == "chromium":
        page.pdf(path=out / "scope-print.pdf", prefer_css_page_size=True, print_background=True)
    page.emulate_media(media="screen")


def screenshots(browser, out, engine):
    page = browser.new_page()
    for name, width, route in [
        ("contacts", 1280, "HB6XF/expanded/contacts"),
        ("duty-mobile", 375, "HB6XF/expanded/contacts"),
        ("hold", 1440, "HB6XF/fixed"),
        ("expanded", 1280, "HB6XF/expanded"),
        ("handoff", 1024, "LY38P/expanded"),
        ("midstep", 320, "RCQ7/expanded/1"),
        ("optional", 390, "HXY3F/keep"),
    ]:
        page.set_viewport_size({"width": width, "height": 920})
        page.goto("about:blank")
        page.goto(URL + "#" + route)
        expect(page.locator("#person")).to_have_text(route.split("/")[0])
        page.screenshot(path=out / f"scope-{engine}-{name}.png", full_page=True, caret="initial")
    page.close()


def main():
    global URL
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=URL)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    URL = args.url
    out = args.screenshots
    if out:
        out.mkdir(parents=True, exist_ok=True)
    archive = json.loads((WEB / "scope-data.js").read_text().split("=", 1)[1].strip().rstrip(";"))
    failures = []
    with sync_playwright() as pw:
        browser = getattr(pw, args.browser).launch()
        page = browser.new_page(service_workers="block")
        page.set_default_timeout(6500)
        page.on("pageerror", lambda error: failures.append(str(error)))
        page.on("console", lambda msg: failures.append(msg.text) if msg.type == "error" else None)
        page.goto(URL)
        expect(page.locator("main")).to_be_visible()
        assert page.evaluate("window.QUOTE_SCOPE") == archive
        for arm, checkpoints in (("fixed", 33), ("expanded", 36), ("keep", 36)):
            assert check_routes(page, arm) == [12, checkpoints]
            page.reload()
        contacts = json.loads(
            (WEB / "scope-contacts.js").read_text().split("=", 1)[1].strip().rstrip(";")
        )
        assert page.evaluate("window.QUOTE_CONTACTS") == contacts
        for uid, facts in contacts["people"].items():
            page.goto(URL + "#" + uid + "/expanded/contacts")
            expect(page.locator("#person")).to_have_text(uid)
            expect(page.locator(".duties")).to_be_visible()
            for arm, control in facts["arms"].items():
                row = page.locator(f".duties [data-check={arm}] td")
                values = [
                    "、".join("华东" if k == "A" else "华南" for k in control[v]) or "无"
                    for v in ("read", "edit")
                ]
                assert row.all_text_contents()[:2] == values
                assert (row.nth(2).inner_text() == "符合原范围") == (
                    control["read"] == facts["was"] == control["edit"]
                )
        page.locator("#contactReview summary").press("Enter")
        expect(page.locator(".duties")).not_to_be_visible()
        page.locator('#assumption a[href$="/contacts"]').click()
        expect(page.locator(".duties")).to_be_visible()
        check_widths(page)
        interact(page, out)
        assert not failures, failures[:5]
        if out:
            screenshots(browser, out, args.browser)
        browser.close()
    print(
        args.browser,
        "PASS: 105 checkpoints, 36 endpoints, 48 contexts, 36 directory outcomes, 16 widths, keys, export, print",
    )


if __name__ == "__main__":
    main()
