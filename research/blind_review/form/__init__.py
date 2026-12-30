"""Render a self-contained business ballot. Never pass the source rows to the browser."""

import base64
import hashlib
import re
from functools import cache
from html import escape
from pathlib import Path
from string import Template

from research.blind_review.design import digest, encoded, ordered_cases, packet, work_order
from research.blind_review.panel import FORM

HERE = Path(__file__).resolve().parent


def _source(name):
    return (HERE / name).read_text(encoding="utf-8")


def _hash(text):
    return "sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


@cache
def _invalid_chars():
    """Mirror read_answers' str.isprintable even if browser Unicode data is newer."""
    ranges = []
    start = None
    for code in range(0x110000):
        if not chr(code).isprintable():
            if start is None:
                start = code
        elif start is not None:
            ranges.append(rf"\u{{{start:x}}}-\u{{{code - 1:x}}}")
            start = None
    if start is not None:
        ranges.append(rf"\u{{{start:x}}}-\u{{10ffff}}")
    return "[" + "".join(ranges) + "]"


def _rubric(markdown):
    """Render the frozen rubric's headings, prose, bullets and tables, escaping all text."""
    blocks = []
    for block in markdown.split("\n\n"):
        lines = block.splitlines()
        if block.startswith("# "):
            blocks.append(f"<h2>{escape(block[2:])}</h2>")
        elif block.startswith("## "):
            blocks.append(f"<h3>{escape(block[3:])}</h3>")
        elif block.startswith("|"):
            rows = []
            for index, line in enumerate(lines):
                if index == 1:
                    continue
                tag = "th" if index == 0 else "td"
                cells = [escape(item.strip()) for item in line.strip("|").split("|")]
                rows.append("<tr>" + "".join(f"<{tag}>{c}</{tag}>" for c in cells) + "</tr>")
            blocks.append("<table>" + "".join(rows) + "</table>")
        elif block.startswith("- "):
            items = "".join(f"<li>{escape(line.removeprefix('- '))}</li>" for line in lines)
            blocks.append(f"<ul>{items}</ul>")
        else:
            blocks.append(f"<p>{escape(block)}</p>")
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", "\n".join(blocks))


def render(rows, seat):
    """Build the offline form in the exact order and scope of this seat's packet."""
    material = packet(rows, seat)
    rubric, _ = material.decode().split("\n\n## 待审资料\n", 1)
    data = {
        "seat": seat,
        "packet_sha256": digest(material),
        "schema": FORM,
        "invalid_chars": _invalid_chars(),
        "cases": [work_order(row) for row in ordered_cases(rows, seat)],
    }
    # JSON enters a single JS expression. In particular, a literal closing script tag
    # in a memo must never be visible to the HTML parser.
    payload = (
        encoded(data)
        .decode()
        .strip()
        .translate({ord(ch): f"\\u{ord(ch):04x}" for ch in "<>&\u2028\u2029"})
    )
    script = _source("form.js").replace("/* PACKET */", payload, 1)
    style = _source("form.css")
    html = Template(_source("form.html")).substitute(
        seat=escape(seat),
        rubric=_rubric(rubric),
        script=script,
        style=style,
        script_hash=_hash(script),
        style_hash=_hash(style),
    )
    return html.encode()
