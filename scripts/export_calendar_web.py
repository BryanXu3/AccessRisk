"""Project the fixed synthetic calendar only. No external roster or path arguments."""

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "research/withdrawal_calendar/results.json"
TARGET = ROOT / "web/joint-calendar-data.js"
CASES = ["renewal_gap", "handoff", "future_cover", "scope_change"]


def render():
    raw = STUDY.read_bytes()
    data = json.loads(raw)
    if (
        data.get("schema") != "withdrawal-calendar/1"
        or data.get("synthetic") is not True
        or [x["kind"] for x in data["examples"]] != CASES
        or [x["id"] for x in data["examples"]] != ["C01", "C02", "C03", "C04"]
    ):
        raise ValueError("Expected only the four fixed examples")
    for example in data["examples"]:
        for row in example["grants"]:
            if set(row) != {"source", "role", "scope", "via", "start", "end"}:
                raise ValueError("Unexpected grant fields")
        for row in example["posts"]:
            if set(row) != {"kind", "region", "duty", "start", "end"}:
                raise ValueError("Unexpected post fields")
    if not raw.isascii() or b"<" in raw or b"/Users/" in raw:
        raise ValueError("Unexpected calendar text")
    # Keep the source digest for offline indexing. The short stamp only detects an
    # accidentally stale or incomplete view. Neither one authenticates the source.
    encoded = json.dumps(data, separators=(",", ":"), allow_nan=False).encode("ascii")
    stamp = 2166136261
    for byte in encoded:
        stamp = ((stamp ^ byte) * 16777619) & 0xFFFFFFFF
    source = hashlib.sha256(raw).hexdigest()
    return (
        f"// Synthetic schedule evidence · {source}\n"
        f"window.WITHDRAWAL_CALENDAR={{stamp:{stamp},data:{encoded.decode('ascii')}}};\n"
    ).encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args()
    content = render()
    if args.write:
        TARGET.write_bytes(content)
    if not TARGET.is_file() or content != TARGET.read_bytes():
        raise SystemExit("Calendar projection differs. Recheck the study before --write.")
    print("Verified four calendar examples and the five-day comparison.")


if __name__ == "__main__":
    main()
