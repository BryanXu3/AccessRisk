"""Offline unit checks. All traces below are test doubles, never service evidence."""

import argparse
import copy
import importlib.util
import json
import tempfile
from pathlib import Path

spec = importlib.util.spec_from_file_location("audit", Path(__file__).with_name("audit_capture.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
check = audit.require


def events_for(c, arm, approved, mode, groups, boards):
    alias = arm + "-" + c.id
    sales, scope, src = groups[c.id], c.scope, set(c.sources)
    quote = {x for x in c.before if x.endswith((".self", ".pool", ".peer"))}
    events = []

    def event(system):
        viewed = {"list": sorted(quote), "read": sorted(quote)}
        events.append(
            {
                "id": c.id,
                "arm": arm,
                "step": len(events),
                "system": system,
                "erp": "erp-" + alias,
                "board": "board-" + alias,
                "sales": sales,
                "companies": scope,
                "sources": sorted(src),
                "orders": viewed,
                "lines": copy.deepcopy(viewed),
                "dashboards": sorted(boards[frozenset(src)]),
                "denied_updates": sorted(audit.MODELS) if sales.isdigit() else [],
            }
        )

    event("start")
    if approved or not c.expansion:
        goal = c.must | (c.may & c.before if mode == "retain" else set())
        quote = {x for x in goal if x.endswith((".self", ".pool", ".peer"))}
        sales = "".join(str(sum(x.startswith(z) for x in quote)) for z in "AB")
        if c.expansion:
            scope = "AB"
        event("Odoo")
        extras = c.before - c.must - c.may
        for source in sorted(src):
            if audit.ref.SOURCE[source] & extras or (source == "direct" and "south" in src):
                src.remove(source)
                event("Grafana")
        if "B.view" in goal and "B.view" not in boards[frozenset(src)]:
            src.add("south")
            event("Grafana")
    return events


def fixture(baseline, reverse):
    cases, boards, groups = baseline
    observations = []
    for arm, (approved, mode) in audit.ARMS.items():
        for c in sorted(cases.values(), key=lambda c: c.id, reverse=reverse):
            observations.extend(events_for(c, arm, approved, mode, groups, boards))
    return {
        "schema": "accessrisk.quote-observation.v1",
        "reverse": reverse,
        "observations": observations,
    }


def test(baseline):
    forward, reverse = (fixture(baseline, rev) for rev in (False, True))
    with tempfile.TemporaryDirectory() as temp:
        paths = [Path(temp) / f"mock-{i}.json" for i in (0, 1)]
        for path, data in zip(paths, (forward, reverse), strict=True):
            path.write_text(json.dumps(data), encoding="utf-8")
        result = audit.run(paths, baseline)
        check(result["matched_both_directions"], "unexpected mismatch")
        for arm, (changed, gaps, optional) in {
            "fixed": (11, 3, 0),
            "expanded": (12, 0, 0),
            "keep": (12, 0, 3),
        }.items():
            r = result["captures"][0]["arms"][arm]
            check(
                (r["changed_to_read_only"], r["end_gaps"], r["end_optional_held"])
                == (changed, gaps, optional),
                "unexpected mock totals",
            )
    print("PASS: synthetic tracks, both directions, 36 accounts per system per direction")

    def reject(name, edit):
        fake = copy.deepcopy(forward)
        rows = fake["observations"]

        def get(key, step, arm="fixed"):
            return next(r for r in rows if r["id"] == key and r["step"] == step and r["arm"] == arm)

        edit(rows, get)
        try:
            audit.audit(fake, baseline)
        except ValueError as exc:
            print("PASS: rejected", name, "|", exc)
        else:
            raise AssertionError(name)

    reject("missing track", lambda rows, get: rows.remove(get("HB6XF", 0)))
    reject("missing checkpoint", lambda rows, get: rows.remove(get("PVF4FV", 1)))
    reject("alias reuse", lambda _, g: g("HG6M", 0).update(erp=g("BJ8W", 0)["erp"]))
    reject("changed alias", lambda _, g: g("HG6M", 1).update(board="new"))
    reject("duplicate capability", lambda _, g: g("HG6M", 1)["orders"]["list"].append("A.self"))
    reject("line disclosure", lambda _, g: g("HG6M", 1)["lines"]["read"].append("B.self"))
    reject("missing header", lambda _, g: g("HG6M", 1)["orders"]["read"].clear())
    reject("board mismatch", lambda _, g: g("BJ8W", 0)["dashboards"].clear())
    reject("wrong intervention", lambda _, g: g("HG6M", 1).update(system="Grafana"))
    reject("missing write denial", lambda _, g: g("HG6M", 1)["denied_updates"].pop())
    reject("legacy denial", lambda _, g: g("BJ8W", 0).update(denied_updates=sorted(audit.MODELS)))
    reject("unauthorized expansion", lambda _, g: g("HG6M", 1).update(companies="AB"))
    reject(
        "wrong preserved optional",
        lambda _, g: g("HXY3F", 1, "keep").update(
            {k: g("HXY3F", 1)[k] for k in ("sales", "orders", "lines")}
        ),
    )
    reject("new personal grant", lambda _, g: g("HB6XF", 3, "expanded").update(sources=["direct"]))
    reject(
        "unnecessary source",
        lambda _, g: g("UENN24", 2).update(
            sources=["east", "direct"], dashboards=["A.view", "B.view"]
        ),
    )
    reject(
        "fixed company hold bypass",
        lambda rows, g: rows.append(
            dict(
                g("HB6XF", 1, "expanded"),
                arm="fixed",
                erp=g("HB6XF", 0)["erp"],
                board=g("HB6XF", 0)["board"],
            )
        ),
    )
    reject(
        "remove sole safe viewer",
        lambda _, g: g("RCQ7", 2).update(sources=["south_edit"], dashboards=["B.view", "B.edit"]),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("--revision", choices=["0ea5d90"])
    args = parser.parse_args()
    test(audit.inputs(args.repository, args.revision))
