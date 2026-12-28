"""The offline review must preserve uncertainty, dates, costs and privacy."""

import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

from accessrisk.schedule_explanation import explain
from accessrisk.schedule_intake import ScheduleError, build_report
from accessrisk.schedule_view import render
from scripts.render_schedule import PAGE, SAMPLES, build

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/schedule-review/csv"
DAY = "2026-12-13"


class CheckPage(HTMLParser):
    def __init__(self, markup, demo=False):
        super().__init__()
        self.ids, self.links = set(), set()
        self.demo = demo
        self.feed(markup)
        self.close()
        assert self.links <= self.ids

    def handle_starttag(self, tag, attrs):
        assert tag not in {"script", "iframe", "img", "form", "embed", "object", "link", "base"}
        for key, value in attrs:
            assert not key.startswith("on") and key not in {"src", "srcdoc", "action", "ping"}
            if key == "id":
                assert value and value not in self.ids
                self.ids.add(value)
            if key == "href":
                if self.demo and value == "governance.html#joint/calendar~scale~D08~10":
                    continue
                assert value.startswith("#")
                self.links.add(value[1:])


def local(report, lang):
    html = render(report, lang).decode()
    assert "default-src 'none'" in html and "form-action 'none'" in html
    assert "url(" not in html.lower() and "@import" not in html.lower()
    assert str(ROOT) not in html and report["input_sha256"] in html
    assert render(report, lang).decode() == html
    return html


def test_demo_only_contains_the_six_checked_in_explanations():
    html = build()
    assert html == PAGE.read_bytes()
    expected = {f"{person}-G{source}" for _, person, source in SAMPLES}
    page = CheckPage(html.decode(), demo=True)
    assert page.ids == page.links == expected
    assert len(expected) == 6


@pytest.mark.parametrize("lang", ("zh", "en"))
def test_batch_and_explanation_use_dated_metrics_and_preserve_partial_results(lang):
    report = build_report(EXAMPLE, as_of=DAY)
    markup = local(report, lang)
    page = CheckPage(markup)
    assert page.ids == page.links == {"P001", "P003", "P008"}
    assert "2026-12-26" in markup and "2026-12-27" not in markup
    assert "156250000" in markup and "payment.stage" in markup
    value = explain(EXAMPLE, "P008", 16, as_of=DAY)
    view = local(value, lang)
    assert "reconciliation.account_tail" in view and "payment.stage" in view
    assert "P001" not in view and "P003" not in view
    assert CheckPage(view).ids == {"P008-G16"}
    limited = explain(EXAMPLE, "P008", 16, as_of=DAY, max_states=1)
    assert limited["status"] == "limit"
    view = local(limited, lang)
    assert "<table " not in view and "reconciliation.account_tail" not in view
    assert "payment.stage" in view
    assert ("尚未确定" if lang == "zh" else "No optimum established") in view


@pytest.mark.parametrize(
    ("person", "source", "state", "answer"),
    [
        ("P001", 1, "tie", "也可以保留 G1"),
        ("P001", 2, "tie", "也可以撤回 G2"),
        ("P001", 3, "protected", "锁定保留"),
        ("P003", 2, "protected", "还覆盖审核期后的安排"),
        ("P003", 4, "excluded", "不在本期"),
        ("P008", 16, "infeasible", "6 项天必需缺口"),
        ("P008", 22, "infeasible", "3 项天可选权限"),
        ("P008", 17, "worse", "可以保留 G17"),
        ("P008", 31, "worse", "多保留 6 项天"),
    ],
)
def test_visible_verdict_and_comparison_match_actual_plans(person, source, state, answer):
    decision = explain(EXAMPLE, person, source, as_of=DAY)
    assert decision["status"] == state
    html = local(decision, "zh")
    assert answer in html
    if (person, source) == ("P008", 22):
        assert "不会新增必需缺口" in html and "原有缺口 · 4 项天" in html
        assert "adds no new required gaps" in local(decision, "en")
    if decision["direct"] is None:
        assert "<table " not in html
        return
    third = decision["alternative"]["recommended"] if decision["alternative"] else decision["alone"]
    plans = [decision["original"]["recommended"], decision["direct"]["trial"], third]
    rows = re.findall("<tr>(.*?)</tr>", html.split("<tbody>")[1])
    for i, metric in enumerate(
        (
            "outside_removed_item_days",
            "lost_item_days",
            "optional_lost_item_days",
            "remaining_conflict_region_days",
            "remove",
        )
    ):
        got = list(map(int, re.findall(r"<div>([0-9]+)", rows[i])))
        assert got == [len(p[metric]) if metric == "remove" else p[metric] for p in plans]


def test_value_escaping_and_format_rejection():
    decision = explain(EXAMPLE, "P008", 16, as_of=DAY)
    decision["alone"]["impact"][0]["atoms"][0][1] = 'value\u003cscript\u003e & "quote"'
    page = local(decision, "en")
    assert "value&lt;script&gt; &amp; &quot;quote&quot;" in page
    CheckPage(page)
    with pytest.raises(ScheduleError, match="language"):
        render(decision, "other")
    with pytest.raises(ScheduleError, match="schema"):
        render({"schema": "unknown"}, "zh")


@pytest.mark.parametrize("name", ("review", "explain"))
def test_cli_changes_only_output_format(name, tmp_path):
    def run(*flags):
        args = [
            sys.executable,
            "-ISB",
            str(ROOT / "scripts" / f"{name}_schedule.py"),
            str(EXAMPLE),
            "--as-of",
            DAY,
        ]
        if name == "explain":
            args += ["--subject", "P008", "--source", "22"]
        return subprocess.run(
            args + list(flags), check=False, cwd=tmp_path, timeout=15, capture_output=True
        )

    view = run("--html", "zh")
    assert view.returncode == 0 and view.stdout.startswith(b"<!doctype html>") and not view.stderr
    assert run().stdout.startswith(b"{")
    limited = run("--max-states", "1", "--html", "en")
    assert limited.returncode == 3 and b"No optimum established" in limited.stdout
    bad = run("--html", "PrivateOption")
    assert bad.returncode == 2 and not bad.stdout and b"PrivateOption" not in bad.stderr
    assert run("--html", "zh", "--html", "en").returncode == 2
    assert not list(tmp_path.iterdir())
