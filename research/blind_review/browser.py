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


def check_signing(page, width):
    page.set_viewport_size({"width": width, "height": 890})
    stats = page.evaluate(
        """async () => {
        const q = s => document.querySelector(s);
        const data = window.BLIND_REVIEW;
        const pace = navigator.userAgent.includes('AppleWebKit') && !navigator.userAgent.includes('Chrome/');
        const tick = async key => {
          if(pace) await new Promise(resolve=>setTimeout(resolve,125));
          history.replaceState(null, '', '#sign/'+key);
          dispatchEvent(new HashChangeEvent('hashchange'));
          fit();
        };
        function check(v,why) {
          if(!v) throw new Error(location.hash+' '+why);
        }
        function fit(){
          check(!q('main').hidden && !q('#signoff').hidden && q('#workspace').hidden && q('#metrics').hidden,'view');
          for(const e of [document.documentElement,...document.querySelectorAll('#signoff,.sheet,.votes,.reader,.decisionSheet,.voteBar,.signNav,.tablewrap')]) {
            check(e.scrollWidth<=e.clientWidth+1,'horizontal overflow '+e.className);
          }
        }
        const labels={sign:"同意签字",hold:"暂停核实",return:"退回修改"};
        const metrics={dossiers:0,reasons:0,choices:0,receipts:0};
        for(const [uid,card] of Object.entries(data.signoff.cases)){
          const r=data.cases.find(ch=>ch.id===uid);
          await tick(uid);
          check(!q('.signed')&&!q('.later')&&!q('.reader')&&q('#signPick').value===uid,'early disclosure');
          check(!q('#signoff').textContent.includes('错签'),'leaked verdict');
          check(q('.quote').textContent===r.memo,'memo');
          check(q('.stageList').querySelectorAll('li').length===1+r.plans.export.steps.length,'path');
          check(r.tickets.every(t=>q('.orderedDocs').textContent.includes(t)),'tickets');
          const details=q('.taskHelp');
          details.open=true;
          fit();
          details.open=false;
          for(const item of q('.voteBar').querySelectorAll('button')){
            item.click();
            check(q('.signed > p b').textContent===labels[item.dataset.vote],'selection');
            check(q('.signed .signline .tag').textContent===labels[card.reference],'reference');
            check(q('.signed').querySelectorAll('.reader').length===4,'vote count');
            metrics.choices++;
          }
          for(const [key,v] of Object.entries(card.votes)){
            const col=[...q('.votesGrid').children][v.arm==='snapshot'?0:1];
            const which=[...col.querySelectorAll('.reader')].find(el=>el.querySelector('span').textContent==='评审 '+key);
            check(which?.querySelector('p').textContent===v.reason,'reason');
            check(which.querySelector('.tag').textContent===labels[v.decision],'decision');
            metrics.reasons++;
          }
          fit();
          await tick(uid+'/full');
          check(!q('.signed')&&!q('.reader'),'stale reasons');
          check(document.querySelectorAll('.orderedDocs .later').length===r.receipts.length,'extra evidence');
          check(r.receipts.every(t=>q('.orderedDocs').textContent.includes(t)),'receipt content');
          check(q('#reveal').textContent.includes('四份'),'reveal');
          q('#reveal').click();
          check(q('.signed') && !q('.signed>p b'),'simulate no answer');
          metrics.dossiers++;
          metrics.receipts+=r.receipts.length;
          fit();
        }
        await tick('report');
        check(document.querySelectorAll('.indexCards a').length===25,'index');
        check(document.querySelectorAll('.docket table tbody tr').length===4,'matrix');
        check(q('.reviewTotal strong').textContent==='5 → 0','dual');
        return metrics;
        }"""
    )
    assert stats == {"dossiers": 25, "reasons": 100, "choices": 75, "receipts": 14}, stats
    return stats


