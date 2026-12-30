"""Reconcile committed checkpoints, independent write receipts and historical observations."""

from collections import defaultdict
from itertools import chain, pairwise

from accessrisk.cross_review import conflicts, ordered
from accessrisk.quote_scope import fingerprint
from accessrisk.term_review import check, keys, names
from research.blind_review.design import strict_json
from research.paired_review.study import RESULTS, load
from research.quote_scope import measure
from research.quote_scope.combined.design import SCHEMA, cohort, contract, pending, points
from research.quote_scope.contacts.run import DIRECTORY, FILES
from research.quote_scope.contacts.run import verify as verify_directory
from research.quote_scope.run import CAPTURES
from research.term_review.observations import duration
from research.term_review.settling import agrees

CONTACT_FIELDS = {"directory_role", "ceiling", "directory", "refs"}
DIRECTORY_DELTA = ("missing_read", "missing_edit", "excess_read", "excess_edit")


def check_event(event, point, refs):
    row, step, stage, _ = point
    check(type(event) is dict and CONTACT_FIELDS <= event.keys(), "Missing directory evidence")
    measure.check_record({k: v for k, v in event.items() if k not in CONTACT_FIELDS}, point)
    check(event["directory_role"] is True, "Directory role not preserved")
    check(event["ceiling"] is stage["ceiling"], "Wrong ceiling or commit order")
    access = event["directory"]
    keys(access, "list read edit")
    for op in ("read", "edit"):
        actual = names(access[op], {"A", "B"}, allow_empty=True)
        check(access[op] == sorted(actual), "Ambiguous regional order")
    check(access["list"] == access["read"], "Directory list and reads differ")
    for zone in access["edit"]:
        refs[zone] = f"{row['erp']}-{step}"
    check(event["refs"] == refs, "Stored references differ from the edit history")


def compact(event, required, allowed, regions):
    rights = set(event["orders"]["read"]) | set(event["dashboards"])
    data = {k: event[k] for k in ("step", "system", "sales", "companies", "sources", "ceiling")}
    probe = event["probe"]
    data.update(
        orders=event["orders"]["read"],
        refs=event["refs"],
        lines=event["lines"]["read"],
        dashboards=event["dashboards"],
        confirmed=None if probe is None else probe["outcome"] == "confirmed",
        gaps=ordered(required - rights),
        excess=ordered(rights - allowed),
        conflicts=len(conflicts(rights)),
    )
    for op in ("read", "edit"):
        data[op] = event["directory"][op]
        data["missing_" + op] = sorted(regions - set(data[op]))
        data["excess_" + op] = sorted(set(data[op]) - regions)
    return data


def score(row, events, label):
    required = set(label["must"])
    allowed = required | set(label["may"])
    plan = row["plan"]
    check(
        label["verdict"] == "assess"
        and required == set(plan["required"])
        and allowed == set(plan["allowed"]),
        "Plan differs from the original business review",
    )
    regions = set(plan["before"]["companies"])
    steps = [compact(e, required, allowed, regions) for e in events]
    rights = [set(s["orders"]) | set(s["dashboards"]) for s in steps]
    lost = sum(len((old & required) - new) for old, new in pairwise(rights))
    monotone = all(
        new - allowed <= old - allowed and set(conflicts(new)) <= set(conflicts(old))
        for old, new in pairwise(rights)
    )
    held = bool(pending(row))
    exact = rights[-1] == required and not conflicts(rights[-1])
    exact = exact and not any(steps[-1][k] for k in DIRECTORY_DELTA)
    entire = exact and not held and monotone and not lost
    return {
        **{k: row[k] for k in ("id", "arm", "erp", "board")},
        "required": ordered(required),
        "allowed": ordered(allowed),
        "directory": sorted(regions),
        "held": held,
        "terminal_exact": exact,
        "path_exact": entire and not any(s[k] for s in steps for k in DIRECTORY_DELTA),
        "lost_required": lost,
        "steps": steps,
    }


def compare_separate(reverse, history, people):
    """Read the earlier applications' own evidence in the corresponding direction."""
    old_quotes = strict_json(CAPTURES[int(reverse)])
    old_contacts = strict_json(FILES[int(reverse)])
    check(old_quotes["reverse"] is reverse and old_contacts["reverse"] is reverse, "Archive order")
    measure.evaluate(old_quotes)
    verify_directory(old_contacts)
    expanded = defaultdict(list)
    for event in old_quotes["observations"]:
        if event["arm"] == "expanded":
            expanded[event["id"]].append(event)
    bounded = {e["id"]: e for e in old_contacts["observations"] if e["arm"] == "bounded"}
    check(expanded.keys() == bounded.keys() == people.keys(), "Earlier cohort differs")
    matches = endpoints = 0
    for uid, card in people.items():
        records = history[card["erp"]]
        prior = expanded[uid]
        quoted = [
            "step",
            "system",
            "sales",
            "companies",
            "sources",
            "orders",
            "lines",
            "dashboards",
            "denied_updates",
        ]
        matches += len(records) == len(prior) and all(
            all(a[k] == b[k] for k in quoted) for a, b in zip(records, prior, strict=True)
        )
        endpoints += all(
            all(event[k] == bounded[uid][side][k] for k in CONTACT_FIELDS - {"refs"})
            for event, side in ((records[0], "before"), (records[-1], "after"))
        )
    return matches, endpoints


