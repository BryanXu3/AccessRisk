"""Compare authorization proofs on the sealed finance read and an exhaustive small graph."""

import argparse
import json
from collections import Counter
from itertools import chain, groupby, permutations, product
from pathlib import Path

from accessrisk.authorization_bounds import authorization_bounds
from accessrisk.bounds_study import CASE_ID, coverage_study, finance_study
from accessrisk.clock_scope import clock_candidates
from accessrisk.review_evidence import verified_inputs
from accessrisk.temporal_access import TemporalAccess

ROOT = Path(__file__).resolve().parents[1]


# The independent reference enumerates legal total orders, without using graph bounds.
def _orders(rows):
    def stamp(row):
        return row["event_ms"]

    batches = groupby(sorted(rows, key=stamp), key=stamp)
    for groups in product(*(permutations(group) for _, group in batches)):
        yield tuple(chain.from_iterable(groups))


def _apply(state, row):
    link = row["src"], row["dst"]
    if row["operation"] == "add":
        state.add(link)
    else:
        state.discard(link)


def _reachable(state, subject, asset):
    reachable = {subject}
    while True:
        following = reachable | {dst for src, dst in state if src in reachable}
        if following == reachable:
            return asset in reachable
        reachable = following


def _prefixes(rows, lower):
    for order in _orders(rows):
        state = set()
        for row in order:
            if row["event_ms"] >= lower:
                yield frozenset(state)
            _apply(state, row)
        yield frozenset(state)


def enumerate_orders(
    edges, *, tenant, subject, asset, event_ms, known_ms, uncertainty_ms, shared_clock=True
):
    """Tiny complete-history graphs only. Count linearizations and read positions, not samples."""
    lo, hi = event_ms - uncertainty_ms, event_ms + uncertainty_ms
    rows = [row for row in edges if row["tenant"] == tenant and row["seen_ms"] <= known_ms]
    catalog = [r for r in rows if r["source"] == "permits" and r["event_ms"] <= event_ms]
    mutations = [r for r in rows if r["source"] != "permits" and r["event_ms"] <= hi]
    # The trusted catalog is read after every update through the database timestamp.
    streams = [_prefixes(catalog, event_ms + 1)]
    if shared_clock:
        streams.append(_prefixes(mutations, lo))
    else:
        for source in ("membership", "assigned"):
            events = [row for row in mutations if row["source"] == source]
            streams.append(_prefixes(events, lo))
    votes = Counter()
    for states in product(*streams):
        votes[_reachable(set().union(*states), subject, asset)] += 1
    expected = "unknown" if len(votes) > 1 else ("allowed" if votes[True] else "no_path")
    return expected, sum(votes.values())


_QUERY = {
    "tenant": "test",
    "subject": "user:u",
    "asset": "asset:a",
    "event_ms": 10,
    "known_ms": 20,
    "uncertainty_ms": 1,
}
_LINKS = (
    ("membership", "user:u", "group:g"),
    ("assigned", "group:g", "role:r"),
    ("assigned", "user:u", "role:r"),
    ("permits", "role:r", "asset:a"),
)
_HISTORIES = (
    (),
    ((6, "add"),),
    ((6, "add"), (8, "remove")),
    ((9, "add"),),
    ((11, "add"),),
    ((6, "add"), (9, "remove")),
    ((6, "add"), (11, "remove")),
    ((6, "add"), (10, "add")),
    ((8, "add"), (8, "remove")),
    ((10, "add"), (10, "remove")),
)
_CATALOG = (
    ((5, "add"),),
    ((5, "add"), (10, "remove")),
    ((10, "add"), (10, "remove")),
)


def _small_graphs():
    for timelines in product(_HISTORIES, _HISTORIES, _HISTORIES, _CATALOG):
        edges = []
        for (source, src, dst), history in zip(_LINKS, timelines, strict=True):
            for stamp, operation in history:
                edges.append(
                    {
                        "id": f"e{len(edges)}",
                        "tenant": "test",
                        "src": src,
                        "dst": dst,
                        "source": source,
                        "event_ms": stamp,
                        "seen_ms": 20,
                        "operation": operation,
                    }
                )
        yield edges


