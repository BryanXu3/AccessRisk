"""Project the fixed synthetic calendar only. No external roster or path arguments."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from accessrisk.withdrawal_calendar import WithdrawalCalendar, _conflicts
from research.withdrawal_calendar.compact.order.fixtures import examples as large_cases
from research.withdrawal_calendar.options.fixtures import examples
from research.withdrawal_calendar.run import illustrate

STUDY = ROOT / "research/withdrawal_calendar/results.json"
TARGET = ROOT / "web/joint-calendar-data.js"
CASES = ["renewal_gap", "handoff", "future_cover", "scope_change"]


ORDER = STUDY.parent / "compact/order"
ORDER_HASH = "58d053a62495f6ab0506df906c2d8fb07a31c9f70a0447a477b15951b1c11ae3"
MIXED_HASH = "67e755c5580b740efe5bd851a31142c903f4a738a32a737afa1c4bdad49b3431"


def _reviewed(name, digest, schema):
    raw = (ORDER / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Review changed synthetic evidence before updating the public projection")
    obj = json.loads(raw)
    if obj["synthetic"] is not True or obj["schema"] != schema:
        raise ValueError("Unexpected comparison data")
    return obj


def _daily(review, remove):
    daily = []
    for span in review._calendar:
        kept = frozenset().union(*(rights for i, rights in span.paths if i not in remove))
        if (span.held - kept) & span.required:
            raise ValueError("New required gap")
        cell = [
            len(span.required - span.held),
            len((span.held - kept) - span.allowed),
            len(((span.held - kept) & span.allowed) - span.required),
            _conflicts(kept, review._policy),
        ]
        daily.extend([cell] * (span.end - span.start))
    return daily


def scale_cases(calendar):
    recorded = _reviewed("results.json", ORDER_HASH, "withdrawal-order/1")
    mixed = _reviewed("mixed.json", MIXED_HASH, "withdrawal-mixed/1")
    rows = recorded["examples"]
    for case, report in zip(large_cases(), rows, strict=True):
        review = calendar.prepare(case)
        if (
            review.employee != report["id"]
            or review.sources != tuple(range(1, report["sources"] + 1))
            or review.baseline()["prior_item_days"] != report["prior_item_days"]
        ):
            raise ValueError("Order inputs changed")
        for plan in report["plans"]:
            choice = plan["choice"]
            if choice is not None:
                remove = choice["remove"]
                replay = review.simulate(review.employee, remove)
                if replay["lost_item_days"] or any(
                    choice[k] != replay[k] for k in choice.keys() & replay.keys()
                ):
                    raise ValueError("Recommendation changed")
                if report["id"] == "D08":
                    plan["days"] = _daily(review, remove)
                    reduced = review.simulate(review.employee, [*remove, 16])
                    plan["last_maker_loss"] = reduced["lost_item_days"]
    panels = [
        {"records": row["records"], "totals": row["totals"], "budgets": row["budgets"]}
        for row in mixed["panels"]
    ]
    return {"examples": rows, "panels": panels}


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
    calendar = WithdrawalCalendar()
    projected = [illustrate(calendar, sample) for sample in examples()]
    if (
        projected[:4] != data["examples"]
        or [case["id"] for case in projected[4:]] != ["C05", "C06"]
        or [case["kind"] for case in projected[4:]] != ["optional_trade", "conflict_trade"]
    ):
        raise ValueError("Calendar samples changed")
    data["examples"] = projected
    data["schema"] = "withdrawal-calendar/3"
    data["scale"] = scale_cases(calendar)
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
    if b"<" in encoded or b"/Users/" in encoded:
        raise ValueError("Unexpected projected text")
    stamp = 2166136261
    for byte in encoded:
        stamp = ((stamp ^ byte) * 16777619) & 0xFFFFFFFF
    source = hashlib.sha256(encoded).hexdigest()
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
    print("Verified six calendar examples, the five-day comparison and eight stress cases.")


if __name__ == "__main__":
    main()
