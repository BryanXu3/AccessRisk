"""Compare withdrawal paths built from measured Odoo transitions. Never change any grant."""

import argparse
import itertools
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from research.odoo_sales.audit import EVIDENCE, require, sweep

EXIT = ("none", "none", "A")
START = ("own", "invoice", "A")


def paths(edges, start=START, target=EXIT):
    sweep(edges)
    graph = defaultdict(list)
    visible = {}
    for e in edges:
        a, b = e["before"], e["after"]
        graph[tuple(a["state"])].append(tuple(b["state"]))
        for item in (a, b):
            key = tuple(item["state"])
            require(
                visible.setdefault(key, set(item["read"])) == set(item["read"]), "Unstable state"
            )
    require(start in visible and target in visible, "Unknown state")

    def walk(chain):
        if chain[-1] == target:
            views = [visible[c] for c in chain]
            revived = [sorted(b - a) for a, b in itertools.pairwise(views)]
            yield {
                "path": ["/".join(c) for c in chain],
                "counts": [len(v) for v in views],
                "added_per_step": revived,
                "monotone": not any(revived),
                "beyond_start": sorted(set.union(*views) - views[0]),
            }
            return
        for nxt in graph[chain[-1]]:
            require(nxt not in chain, "Cyclic change set")
            yield from walk([*chain, nxt])

    return list(walk([start]))


def all_exits(edges):
    starts = sorted({tuple(r["before"]["state"]) for r in edges})
    runs = [path for start in starts for path in paths(edges, start)]
    return {
        "starts": len(starts),
        "paths": len(runs),
        "monotone": sum(r["monotone"] for r in runs),
        "beyond_start": sum(bool(r["beyond_start"]) for r in runs),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--keep-invoicing", action="store_true", help="Leave the invoicing group in place"
    )
    p.add_argument(
        "--all", action="store_true", help="Check all exits to the base user in company A"
    )
    args = p.parse_args()
    edges = json.loads(EVIDENCE.read_text())["transitions"]
    if args.all:
        if args.keep_invoicing:
            p.error("Choose a single objective")
        out = all_exits(edges)
    else:
        routes = paths(edges, target=("none", "invoice", "A") if args.keep_invoicing else EXIT)
        out = {"paths": routes, "without_expansion": [r["path"] for r in routes if r["monotone"]]}
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
