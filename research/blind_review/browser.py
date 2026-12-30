"""Walk all public cases, posted checkpoints, single omissions and follow-up scopes."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[2] / "web"
REMOTE = "https://bryanxu3.github.io/AccessRisk/blind.html"
TIMEOUT = 8000


def validate_all(page, width):
    page.set_viewport_size({"width": width, "height": 930})
    stats = page.evaluate(
        """async () => {
        const q = s => document.querySelector(s);
        const next = () => new Promise(resolve => setTimeout(resolve,0));
        const pace = navigator.userAgent.includes('AppleWebKit') && !navigator.userAgent.includes('Chrome/');
        const tally = {people:0,readbacks:0,receipts:0,restricted:0};
        function check(flag, text) {
          if(!flag) throw new Error(location.hash + ' ' + text);
        }
        async function checkView(hash, id, label){
          // Keep repeated history updates at a rate WebKit supports.
          if(pace) await new Promise(resolve=>setTimeout(resolve,125));
          history.replaceState(null, '', '#' + hash);
          dispatchEvent(new HashChangeEvent('hashchange'));
          check(!q('main').hidden && !q('#workspace').hidden, 'missing view');
          check(q('.identity code')?.textContent === id, 'wrong person');
          check(q('.tabs [aria-current]')?.textContent === label, 'wrong tab');
          check(document.documentElement.scrollWidth <= innerWidth, 'horizontal overflow');
          check(q('#record').scrollWidth <= q('#record').clientWidth + 1,'record overflow');
        }
        for (const r of window.BLIND_REVIEW.cases) {
          const id=r.id;
          await checkView(id, id, '方案对照');
          check(q('.export strong').textContent==='只看工单','comparison');
          check(q('.receipts strong').textContent==='核对回执','comparison');
          await checkView(id+'/facts', id, '业务材料');
          check(r.judgments.every(j=>q('.content').innerText.includes(j.reason)),'missing reason');
          check(q('.quote').textContent===r.memo,'memo');
          check(q('.tickets') || !r.tickets.length,'no business tickets');
          for (const m of ['export','receipts']) {
            for (const [pass,run] of r.observed[m].entries()){
              for(const raw of run){
                await checkView(id+'/evidence/'+m+'/'+raw.step+'/'+pass,id,'账号实测');
                check(JSON.stringify(JSON.parse(q('pre').textContent))===JSON.stringify(raw),'raw capture');
                check(document.querySelectorAll('.probe tbody tr').length===(raw.probe?.samples.length||0), 'wrong samples');
                tally.readbacks++;
              }
            }
          }
          for (const [i,d] of r.deletions.entries()) {
            await checkView(id+'/missing/'+d.id,id,'漏件试验');
            check(q('.quote').textContent===r.receipts[i], 'receipt');
            check(q('.side.receipts .tag').innerText==='暂缓','guard did not hold');
            tally.receipts++;
          }
          if(r.pending) for(const mode of ['boards','sales']){
            await checkView(id+'/limit/'+mode,id,'部分整改');
            check(document.querySelectorAll('.changes li').length===r.pending[mode].steps.length,'changes');
            check(q('.content').innerText.includes('待审'),'no follow-up');
            tally.restricted++;
          }
          tally.people++;
          await next();
        }
        return tally;
        }"""
    )
    assert stats == {"people": 48, "readbacks": 272, "receipts": 28, "restricted": 24}, stats
    return stats


def interact(page, url, width):
    page.set_viewport_size({"width": width, "height": 840})
    page.goto(url + "#LF77")
    expect(page.locator(".export .bad")).to_have_text("误撤 2 项")
    expect(page.locator(".receipts .good")).to_have_text("可安全处理")
    page.locator(".tabs a[href$='/missing']").click()
    expect(page.locator(".quote")).to_contain_text("XKF2M")
    page.locator(".steps a").first.click()
    expect(page.locator(".quote")).to_contain_text("AD2W9V")
    page.locator("#metrics [data-filter=open]").click()
    expect(page.locator(".tabs [aria-current]")).to_have_text("部分整改")
    expect(page.locator("#total")).to_have_text("12")
    page.locator("#reset").click()
    page.locator("#search").fill("XKF2M")
    expect(page.locator("#list a")).to_have_count(1)
    page.locator("#search").press("Enter")
    expect(page.locator(".identity")).to_contain_text("LF77")
    page.locator("#filter").select_option("idle")
    expect(page.locator("#list a")).to_have_count(2)
    page.locator("#list a").first.click()
    page.locator("summary").first.click()
    expect(page.locator("#record details")).to_contain_text("会误撤")
    page.locator("#search").fill("cannot-match")
    expect(page.locator(".empty")).to_be_visible()
    page.locator("#reset").click()
    expect(page.locator("#list a")).to_have_count(48)
    page.locator("#viewStudy").click()
    expect(page.locator("#outcomeTable tbody tr")).to_have_count(6)
    page.locator('#outcomeTable a[href="#LF77/evidence/receipts/1"]').click()
    expect(page.locator(".probe tbody tr").first).to_contain_text("403")
    page.locator(".tools .controls").last.locator("a").last.click()
    expect(page).to_have_url(url + "#LF77/evidence/receipts/1/1")
    page.go_back()
    expect(page).to_have_url(url + "#LF77/evidence/receipts/1")
    page.goto(url + "#unknown/abc")
    expect(page.locator(".identity")).to_contain_text("LF77")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--browser", choices=("chromium", "webkit", "chrome"), default="chromium")
    cli.add_argument("--published", action="store_true")
    args = cli.parse_args()
    url = REMOTE if args.published else (WEB / "blind.html").as_uri()
    failures = []
    with sync_playwright() as engine:
        browser = (
            engine.chromium.launch(channel="chrome")
            if args.browser == "chrome"
            else getattr(engine, args.browser).launch()
        )
        page = browser.new_page(service_workers="block")
        page.set_default_timeout(TIMEOUT)
        page.set_default_navigation_timeout(45000)
        page.on("pageerror", lambda error: failures.append(str(error)))
        page.on("console", lambda msg: failures.append(msg.text) if msg.type == "error" else None)
        page.goto(url)
        expect(page.locator("main")).to_be_visible()
        # Comparing the loaded JS object with the archive also catches stale deployments.
        actual = page.evaluate("window.BLIND_REVIEW")
        expected = json.loads(
            (WEB / "blind-data.js")
            .read_text(encoding="utf-8")
            .removeprefix("window.BLIND_REVIEW = ")
            .removesuffix(";\n")
        )
        assert actual == expected
        for w in (1440, 390, 320):
            print(args.browser, w, validate_all(page, w), flush=True)
        for w in (1440, 1024, 841, 840, 680, 540, 390, 320):
            interact(page, url, w)
        browser.close()
    assert not failures, failures[:8]
    print("All case views, filters, search and history checks passed.")


if __name__ == "__main__":
    main()
