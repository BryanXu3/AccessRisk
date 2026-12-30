"""Exercise the shipped study in Chromium or WebKit, including the full calendar grid."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import Error, expect, sync_playwright

HERE = Path(__file__).resolve().parent
URL = (HERE.parents[1] / "web" / "settle.html").as_uri()
WIDTHS = [320, 360, 390, 440, 580, 581, 640, 725, 768, 940, 1024, 1280, 1512]
ENUMERATE = """() => {
 const variants = [];
 const data = window.TERM_CONTROLS;
 for (let a=0;a<7;a++) for (let b=a+1;b<=7;b++) {
   for (const job of Object.keys(data.duties)) variants.push([a,b,job]);
 }
 const fields=['schedules_with_gaps','days_with_gaps','missing_right_days',
    'schedules_with_excess','days_with_excess','excess_right_days'];
 const metrics = [0,1,2].map(()=>Object.fromEntries(fields.map(k=>[k,0])));
 let pairs=0;
 for(let i=0;i<variants.length;i++) for(let j=i;j<variants.length;j++) {
   const x=variants[i], y=variants[j];
   const days=estimateWeek([x,y],data.duties);
   const counts=[[0,0],[0,0],[0,0]];
   for(let d=0;d<7;d++) {
     for(let m=0;m<3;m++) {
       const r=days[d][m];
       const required=new Set([x,y].flatMap(([a,b,t])=>d>=a&&d<b?data.duties[t]:[]));
       if(required.size!==r.required.length||r.required.some(k=>!required.has(k))) throw Error("timing");
       for (const [idx,key] of ['missing','extra'].entries()){
         const n=r[key].length;
         if(n) counts[m][idx] += 1;
         metrics[m][fields[idx*3+2]] += n;
       }
     }
   }
   counts.forEach((pair,m)=>pair.forEach((days,idx)=>{
     metrics[m][fields[idx*3+1]]+=days;
     metrics[m][fields[idx*3]]+=Number(days>0);
   }));
   pairs++;
 }
 return {pairs,metrics};
}"""


def fit(page):
    for w in WIDTHS:
        page.set_viewport_size({"width": w, "height": 900})
        assert page.evaluate("""() => document.documentElement.scrollWidth <= innerWidth + 1 &&
        [...document.querySelectorAll('article, .chart, .cell, #planning, .sub, .intro, .label')]
        .every(e => !e.clientWidth || e.scrollWidth <= e.clientWidth + 1)"""), (page.url, w)
    page.set_viewport_size({"width": 1280, "height": 860})


def test_views(page):
    page.goto(URL)
    expect(page.locator("#matrix .cell")).to_have_count(72)
    expect(page.locator("#readout")).to_contain_text("403")
    fit(page)
    page.locator("#follow").click()
    expect(page.locator("#readout")).to_contain_text("连续两次符合预期")
    page.locator('[data-arm="add_team"][data-offset="0"]').click()
    expect(page.locator("#readout")).to_contain_text("404")
    page.locator("#sample").select_option("5")
    page.wait_for_url("**#probe/add_team/5/0")
    page.reload()
    expect(page.locator("#sample")).to_have_value("5")
    page.locator("#next").click()
    page.wait_for_url("**#probe/add_team/5/1")
    page.go_back()
    expect(page.locator("#readout")).to_contain_text("结果不确定")
    raw = json.loads((HERE / "settling.json").read_text())
    cells = page.locator("#matrix .cell").evaluate_all(
        "(cells)=>cells.map(c=>[c.dataset.arm, +c.dataset.offset,+c.textContent])"
    )
    for key, offset, value in cells:
        wanted = key in {"add_team", "add_direct", "keep_team"}
        rows = [r for rnd in raw["rounds"] for r in rnd if r["arm"] == key]
        samples = [[*r["series"], r["terminal"]][offset] for r in rows]
        assert len(rows) == 6 and value == sum(
            s["listed"] is wanted and s["get"] == (200 if wanted else 403) for s in samples
        )
    page.locator("#to-days").click()
    expect(page.locator("#day-info")).to_contain_text("误撤了查看看板")
    fit(page)
    assert page.locator("#week button").count() == 21
    page.locator("#week button").nth(10).click()
    expect(page.locator("#day-info")).to_contain_text("多留了本人报价")
    page.reload()
    expect(page.locator("#day-info")).to_contain_text("多留了本人报价")
    page.locator("[data-case=renew]").click()
    expect(page.locator("#week .c-ok")).to_have_count(21)
    page.locator("#planning select").nth(3).select_option("view")
    expect(page.locator("#week .c-unknown")).to_have_count(4)
    page.locator("#planning select").nth(1).select_option("6")
    expect(page.locator("#planning select").nth(2)).to_have_value("7")
    page.locator("#planning select").nth(5).select_option("1")
    expect(page.locator("#planning select").nth(4)).to_have_value("0")
    totals = page.evaluate(ENUMERATE)
    calendar = json.loads((HERE / "calendar.json").read_text())
    assert totals["pairs"] == calendar["schedules"] == 3570
    assert totals["metrics"] == [
        calendar["policies"][k] for k in ("remove_on_expiry", "wait_for_last", "review_active")
    ]
    page.goto(URL + "#days/0/8/both/1/7/unknown")
    expect(page.locator("#day-info")).to_contain_text("误撤了查看看板")
    page.goto(URL + "#probe/constructor/-2/99")
    expect(page.locator("#readout")).to_contain_text("403")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--webkit", action="store_true")
    cli.add_argument("--chrome", action="store_true")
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
        page = browser.new_page(offline=True)
        errors = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.set_default_timeout(5000)
        test_views(page)
        assert not errors, errors
        print(f"{browser.version}: 72 samples, 3,570 schedules, {len(WIDTHS)} widths")
        browser.close()