def navigate_desk(page, url):
    page.goto(url + "#LF77")
    page.locator("#viewSign").click()
    expect(page.locator("#signPick")).to_have_value("LF77")
    page.locator(".docToggle a").last.click()
    expect(page.locator(".orderedDocs .later")).to_have_count(3)
    page.locator('[data-vote="return"]').press("Enter")
    expect(page.locator(".signed")).to_be_focused()
    page.locator("#signPick").select_option("T6S9F8")
    expect(page).to_have_url(url + "#sign/T6S9F8")
    expect(page.locator(".signed")).to_have_count(0)
    page.locator('.signNav a[href="#sign/report"]').click()
    expect(page.locator(".indexCards a")).to_have_count(25)
    page.locator('.indexCards a[href="#sign/SYR2EU/open"]').click()
    expect(page.locator(".signed .signline .tag")).to_have_text("暂停核实")
    page.go_back()
    expect(page.locator(".indexCards a")).to_have_count(25)
    page.locator("#viewStudy").click()
    expect(page.locator("#metrics")).to_be_visible()
    page.locator("#viewCases").click()
    expect(page.locator("#workspace")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")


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


def verify_queue(page, url, *, grid=True):
    """Compare every displayed lottery with the standard-library report."""
    import sys
    from fractions import Fraction

    sys.path.insert(0, str(WEB.parent))
    from research.blind_review.signoff.queue_study import settings

    page.goto(url + "#sign/report")
    page.locator(".queueInvite a").click()
    expect(page.locator("#quota")).to_have_value("9")
    page.locator("#plusSlot").click()
    expect(page).to_have_url(url + "#sign/queue/10")
    page.locator("#quota").press("ArrowLeft")
    expect(page.locator("#quotaValue")).to_have_text("9 份")
    page.locator("#noticeLoss").select_option("LF77")
    expect(page).to_have_url(url + "#sign/queue/9/LF77")
    expect(page.locator(".queueLine strong").first).to_have_text("0.94")
    expect(page.locator(".queueLine .oddsLabel b").first).to_have_text("5.9%")
    page.locator(".drillDown summary").first.click()
    page.locator(".drillDown summary").last.click()
    expect(page.locator("#signalExample")).to_contain_text("17 种")
    expect(page.locator("#personOdds tr").first).to_contain_text("5.9%")
    for w in (1440, 1024, 940, 839, 721, 720, 620, 570, 430, 390, 383, 360, 320):
        page.set_viewport_size({"width": w, "height": 840})
        assert page.evaluate(
            """() => [...document.querySelectorAll(
            'html, .queueControls, .sheet, .queueLine, .queueSamples, .drillDown details'
            )].every(e=>e.scrollWidth<=e.clientWidth+1)"""
        ), w
    if grid:
        actual = page.evaluate("""() => {
          const result=[], pick=document.querySelector('#noticeLoss'),
            range=document.querySelector('#quota');
          for (const o of pick.options) {
            pick.value=o.value;
            for (let i=0;i<=25;i++) {
              range.value=i;
              range.dispatchEvent(new Event("input"));
              const orders={};
              for(const row of document.querySelectorAll(".queueLine")){
                orders[row.dataset.order]=[Number(row.dataset.ways),
                  row.dataset.freq.split(",").map(Number),
                  Number(row.querySelector("strong").textContent),
                  row.querySelector(".oddsLabel b").textContent];
              }
              result.push([i,pick.value||null,orders]);
            }
          }
          return result;
        }""")
        count = 0
        for computed, (slots, missed, expected) in zip(actual, settings(), strict=True):
            assert computed[:2] == [slots, missed]
            assert list(computed[2]) == list(expected)
            for key, item in expected.items():
                draws, counts, mean, text = computed[2][key]
                assert draws == item["draws"]
                assert [str(Fraction(i, draws)) for i in counts] == item["pmf"]
                assert abs(mean - float(Fraction(item["mean"]))) <= 0.00501
                chance = 100 * float(Fraction(item["all"]))
                if text.startswith("不足"):
                    assert 0 < chance < 0.1
                elif text.startswith("超过"):
                    assert 99.9 < chance < 100
                else:
                    assert abs(float(text.removesuffix("%")) - chance) <= 0.05001
                count += 1
        assert count == 1040
        print(count, "displayed policies match exact distributions", flush=True)
    page.locator(".queueSamples a").first.click()
    expect(page).to_have_url(url + "#sign/queue/12")
    expect(page.locator('[data-order="change"] strong')).to_have_text("3")
    page.locator(".drillDown a[href='#sign/T6S9F8/open']").click()
    expect(page.locator(".signed")).to_be_visible()
    page.go_back()
    expect(page.locator("#quota")).to_have_value("12")
    page.goto(url + "#sign/queue/999/UNKNOWN")
    expect(page.locator("#quota")).to_have_value("9")
    expect(page.locator("#noticeLoss")).to_have_value("")


def verify_reference(page, url):
    """Rescore all distinct shared-error counts with fixed dual signatures."""
    page.goto(url + "#sign/report")
    page.locator(".refInvite a").click()
    expect(page.locator("#changedTruth")).to_have_value("2")
    expect(page.locator("#refNet")).to_have_text("补看回执后，多判对 1 份")
    page.locator("#changedTruth").select_option("3")
    expect(page.locator("#refNet")).to_have_text("补看回执后，少判对 1 份")
    page.locator("#steadyTruth").select_option("20")
    expect(page).to_have_url(url + "#sign/reference/3/20")
    expect(page.locator("#snapshotScore .countErrors")).to_have_text("误签 22 · 误拦 0")
    expect(page.locator("#supplementedScore .countErrors")).to_have_text("误签 20 · 误拦 3")
    page.reload()
    expect(page.locator("#refNet")).to_have_text("补看回执后，少判对 1 份")
    page.locator(".refExplain summary").click()
    for width in (1440, 1024, 911, 910, 841, 751, 750, 480, 390, 360, 320):
        page.set_viewport_size({"width": width, "height": 915})
        assert page.evaluate(
            """() => [...document.querySelectorAll(
              'html, .refSettings label, .sheet, .scoreBand, .pairGrid, .pairGrid i, .refExplain details'
            )].every(e=>e.scrollWidth<=e.clientWidth+1)"""
        ), width
    rows = page.evaluate("""() => {
      const q=s=>document.querySelector(s), a=q('#changedTruth'), b=q('#steadyTruth'), checks=[];
      const vector=sel=> {
        const band=q(sel), cells=band.querySelectorAll("i");
        return [[...cells].map(el=>el.textContent||".").join(""),
                band.querySelector(".countErrors").textContent, band.querySelector(".decisions").textContent];
      };
      for (const x of a.options) {
        a.value=x.value;
        for (const y of b.options) {
          b.value=y.value;
          b.dispatchEvent(new Event("input"));
          checks.push([q("#refNet").textContent,vector("#snapshotScore"),vector("#supplementedScore")]);
        }
      }
      return checks;
    }""")
    assert len(rows) == 126
    for x in range(6):
        for y in range(21):
            # The export passes every proposal. The supplement stops only the first five.
            reference = [True] * x + [False] * (5 - x) + [False] * y + [True] * (20 - y)
            expected = []
            for decisions in [[True] * 25, [False] * 5 + [True] * 20]:
                strip = "".join(
                    "." if want == got else "−" if want else "×"
                    for want, got in zip(reference, decisions, strict=True)
                )
                expected.append(
                    [
                        strip,
                        f"误签 {strip.count('×')} · 误拦 {strip.count('−')}",
                        f"{strip.count('.')} / 25",
                    ]
                )
            delta = expected[1][0].count(".") - expected[0][0].count(".")
            lead = f"补看回执后，{'多' if delta > 0 else '少'}判对 {abs(delta)} 份"
            assert rows[21 * x + y] == [lead, *expected], (x, y)
    page.locator(".refExamples a").first.click()
    expect(page.locator("#refNet")).to_contain_text("多判对 5 份")
    expect(page.locator(".caseRefs a")).to_have_count(5)
    page.locator('.caseRefs a[href="#sign/LF77/open"]').click()
    expect(page.locator(".signed")).to_be_visible()
    page.go_back()
    expect(page.locator("#refNet")).to_contain_text("多判对 5 份")
    page.goto(url + "#sign/reference/0.3/21")
    expect(page.locator("#changedTruth")).to_have_value("0")
    expect(page.locator("#steadyTruth")).to_have_value("0")
    print("126 paired reference settings matched, including shared errors", flush=True)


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
        verify_reference(page, url)
        verify_queue(page, url)
        for w in (1440, 390, 320):
            print(args.browser, w, validate_all(page, w), flush=True)
            print(args.browser, w, check_signing(page, w), flush=True)
        for w in (1440, 1024, 841, 840, 680, 540, 390, 320):
            interact(page, url, w)
            navigate_desk(page, url)
        browser.close()
    assert not failures, failures[:8]
    print("All case views, filters, search and history checks passed.")


if __name__ == "__main__":
    main()
