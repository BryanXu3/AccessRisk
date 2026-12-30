"""Regression checks using the locked synthetic cases and new, arbitrary choices only."""

import base64
import hashlib
import re

import pytest

from accessrisk.business_panel import compare
from accessrisk.term_review import RosterError
from research.blind_review.design import load_design
from research.blind_review.organizer import render


def _sheet(rows, verdict="assess"):
    return [
        {
            "id": row["id"],
            "verdict": verdict,
            "must": [] if verdict == "defer" else ["A.self", "A.pool"],
            "may": [],
            "reason": "PRIVATE </script><script>throw 123</script>",
        }
        for row in rows
    ]


def test_case_binding_and_disagreement():
    rows, cards = load_design()
    a, b = _sheet(rows), _sheet(rows)
    b[0].update(must=["A.self"], may=["A.pool"])
    b[1].update(verdict="defer", must=[])
    a[2]["must"].reverse()
    page = render(rows, cards, a, b)
    for answer in a:
        answer["reason"] = "Other wording"
    assert page == render(rows, cards, a[::-1], b[::-1])
    html = page.decode()
    assert "PRIVATE" not in html and "Other wording" not in html
    assert html.count('data-kind="disputed"') == 2
    assert "<td>必需</td><td>可选</td>" in html and "<td>必需</td><td>未定</td>" in html
    assert html.count("<article ") == len(rows)
    expected = compare(cards, a, b)
    for key, n in (("common", 46), ("first", 48), ("second", 47)):
        resolved = expected[key]["policies"]["receipts"]["people"]["resolved"]
        assert f"<td>{resolved} / {n}</td>" in html
    with pytest.raises(RosterError):
        render(rows, cards, a, [b[0], *b[:-1]])
    with pytest.raises(RosterError):
        render(rows, cards[::-1], a, b)


def test_all_defer_and_disjoint_judgments():
    rows, cards = load_design()
    defer = _sheet(rows, "defer")
    for a in (defer, _sheet(rows)):
        html = render(rows, cards, a, defer).decode()
        assert '<th scope="row">一致判断</th><td>不可用</td><td>不可用</td>' in html
        assert "可判定 0 人" in html
    assert "未定" in html and html.count('data-kind="disputed"') == len(rows)
    assert "仅按 A 卷" in html and "可判定 48 人" in html


def test_markup_is_inert_and_policy_binds_inline_sources():
    rows, cards = load_design()
    rows[0]["memo"] = '</style><img src="https://example.invalid">'
    html = render(rows, cards, _sheet(rows), _sheet(rows)).decode()
    assert "&lt;/style&gt;&lt;img" in html and "<img" not in html
    assert "default-src 'none'" in html and "connect-src 'none'" in html
    for tag in ("style", "script"):
        (source,) = re.findall(f"<{tag}>(.*?)</{tag}>", html, flags=re.DOTALL)
        digest = base64.b64encode(hashlib.sha256(source.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in html
