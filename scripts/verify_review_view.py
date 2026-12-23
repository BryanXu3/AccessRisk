"""Exercise the read-only replay in local Chrome without starting a service."""

from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    errors = []
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1360, "height": 940}, offline=True)
        page.on("pageerror", lambda error: errors.append(str(error)))

        def check_layout(view):
            assert "undefined" not in page.locator("body").inner_text(), view
            assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"), view

        url = (Path(__file__).resolve().parents[1] / "web/review.html").as_uri()
        requests = []
        page.on("request", lambda request: requests.append(request.url))
        page.goto(url + "#v3-first")
        assert page.locator("#summary b").all_text_contents() == ["0", "4", "1", "3"]
        assert page.inner_text("#caseTitle") == "访问 05"
        assert page.inner_text("#cutoff") == "取证截止 +2792 ms"
        assert "仅至 -2602 ms" in page.inner_text(".basis")
        assert "本次查询记录 · +2718 ms 可见" in page.inner_text(".reading")
        page.locator(".moment[data-kind=coverage]").last.click()
        assert "角色分配、成员关系 · -526 ms 可见" in page.inner_text(".reading")
        page.locator("#cases details").last.locator("summary").click()
        assert "alignment.json#/cases/4/revisions/0" in page.inner_text("#location")
        assert "postgres-native.json#/cases/4" in page.inner_text("#location")
        audit = page.inner_text("#audit-digest")
        initial_digest = page.inner_text("#digest")
        assert len(audit) == 64
        page.click("#last")
        assert page.inner_text("#audit-digest") == audit
        assert page.inner_text("#digest") != initial_digest
        assert "alignment.json#/cases/4/revisions/1" in page.inner_text("#location")
        page.locator("#cases details").last.locator("summary").click()
        assert page.inner_text("#cutoff") == "取证截止 +4866 ms"
        assert "-2602 ms → +2792 ms" in page.inner_text(".basis")
        assert "-507 ms 退组，记录在 +4860 ms 才可见" in page.inner_text(".basis")
        assert "权限探针、数据库审计、应用回执均沿用首次取证记录" in page.inner_text(".basis")
        assert page.locator("#summary b").all_text_contents() == ["1", "5", "1", "1"]
        check_layout("ar")
        for width in (1360, 375, 320):
            page.set_viewport_size({"width": width, "height": 940})
            page.click("#last")
            assert "+720 ms 入组" in page.inner_text("#decision")
            assert page.is_visible("#drift-lab-link")
            assert page.locator(".moment code").all_text_contents() == [
                "-507 ms",
                "-41 ms",
                "0 ms",
                "+2 ms",
                "+2792 ms",
                "+2792 ms",
            ]
            page.locator('.moment[data-kind="withdrawal"]').click()
            assert "其他授权路径" in page.inner_text(".reading")
            assert "成员关系 · +4860 ms 可见" in page.inner_text(".reading")
            assert page.locator(".moment[aria-pressed=true]").count() == 1
            page.click("#version-compare summary")
            assert page.locator(".diff-changed").count() == 2
            assert page.locator(".diff-table tbody tr").all_inner_texts() == [
                "研判结论\t证据不足\t权限偏差\n有变化",
                "IAM 授权\t未知\t未找到有效路径\n有变化",
                "数据库访问结果\t读取成功\t读取成功",
                "数据库角色权限\t允许\t允许",
            ]
            check_layout(f"version-compare-{width}")
            page.click("#first")
            assert "证据不足" in page.inner_text("#decision")
            assert page.url.endswith("#v3-first")
            page.reload()
            for token in ("退组", "finance-", "复核依据", "+4860 ms", "+4866 ms", "+720 ms"):
                assert token not in page.inner_text("#cases"), token
            assert page.locator('.moment[data-kind="withdrawal"]').count() == 0
            assert "其他授权路径" not in page.inner_text(".reading")
            assert page.locator(".moment[aria-pressed=true] code").inner_text() == "0 ms"
            assert "未找到有效路径" not in page.inner_text("#cases")
            assert page.locator("#version-diff tr").count() == 0
            assert not page.is_visible("#version-compare")
            assert not page.is_visible("#drift-lab-link")
            assert page.is_disabled("#filter")
            check_layout(f"first-version-{width}")
        page.set_viewport_size({"width": 1360, "height": 940})
        page.click("#last")
        page.click("#drift-lab-link")
        assert page.url.endswith("/drift-lab.html#native")
        assert page.locator("#scenario-title").inner_text() == "原始记录"
        page.go_back()
        assert page.is_visible("#cases")
        page.select_option("#filter", "changed")
        assert page.locator("#list .entry").count() == 2
        page.select_option("#filter", "unknown")
        assert page.inner_text("#caseTitle") == "finance-unbound"
        assert "缺少应用回执" in page.inner_text(".basis")
        assert not page.is_visible("#drift-lab-link")
        page.click("#first")
        assert page.url.endswith("#v3-first/07")
        page.reload()
        assert page.inner_text("#caseTitle") == "访问 07"
        assert "缺少应用回执" in page.inner_text(".basis")
        assert "finance-" not in page.inner_text("#cases")
        page.click("#last")
        assert "证据不足" in page.inner_text("#decision")
        assert page.locator(".diff-changed").count() == 1
        assert page.locator(".diff-table tbody tr").nth(2).locator("td").all_text_contents() == [
            "未知",
            "未知",
        ]
        page.select_option("#filter", "all")
        for i in range(8):
            page.locator("#list .entry").nth(i).click()
            for btn in ("#first", "#last"):
                page.click(btn)
                assert "undefined" not in page.inner_text("#decision")
        page.click("#shared")
        assert page.locator("#session-stats b").all_text_contents() == ["2", "6", "4", "2"]
        assert "duplicate_audit" in page.inner_text("#attribution")
        page.locator("#slots .entry").nth(3).click()
        assert "missing_audit" in page.inner_text("#attribution")
        check_layout("shared")
        page.set_viewport_size({"width": 375, "height": 812})
        check_layout("shared-mobile")
        page.set_viewport_size({"width": 1360, "height": 940})
        page.click("#lanl")
        active_budget = page.locator("#budget-options [aria-pressed=true]")
        assert active_budget.inner_text() == "100"
        assert page.locator("#totals b").all_text_contents() == ["19,094,100", "700", "57", "4.24%"]
        check_layout("lanl")
        page.click("#reference")
        assert "100.00%" in page.inner_text("#day")
        page.click("#holdout")
        page.locator("#days .day").nth(5).click()
        assert "1.52%" in page.inner_text("#day")

        def check_budget(budget, partition, day):
            page.locator(f'#budget-options button[value="{budget}"]').click()
            assert active_budget.inner_text() == str(budget)
            assert page.locator(f"#{partition}").get_attribute("aria-pressed") == "true"
            assert page.locator("#day h2").inner_text() == f"第 {day} 天 · 名单构成"
            assert page.locator("#day h3").inner_text() == f"每日预算各 {budget} 个"
            part, all_days = page.evaluate(
                """([budget, partition]) => {
                    const {partitions, daily} = window.reviewSnapshot.budgets[budget];
                    return [partitions[partition], daily.filter(d => d.partition === partition)];
                }""",
                [budget, partition],
            )
            counts = f"{part['fixed_selected']:,}"
            if part["fixed_selected"] != part["rolling_selected"]:
                counts += f" / {part['rolling_selected']:,}"
            assert page.locator("#totals b").all_text_contents() == [
                f"{part['events']:,}",
                counts,
                f"{part['shared_selected']:,}",
                f"{part['pooled_jaccard']:.2%}",
            ]
            progress = page.locator("#days progress").evaluate_all(
                "(bars) => bars.map(bar => [bar.value, bar.max])"
            )
            assert progress == [[d["shared_selected"], budget] for d in all_days]
            selected = next(d for d in all_days if d["day"] == day)
            assert page.locator("#days [aria-pressed=true] span").inner_text() == f"第 {day} 天"
            for baseline in ("fixed", "rolling"):
                reasons = page.locator(f"#{baseline}-only .queue-reasons strong")
                assert reasons.all_text_contents() == [
                    str(selected[f"{baseline}_only_ineligible"]),
                    str(selected[f"{baseline}_only_below_cut"]),
                ]

        for budget in (25, 50, 100, 200, 500):
            check_budget(budget, "holdout", 27)

        page.click("#reference")
        page.locator("#days .day").nth(5).click()
        check_budget(25, "reference", 13)
        page.set_viewport_size({"width": 320, "height": 812})
        check_budget(500, "reference", 13)
        assert page.locator("#totals b").nth(1).inner_text() == "7,000 / 6,900"
        assert "400（空余 100 个）" in page.inner_text("#day")
        shared = int(page.locator("#days [aria-pressed=true] b").inner_text())
        assert f"÷ {500 + 400 - shared} 个不同项" in page.inner_text("#day")
        check_layout("lanl-small")
        page.click("#v3")
        page.locator("#list .entry").first.click()
        check_layout("ar-small")
        page.set_viewport_size({"width": 1360, "height": 940})

        page.click("#routing")
        assert page.url.endswith("#routing")
        assert page.is_hidden("#cases")
        routing = page.evaluate("window.reviewSnapshot.routing")
        assert page.inner_text("#routing-model") == routing["model"]
        sources = {
            "database": "数据库审计",
            "authorization": "授权证据",
            "identity": "身份映射",
            "catalog": "资产目录",
        }
        statuses = {
            "observed": "已取得",
            "unavailable": "来源不可用",
            "invalid": "记录无效",
            "source_request_failed": "来源请求失败",
            "error": "选源失败",
        }
        for set_key, size in (("native", 2), ("original", 16), ("supplemental", 24)):
            tab = page.locator(f'#routing-sets button[value="{set_key}"]')
            tab.click()
            assert tab.get_attribute("aria-pressed") == "true"
            items = routing["sets"][set_key]
            assert len(items) == page.locator("#routing-case option").count() == size
            for strategy in ("keyword", "agent", "keyword_first", "agent_first"):
                panel = page.locator(f'#routing-summary [data-strategy="{strategy}"]')
                for key in ("exact", "grounded"):
                    count = sum(item["results"][strategy][key] for item in items)
                    assert panel.locator(f".{key}").inner_text() == f"{count}/{size}"
            for i, item in enumerate(items):
                page.select_option("#routing-case", index=i)
                assert page.locator("#routing-question").text_content() == item["question"]
                for strategy, result in item["results"].items():
                    trace = page.locator(f'#routing-traces [data-strategy="{strategy}"]')
                    assert trace.locator(".routing-flags span").all_text_contents() == [
                        "答案一致" if result["exact"] else "答案不一致",
                        "有据" if result["grounded"] else "证据不足",
                    ]
                    assert trace.locator(".routing-counts").inner_text() == (
                        f"查源 {result['source_calls']} 次 · 模型调用 {result['model_calls']} 次"
                    )
                    assert trace.locator(".routing-steps li").count() == max(
                        1, len(result["trace"])
                    )
                    assert trace.locator(".routing-steps strong").all_text_contents() == [
                        f"{sources[step['source']]} · {statuses[step['status']]}"
                        if step["source"]
                        else statuses[step["status"]]
                        for step in result["trace"]
                    ]
                    assert trace.locator(".routing-steps [data-fact]").evaluate_all(
                        "(notes) => notes.map(note => note.dataset.fact)"
                    ) == [step["fact"] for step in result["trace"] if step["fact"]]
                    omission = trace.locator(".routing-omission")
                    assert omission.count() == int(not result["grounded"])
                    if not result["grounded"]:
                        found = {step["source"] for step in result["trace"]}
                        for source in set(item["required"]) - found:
                            assert f"未查{sources[source]}" in omission.inner_text()
            if set_key == "native":
                assert "首次 IAM 覆盖不足" in page.inner_text("#routing-scope")
                assert "已核对请求读取成功" in page.inner_text("#routing-traces")
                assert "访问时未找到有效授权路径" in page.inner_text("#routing-traces")
            check_layout(f"routing-{set_key}")

        page.set_viewport_size({"width": 320, "height": 812})
        check_layout("routing-small")
        page.click("#trial-diff")
        assert "obsolete-identity ·" in page.locator("#routing-case option:checked").inner_text()
        assert "首轮证据不足 → 复测有据" in page.inner_text("#routing-context")
        question = page.inner_text("#routing-question")
        for trial, scores in (
            ("reverse", ["6/16", "8/16", "6/16", "10/16"]),
            ("main", ["6/16", "7/16", "6/16", "11/16"]),
        ):
            page.click("#trial-" + trial)
            assert page.inner_text("#routing-question") == question
            assert page.locator("#routing-summary .grounded").all_text_contents() == scores
            panel = page.locator('#routing-traces [data-strategy="agent_first"]')
            assert ("未查身份映射" in panel.inner_text()) == (trial == "reverse")
            check_layout("trial-" + trial)
        page.reload()
        assert page.is_visible("#routing-view")
        assert page.get_attribute("#routing", "aria-pressed") == "true"
        check_layout("routing-small-direct")

        assert all(url.startswith("file:") for url in requests), requests
        browser.close()
    assert not errors, errors
    print("Offline replay controls and desktop/mobile layouts passed.")


if __name__ == "__main__":
    main()