def counters(raw, rows):
    events = raw["observations"]
    n = len(events)
    saves = sum(key.endswith(".view") for e in events for key in e["dashboards"])
    denied = sum(len(e["denied_updates"]) for e in events)
    probes = [e["probe"] for e in events if e["probe"]]
    clock = raw["timings"]
    keys(clock, "rpc grafana_calls total_ms postgres_ms install_ms")
    for k in ("total_ms", "postgres_ms", "install_ms"):
        duration(clock[k])
    check(
        fingerprint(clock["rpc"])
        == fingerprint({"search": 3 * n, "read": 14 * n, "write": 2 * n + denied}),
        "Missing or extra Odoo calls",
    )
    # Initial bindings and sources, pre-change inventory, checkpoint reads and samples.
    minimum = 13 + sum(5 + len(r["plan"]["before"]["sources"]) for r in rows)
    minimum += 2 * (n - len(rows)) + 3 * sum(e["system"] == "Grafana" for e in events)
    minimum += 7 * n + 2 * saves + 3 * sum(len(p["samples"]) for p in probes)
    check(
        type(clock["grafana_calls"]) is int and clock["grafana_calls"] >= minimum,
        "Incomplete Grafana calls",
    )
    # Sampling windows overlap within each batch, never across successive steps.
    waits = defaultdict(float)
    for event in events:
        if probe := event["probe"]:
            step = event["step"]
            waits[step] = max(waits[step], probe["samples"][-1]["ms"])
    check(
        clock["total_ms"] >= clock["postgres_ms"] + clock["install_ms"] + sum(waits.values()),
        "Inconsistent elapsed time",
    )
    return {
        "checkpoints": n,
        "header_reads": 6 * n,
        "line_reads": 6 * n,
        "denied_updates": denied,
        "directory_reads": 2 * n,
        "edit_attempts": 2 * n,
        "dashboard_gets": 2 * n,
        "dashboard_saves_attempted": saves,
        "visible_changes": len(probes),
    }, {
        "reverse": raw["reverse"],
        "total_ms": clock["total_ms"],
        "grafana_calls": clock["grafana_calls"],
        "first_disagreements": sum(not agrees(p["samples"][0], p["expected"]) for p in probes),
        "slowest_confirmation_ms": max(waits.values(), default=0),
    }


def verify(raw):
    keys(raw, "schema reverse design source observations timings")
    check(raw["schema"] == SCHEMA and type(raw["reverse"]) is bool, "Wrong trial")
    check(raw["source"] == {**load(RESULTS)["source"], "directory": DIRECTORY}, "Different build")
    rows = cohort(raw["reverse"])
    check(raw["design"] == contract(rows), "Changed design")
    check(type(raw["observations"]) is list, "Expected ordered observations")
    history = defaultdict(list)
    refs = {r["erp"]: dict.fromkeys("AB", "initial") for r in rows}
    for event, point in zip(raw["observations"], chain.from_iterable(points(rows)), strict=True):
        code = point[0]["erp"]
        check_event(event, point, refs[code])
        history[code].append(event)
    panel = measure.labels()
    cards = [score(r, history[r["erp"]], panel[r["id"]]) for r in rows]
    people = {c["id"]: c for c in cards if c["arm"] == "bounded"}
    (control,) = (c for c in cards if c["arm"] == "delayed")
    quotes, endpoints = compare_separate(raw["reverse"], history, people)
    counts, timing = counters(raw, rows)
    steps = [s for card in people.values() for s in card["steps"]]
    summary = {
        "employees": len(people),
        "accounts_per_system": len(rows),
        "bounded_checkpoints": len(steps),
        "control_checkpoints": len(control["steps"]),
        "actions": len(steps) - len(people),
        "erp_changes": sum(s["system"] == "Odoo" for s in steps),
        "board_changes": sum(s["system"] == "Grafana" for s in steps),
        "start_regions": sum(len(c["directory"]) for c in people.values()),
        "retained_regions": sum(
            all(z in s["read"] and z in s["edit"] for s in c["steps"])
            for c in people.values()
            for z in c["directory"]
        ),
        **{
            k: sum(c[k] for c in people.values())
            for k in ("terminal_exact", "path_exact", "held", "lost_required")
        },
        **{k: sum(len(s[k]) for s in steps) for k in DIRECTORY_DELTA},
        "matched_quote_paths": quotes,
        "matched_contact_endpoints": endpoints,
        **counts,
        "semantic_sha256": fingerprint(
            [
                {k: v for k, v in e.items() if k != "probe"}
                for code in sorted(history)
                for e in history[code]
            ]
        ),
    }
    return {"summary": summary, "people": people, "control": control}, timing