def _small_predictions(edges, coverage):
    query = _QUERY
    access = {
        **{key: query[key] for key in ("subject", "asset", "tenant", "event_ms")},
        "id": "read",
        "sensitive": True,
        "seen_ms": 20,
        "outcome": "read",
    }
    # Every source covers the upper endpoint. These are V3's IAM rules before the DB gate.
    point = TemporalAccess(edges, [access], coverage).evaluate("read", 20)["authorization"]
    nearby, relevant = clock_candidates(edges, **query)
    proof = authorization_bounds(edges, coverage, shared_clock=True, **query)
    return {
        "tenant": "unknown" if nearby else point,
        "path": "unknown" if relevant else point,
        "bounds": proof["authorization"],
        "exact": proof["exact_iam"],
    }


def oracle_study():
    coverage = [
        {"id": key, "tenant": "test", "source": key, "through_ms": 11, "seen_ms": 20}
        for key in ("membership", "assigned", "permits")
    ]
    rows = {
        key: {
            "id": key,
            "title": title,
            "decided": 0,
            "wrong": 0,
            "unknown": 0,
            "avoidable_unknown": 0,
        }
        for key, title in (
            ("tenant", "租户范围"),
            ("path", "候选路径"),
            ("bounds", "授权上下界"),
            ("exact", "共同时钟复核"),
        )
    }
    counts = Counter()
    worlds = 0
    split = {"worlds": 0, "ambiguous": 0, "wrong_bounds": 0, "wrong_if_shared": 0}
    for edges in _small_graphs():
        predictions = _small_predictions(edges, coverage)
        expected, count = enumerate_orders(edges, **_QUERY)
        worlds += count
        counts[expected] += 1
        separate, count = enumerate_orders(edges, shared_clock=False, **_QUERY)
        split["worlds"] += count
        split["ambiguous"] += int(separate == "unknown")
        split["wrong_bounds"] += int(predictions["bounds"] not in ("unknown", separate))
        split["wrong_if_shared"] += int(predictions["exact"] not in ("unknown", separate))
        for key, predicted in predictions.items():
            row = rows[key]
            unknown = predicted == "unknown"
            row["unknown" if unknown else "decided"] += 1
            row["wrong"] += int(not unknown and predicted != expected)
            row["avoidable_unknown"] += int(unknown and expected != "unknown")
    return {
        "queries": sum(counts.values()),
        "worlds": worlds,
        "determinate": counts["allowed"] + counts["no_path"],
        "ambiguous": counts["unknown"],
        "allowed": counts["allowed"],
        "no_path": counts["no_path"],
        "rows": list(rows.values()),
        "split_clock": {
            **split,
            "queries": sum(counts.values()),
            "determinate": sum(counts.values()) - split["ambiguous"],
        },
    }


def study_bounds():
    postgres, iam, labels, _ = verified_inputs(ROOT)
    return {
        "format": "accessrisk-authorization-bounds/v1",
        "case": CASE_ID,
        "band_ms": iam["clock_uncertainty_ms"],
        "scenarios": finance_study(postgres, iam, labels),
        "oracle": oracle_study(),
        "coverage_study": coverage_study(postgres, iam, labels),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="输出脱敏对照结果")
    output.add_argument("--write-web", action="store_true", help="生成离线研究数据")
    args = parser.parse_args()
    report = study_bounds()
    payload = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    if args.write_web:
        (ROOT / "web/bounds-data.js").write_text(
            f"// 由 scripts/study_bounds.py --write-web 生成。\nwindow.AUTHORIZATION_BOUNDS = {payload};\n",
            encoding="utf-8",
        )
        print("已生成 web/bounds-data.js")
    elif args.json:
        print(payload)
    else:
        print("同一次读取的补证结果 · 租户 / 候选路径 / 上下界 / 共同时钟复核")
        for row in report["scenarios"]:
            print(
                row["title"], *(row["late"][key] for key in ("tenant", "path", "bounds", "exact"))
            )
        print("独立小图穷举 · 查询数与可行顺序数分别统计")
        print(json.dumps(report["oracle"], ensure_ascii=False, indent=2))
        print("一次只改一个来源 · 每行是三种来源中得出确定结论的数量")
        print(json.dumps(report["coverage_study"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
