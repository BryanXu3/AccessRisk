"""Compare the ten exit narratives and every region cell with archived native observations."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
WEB = HERE.parents[2] / "web"
WIDTHS = (320, 350, 375, 390, 430, 520, 560, 615, 726, 768, 840, 841, 930, 1024, 1280, 1440)


def routes(page, url):
    page.goto(url + "#closed")
    context = json.loads((HERE / "results.json").read_text())
    assert page.evaluate("window.SHIFT_RESULTS.paths") == context["paths"]
    result = page.evaluate(
        """paths => {
          const el=s=>document.querySelector(s);
          const check=(expr,msg)=>{if(!expr)throw Error(location.hash+' '+msg)};
          const go=hash=>{
            history.replaceState(null,'','#'+hash);
            dispatchEvent(new HashChangeEvent('hashchange'));
          };
          let cells=0,steps=0;
          for (const [key,entry] of Object.entries(paths)) {
            const seen=s=>[...s.orders.read,...s.dashboards];
            const start=seen(entry.track[0]);
            const last=entry.track.length-1;
            for (const i of [...entry.track.keys(),null]) {
              go(key+(i===null?'':'/'+i));
              const index=i??last;
              check(el('aside [aria-current]').hash==='#'+key,'scenario');
              check(el('#steps [aria-current]').hash==='#'+key+'/'+index,'selected step');
              check(el('#flag').dataset.status===entry.decision,'verdict');
              const current=entry.track[index],visible=seen(current);
              for(const [j,right] of ['A.self','A.pool','A.peer','A.view',
                'B.self','B.pool','B.peer','B.view'].entries()) {
                const was=start.includes(right), now=visible.includes(right);
                const expect=now?(!was?'重开':entry.decision==='hold'&&index===last?'待核':'可见'):
                   (was?'已收回':'—');
                check(document.querySelectorAll('#cells td')[j].textContent===expect,right);
                if(i!==null) cells++;
              }
              if (key==='refresh') check(el('#other').textContent===(index===last?'中途获批':'待审批'),'new approval');
              check(el('#raw').textContent.includes('恢复前重读')===(!!entry.retry&&index===last),'resume');
              if(i!==null) steps++;
            }
          }
          return [steps,cells];
        }""",
        context["paths"],
    )
    assert result == [23, 184]
    expect(page.locator("aside a")).to_have_count(10)
    page.locator("aside a[href='#restore']").click()
    expect(page.locator("#cells td.stale")).to_have_count(3)
    page.locator("#steps a").nth(1).press("Enter")
    expect(page.locator("#steps [aria-current]")).to_be_focused()
    expect(page.locator("#cells td.stale")).to_have_count(2)
    page.locator("#contrast").click()
    expect(page.locator("#cells td.closed")).to_have_count(3)
    page.go_back()
    expect(page.locator("#cells td.stale")).to_have_count(2)
    page.locator(".skip").press("Enter")
    expect(page.locator("#story")).to_be_focused()
    assert page.url.endswith("#restore/1")
    page.locator("#evidence summary").press("Enter")
    expect(page.locator("#raw")).to_be_visible()
    page.locator("#evidence summary").press("Enter")
    page.evaluate("dispatchEvent(new Event('beforeprint'))")
    expect(page.locator("#raw")).to_be_visible()
    page.evaluate("dispatchEvent(new Event('afterprint'))")
    expect(page.locator("#raw")).not_to_be_visible()


def displays(page, url, out, engine):
    page.goto(url + "#restore")
    page.evaluate("document.querySelectorAll('details').forEach(e=>e.open=true)")
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 914})
        for name in ("restore", "refresh", "incomplete", "drift"):
            page.locator(f"aside a[href='#{name}']").click()
            expect(page.locator("aside [aria-current]")).to_have_attribute("href", "#" + name)
            wide = page.evaluate("""() => [...document.querySelectorAll(
              'html,.frame,.desk,.matrix,#steps,.ledger,th,td,dl,.tools,aside,#decision-note'
            )].filter(x=>x.clientWidth && x.scrollWidth>x.clientWidth+1)
               .map(x=>[x.tagName,x.id,x.scrollWidth,x.clientWidth])""")
            assert not wide, (width, name, wide)
    # WebKit's screenshot helper injects a temporary stylesheet. Keep the screenshot
    # surface separate from the strict, unmodified page used for console/CSP checks.
    capture = page.context.browser.new_page() if out else None
    for name, width in (("restore", 1366), ("closed", 1440), ("refresh", 390), ("drift", 320)):
        page.goto(url + "#" + name)
        page.evaluate("document.querySelectorAll('details').forEach(e=>e.open=false)")
        page.set_viewport_size({"width": width, "height": 920})
        expect(page.locator("aside [aria-current]")).to_have_attribute("href", "#" + name)
        if capture:
            capture.set_viewport_size({"width": width, "height": 920})
            capture.goto(url + "#" + name)
            expect(capture.locator("aside [aria-current]")).to_have_attribute("href", "#" + name)
            capture.screenshot(
                path=out / f"shift-{engine}-{name}.png", full_page=True, caret="initial"
            )
    if capture:
        capture.close()
    page.set_viewport_size({"width": 790, "height": 1080})
    page.emulate_media(media="print")
    expect(page.locator("aside")).to_be_hidden()
    expect(page.locator("#print")).to_be_hidden()
    expect(page.locator("#cells")).to_be_visible()
    if out and engine == "chromium":
        page.pdf(path=out / "shift-end.pdf", format="A4", print_background=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    cli.add_argument("--url", default=(WEB / "shift-end.html").as_uri())
    cli.add_argument("--screenshots", type=Path)
    args = cli.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True, parents=True)
    errors = []
    with sync_playwright() as p:
        browser = getattr(p, args.browser).launch()
        page = browser.new_page(service_workers="block", offline=args.url.startswith("file:"))
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.set_default_timeout(7000)
        routes(page, args.url)
        displays(page, args.url, args.screenshots, args.browser)
        assert not errors, errors[:3]
        browser.close()
    print(args.browser, "PASS 10 exits, 23 checkpoints, 184 cells, 16 widths, keys and print")


if __name__ == "__main__":
    main()
