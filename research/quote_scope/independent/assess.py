"""Independent finite audit of the synthetic, frozen AccessRisk review.

Run with Python 3.12 -ISB assess.py REPOSITORY [--revision 0ea5d90].
Read only pinned public study inputs. Never import an application module or
connect to a live service. Write JSON to stdout unless --output or --check
is specified. All proposed assignments are conditional endpoint models.
"""

import argparse
import hashlib
import itertools as it
import json
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

PINS = {
    "blind_review/RUBRIC.md": "54b463141fae33a5e9b7dd5624b32e5898f380e9f91423a6696e276fe7028e6d",
    "blind_review/book.json": "c5154f1b2e71a88b5357c089ecf8562fb77e2301a990e48c1c4a11e6b2724a5b",
    "blind_review/receipts.json": "4414b5ff7f0890f91b2a702d13472409bd02d05e42fd61e5d0880631b8816ce2",
    "blind_review/panel/A.json": "d12eaca12c06214d1a2100c42e88a3725226930788a924eb560ba1c922737dc0",
    "blind_review/panel/B.json": "6fda736883f82c81db5319cb60754eb904b0451cbb3c6277279dc8c4acfd468a",
    "blind_review/panel/record.json": "b684272d69d8aa91f307ab163280e6b9857142ef162e0856e91774a26da85f77",
    "blind_review/post_panel.json": "5c8a55e3e614f4a56a235d901de9330718b36adea56f551c16ced303d03e7e4b",
    "blind_review/results.json": "d8db06ad0a1d553e2eee71ed36f7f9487aedf9c18fb64262cf1da7fdf4c97655",
    "paired_review/results.json": "dcd1009a362d5dfaad58bf2596ef5d82b0ed07c2384cee9c946ee177ffcb8339",
}

# Independent transcription of the frozen business rubric, separate from any
# source-system roles. Only permissions in this table enter the objective.
TASK = {
    "personal": (("self",), ()),
    "backup": (("self",), ("pool",)),
    "intake": (("self", "pool"), ()),
    "inspect": (("self", "pool", "peer"), ()),
    "report": (("view",), ()),
    "publish": (("view", "edit"), ()),
    "acting": (("self", "pool", "view"), ()),
    "standby": (("view",), ("edit",)),
}
JOBS = {
    ("华东渠道部", "客户代表"): {"personal", "backup", "report"},
    ("销售运营部", "区域调度"): {"intake", "acting", "report", "backup"},
    ("质量管理部", "报价复核员"): {"inspect", "report", "publish"},
    ("数据运营部", "经营分析师"): {"report", "publish", "standby"},
    ("客户成功部", "驻场顾问"): {"personal", "intake", "backup", "report", "acting"},
    ("财务共享部", "对账员"): {"report", "inspect"},
}
SOURCE = {
    "east": {"A.view"},
    "south": {"B.view"},
    "east_edit": {"A.view", "A.edit"},
    "south_edit": {"B.view", "B.edit"},
    "direct": {"B.view"},
}
READ = ("self", "pool", "peer")
TIERS = tuple(it.product(range(4), repeat=2))
MODES = ("strict", "retain", "flexible")


def require(condition, label):
    if not condition:
        raise ValueError(label)


def index(rows):
    keyed = {x["id"]: x for x in rows}
    require(len(keyed) == len(rows), "duplicate ID")
    return keyed


def read_inputs(root, revision):
    data = {}
    for name, expected in PINS.items():
        path = "research/" + name
        if revision is None:
            raw = (root / path).read_bytes()
        else:
            raw = subprocess.check_output(["git", "-C", str(root), "show", revision + ":" + path])
        require(hashlib.sha256(raw).hexdigest() == expected, "frozen input changed: " + name)
        if name.endswith(".json"):
            data[name.removesuffix(".json").removeprefix("blind_review/")] = json.loads(raw)
    return data


def conflicts(rights):
    return frozenset(z for z in "AB" if {z + ".peer", z + ".edit"} <= rights)


def adjudicate(row):
    """Return disposition, required and optional capabilities, and active tickets."""
    day = row["as_of"]
    hold = ("defer", frozenset(), frozenset(), ())
    if not row["complete"] or row["confirmed_on"] != day or row["odoo"][1] != "none":
        return hold
    tickets = index([dict(t) for t in row["tickets"]])
    for rec in row["receipts"]:
        if not rec["signed"]:
            continue
        kind = rec["kind"]
        if kind in ("identity", "conflict"):
            return hold
        if kind == "add":
            t = rec["entry"]
            require(t["id"] not in tickets, "duplicate ticket")
            tickets[t["id"]] = dict(t)
        elif kind == "cancel":
            tickets[rec["ticket"]]["state"] = "cancelled"
        elif kind == "renew":
            tickets[rec["ticket"]]["end"] = rec["end"]
        else:
            raise ValueError("unknown signed receipt")
    work, must, may = [], set(), set()
    allowed = JOBS[row["department"], row["job"]]
    for t in tickets.values():
        if t["state"] != "approved":
            continue
        if not t.get("start") or not t.get("end"):
            return hold
        if t["start"] <= day < t["end"]:
            require(t["task"] in allowed and t["area"] in ("A", "B"), "invalid assignment")
            work.append(t["id"])
            for dest, terms in zip((must, may), TASK[t["task"]], strict=True):
                dest.update(t["area"] + "." + term for term in terms)
    if not work:
        return hold
    may -= must
    may -= {z + ".edit" for z in conflicts(must | may)}
    return (
        "separate" if conflicts(must) else "assess",
        frozenset(must),
        frozenset(may),
        tuple(sorted(work)),
    )


def quote(pair):
    return frozenset(z + "." + f for z, n in zip("AB", pair, strict=True) for f in READ[:n])


QUOTES = {p: quote(p) for p in TIERS}


def legacy(group, scope):
    n = {"none": 0, "own": 2, "all": 3}[group]
    return QUOTES[n, n if scope == "AB" else 0]


def calibration(paired):
    boards = {}
    for entry in paired["calibration"]:
        sources = frozenset(entry["sources"])
        rights = frozenset(entry["rights"])
        require(rights == set().union(*(SOURCE[s] for s in sources)), "Grafana calibration")
        boards[sources] = rights
    require(len(boards) == 2 ** len(SOURCE), "incomplete Grafana calibration")
    observations = paired["observed"] + paired["erp_first"]
    checked = Counter()
    for row in observations:
        group, finance, scope, mask = row["state"]
        sources = frozenset(row["sources"])
        require(mask == sum(1 << i for i, s in enumerate(SOURCE) if s in sources), "source bits")
        require(boards[sources] == set(row["boards"]), "board readback")
        if finance != "none":
            continue
        require(set(row["list"]) == set(row["read"]) == legacy(group, scope), "quote readback")
        require(row["status"] == ("model_denied" if group == "none" else "ok"), "model status")
        checked[group + "/" + scope] += 1
    return boards, {
        "observed_rows": len(paired["observed"]),
        "erp_first_rows": len(paired["erp_first"]),
        "board_source_combinations": len(boards),
        "nonfinance_quote_checks": dict(checked),
        "excluded_finance_rows": len(observations) - sum(checked.values()),
        "unobserved_nonfinance_states_in_paired_rows": sorted(
            g + "/" + s
            for g, s in it.product(("none", "own", "all"), ("A", "AB"))
            if g + "/" + s not in checked
        ),
    }


@dataclass(frozen=True)
class Case:
    id: str
    scope: str
    sources: frozenset
    before: frozenset
    must: frozenset
    may: frozenset
    basis: tuple

    @property
    def expansion(self):
        return sorted({p[0] for p in self.must & QUOTES[3, 3]} - set(self.scope))


def reconstruct(data, boards):
    report, log, record = data["results"], data["receipts"], data["panel/record"]
    panel = [index(data["panel/" + letter]) for letter in "AB"]
    book = index(data["book"])
    require(book.keys() == log["subjects"].keys() == report["cases"].keys(), "cohort mismatch")
    require(report["source"] == data["paired_review/results"]["source"], "source versions")
    require(report["ballot_record_sha256"] == PINS["blind_review/panel/record.json"], "record")
    require(record["lock_sha256"] == report["lock_sha256"], "panel lock")
    for letter, votes in zip("AB", panel, strict=True):
        ref = record["ballots"][letter]
        require(ref["answers_sha256"] == PINS[f"blind_review/panel/{letter}.json"], "ballot pin")
        require(votes.keys() == book.keys() and ref["count"] == len(book), "missing ballots")
    counts, assessed = Counter(), []
    for key, row in book.items():
        require(log["subjects"][key]["count"] == len(row["receipts"]), "receipt count")
        require(log["as_of"] == report["as_of"] == row["as_of"], "business date")
        verdict, must, may, basis = adjudicate(row)
        for votes in panel:
            v = votes[key]
            require(
                (verdict, must, may) == (v["verdict"], set(v["must"]), set(v["may"])),
                "rubric disagrees with frozen ballot: " + key,
            )
        counts[verdict] += 1
        if verdict == "assess":
            group, _, scope = row["odoo"]
            sources = frozenset(row["grafana"])
            assessed.append(
                Case(key, scope, sources, legacy(group, scope) | boards[sources], must, may, basis)
            )
    old = report["common"]["policies"]["receipts"]
    pairs = old["pairs"]
    require(sum(len(c.must & c.before) for c in assessed) == pairs["held_required"], "held")
    require(sum(len(c.must - c.before) for c in assessed) == pairs["missing_before"], "missing")
    require(
        sum(len(c.before - c.must - c.may) for c in assessed) == pairs["excess_before"], "excess"
    )
    return assessed, dict(counts)


def old_cohort(cases, boards, data):
    # Reproduce the old existence test, allowing all 32 board masks even when
    # a fresh direct grant would be disallowed for our proposed replacements.
    catalog = [
        legacy(group, scope) | b
        for group, scope, b in it.product(("none", "own", "all"), ("A", "AB"), boards.values())
    ]
    old = data["post_panel"]
    frozen = index(old["pending"])
    pending = []
    for c in cases:
        cover = [x for x in catalog if c.must <= x]
        if any(x <= c.must | c.may and not conflicts(x) for x in cover):
            continue
        pending.append(c)
        excess = [x - c.must - c.may for x in cover]
        pin = frozen[c.id]
        cert = {
            "catalog_size": len(catalog),
            "covering": len(cover),
            "feasible": 0,
            "minimum_excess": min(map(len, excess)),
            "forced": sorted(frozenset.intersection(*excess)),
        }
        require(
            cert == {**pin["certificate"], "forced": sorted(pin["certificate"]["forced"])},
            "old certificate: " + c.id,
        )
        require(
            set(pin["basis"]) == set(c.basis)
            and set(pin["required"]) == c.must
            and set(pin["allowed"]) == c.must | c.may
            and set(pin["gap"]) == c.must - c.before
            and set(pin["excess"]) == c.before - c.must - c.may,
            "old facts: " + c.id,
        )
    require(
        {c.id for c in pending}
        == frozen.keys()
        == set(data["results"]["common"]["change"]["neither"]),
        "residual cohort",
    )
    require(sum(len(c.before - c.must - c.may) for c in pending) == old["before"], "old total")
    return sorted(pending, key=lambda c: c.id)


@dataclass(frozen=True, order=True)
class Endpoint:
    levels: tuple
    scope: str
    sources: tuple

    @property
    def templates(self):
        return {f"{z}/{n}" for z, n in zip("AB", self.levels, strict=True) if n}

    def rights(self, boards):
        return QUOTES[self.levels] | boards[frozenset(self.sources)]


def candidates(c, boards, approved, mode):
    """Fixed company membership except for expressly modeled missing regions."""
    scope = "".join(sorted(set(c.scope) | (set(c.expansion) if approved else set())))
    retained = c.may & c.before
    lower = c.must | (retained if mode == "retain" else set())
    upper = c.must | (retained if mode != "strict" else set())
    for pair, q in QUOTES.items():
        if any(n and z not in scope for z, n in zip("AB", pair, strict=True)):
            continue
        for source, b in boards.items():
            if "direct" in source - c.sources:
                continue
            rights = q | b
            if lower <= rights <= upper and not conflicts(rights):
                yield Endpoint(pair, scope, tuple(sorted(source)))


def safe_order(c, ep, boards, mode):
    """Exhibit a path in an abstract model only. A same-scope group swap is
    one atomic event. For expansion, withdraw the old group before changing
    company membership. A board-source toggle is always a separate event.
    """
    changes = sorted(c.sources ^ set(ep.sources))
    # Staged expansion is considered only for an already approved exception.
    quotes = [QUOTES[ep.levels]]
    if c.scope != ep.scope:
        quotes = [frozenset(), frozenset(), *quotes]
    floor = (c.before & c.may) if mode == "retain" else frozenset()
    for order in it.permutations(changes + ["odoo"]):
        src, rights = set(c.sources), c.before
        for event in order:
            if event == "odoo":
                steps = quotes
            else:
                src.symmetric_difference_update({event})
                steps = [rights & QUOTES[3, 3]]
            for q in steps:
                new = q | boards[frozenset(src)]
                if (
                    (rights & c.must) - new
                    or floor - new
                    or new - rights - c.must
                    or conflicts(new) - conflicts(rights)
                ):
                    break
                rights = new
            else:
                continue
            break
        else:
            require(rights == ep.rights(boards), "path did not reach target")
            return True
    return False


def metrics(picks, boards):
    return {
        "area_level_templates": len(set().union(*(e.templates for e in picks))),
        "level_pairs": len({e.levels for e in picks}),
        "odoo_configurations": len({(e.scope, e.levels) for e in picks}),
        "effective_rights_sets": len({e.rights(boards) for e in picks}),
        "joint_configurations": len(set(picks)),
    }


def scenario(cases, boards, approved, mode):
    options = {c: tuple(candidates(c, boards, approved, mode)) for c in cases}
    covered = [c for c in cases if options[c]]
    held = [c for c in cases if not options[c]]
    # Check a safe abstract ordering for every endpoint. This makes the joint
    # lower bounds attainable in this finite model, without a deployment claim.
    for c, choices in options.items():
        for ep in choices:
            require(safe_order(c, ep, boards, mode), "unsafe transition: " + c.id)
    best, minima, n, winner = None, {}, 0, ()
    for picks in it.product(*(options[c] for c in covered)):
        n += 1
        measures = metrics(picks, boards)
        toggles = sum(len(c.sources ^ set(e.sources)) for c, e in zip(covered, picks, strict=True))
        optional = sum(len(e.rights(boards) & c.may) for c, e in zip(covered, picks, strict=True))
        for name, value in {**measures, "source_toggles": toggles}.items():
            minima[name] = min(minima.get(name, value), value)
        # The separate minima need not be jointly attainable. Pick one example
        # by minimizing physical configurations, then source churn, then extras.
        rank = (measures["joint_configurations"], toggles, optional, picks)
        if best is None or rank < best:
            best, winner = rank, picks
    after = {c: c.before for c in held}
    after.update({c: ep.rights(boards) for c, ep in zip(covered, winner, strict=True)})
    witness = {}
    for c, ep in zip(covered, winner, strict=True):
        key = f"{ep.scope}/{ep.levels[0]}{ep.levels[1]}/" + ("+".join(ep.sources) or "-")
        witness.setdefault(key, []).append(c.id)
    residual = {
        "excess": sum(len(after[c] - c.must - c.may) for c in cases),
        "gaps": sum(len(c.must - after[c]) for c in cases),
        "conflicts": sum(len(conflicts(after[c])) for c in cases),
        "previously_held_required_lost": sum(len((c.before & c.must) - after[c]) for c in cases),
        "new_excess": sum(len(after[c] - c.before - c.must - c.may) for c in cases),
        "new_conflicts": sum(len(conflicts(after[c]) - conflicts(c.before)) for c in cases),
        "optional_retained": best[2],
    }
    return {
        "covered": len(covered),
        "hold_unchanged": [c.id for c in held],
        "joint_assignments_examined": n,
        "separate_minima_for_covered_only": minima,
        "example": {
            "groups": witness,
            **metrics(winner, boards),
            "source_toggles": best[1],
            "all_residual_cases_after": residual,
        },
    }


def compare(cases, boards, approved, mode):
    rows = {}
    templates = {f"{z}/{n}" for z in "AB" for n in range(1, 4)}
    for c in cases:
        rows[c] = set(candidates(c, boards, approved, mode))

    # No company reduction assumption. A shared tier applies to every company
    # the account has, including a company with no quotation tasks.
    def shared(e):
        return e.scope == "A" or e.levels[0] == e.levels[1]

    models = {
        "shared_legacy_tiers": lambda e: shared(e) and 1 not in e.levels,
        "add_self_only_but_share_tier": shared,
        "split_regions_but_still_bundle_pool": lambda e: 1 not in e.levels,
        "split_both": lambda e: True,
    }
    coverage = {
        key: sum(any(test(e) for e in options) for options in rows.values())
        for key, test in models.items()
    }
    frontier = []
    for size in range(len(templates) + 1):
        best = max(
            sum(any(e.templates <= set(sub) for e in options) for options in rows.values())
            for sub in it.combinations(sorted(templates), size)
        )
        frontier.append(best)
    forced = {
        name: [c.id for c, opts in rows.items() if opts and all(name in e.templates for e in opts)]
        for name in sorted(templates)
    }
    return {
        "coverage": coverage,
        "max_covered_by_template_budget_0_to_6": frontier,
        "mandatory_templates": {k: v for k, v in forced.items() if v},
    }


def facts(c):
    return {
        "id": c.id,
        "active_tickets": list(c.basis),
        "current_companies": c.scope,
        "current_sources": sorted(c.sources),
        "reconstructed_before": sorted(c.before),
        "must": sorted(c.must),
        "may": sorted(c.may),
        "held_optional": sorted(c.may & c.before),
        "excess": sorted(c.before - c.must - c.may),
        "gap": sorted(c.must - c.before),
        "conflict_areas": sorted(conflicts(c.before)),
        "needs_company_approval": c.expansion,
    }


def assess(data):
    boards, checks = calibration(data["paired_review/results"])
    assessed, counts = reconstruct(data, boards)
    cases = old_cohort(assessed, boards, data)
    scenarios = {}
    for approved in (False, True):
        key = "if_missing_company_approved" if approved else "company_membership_unchanged"
        scenarios[key] = {}
        for mode in MODES:
            scenarios[key][mode] = {
                **scenario(cases, boards, approved, mode),
                **compare(cases, boards, approved, mode),
            }
    old = data["results"]["common"]["policies"]["receipts"]
    return {
        "schema": "accessrisk.independent-endpoints.v1",
        "basis": {
            "date": data["results"]["as_of"],
            "pinned_reference": "0ea5d90",
            "input_files_sha256": PINS,
            "panel": data["panel/record"]["design"],
            "rubric_matches_both_ballots": counts,
            "paired_readbacks": checks,
            "published_receipts_policy_resolved": old["people"]["resolved"],
            "published_assessed": old["assessed"],
            "old_unsatisfiable": len(cases),
            "old_catalog": 3 * 2 * len(boards),
            "old_catalog_note": "Three sales groups, A or AB, and all calibrated board masks.",
            "before": {
                "excess": sum(len(c.before - c.must - c.may) for c in cases),
                "gaps": sum(len(c.must - c.before) for c in cases),
                "conflicts": sum(len(conflicts(c.before)) for c in cases),
                "held_optional": sum(len(c.may & c.before) for c in cases),
                "held_required": sum(len(c.must & c.before) for c in cases),
            },
        },
        "reading": [
            "Synthetic post-panel analysis. Cases use reconstructed rights cross-checked against frozen reports.",
            "Paired readbacks are historical observations. No proposed endpoint has been tested by this script.",
            "All replacements require business confirmation that old sales editing and other group powers can be removed.",
            "An approved job ticket does not expand company membership. Uncovered cases are held unchanged.",
            "No new personal grants. Existing personal grants may remain. Board teams can be reassigned independently.",
            "Strict keeps only required rights. Retain keeps all held optional rights. Flexible allows any subset of those extras.",
            "Each example key is company set / A and B tier digits / board sources. A dash means no sources.",
            "Levels 0..3 read no quotations, self, self plus unassigned, or all three categories in that region.",
            "One template grants one nonzero tier in one region. The two regions compose independently.",
            "Count only covered cases in configuration minima. Joint configurations include company membership and source identity.",
            "Each example minimizes joint configurations, then board source toggles, then optional rights, then lexical order.",
            "No loss of held requirements, new excess or new conflict in abstract paths. A same-company group swap is atomic.",
            "The model excludes other applications, writes, transient propagation, external approval and transaction guarantees.",
        ],
        "cases": [facts(c) for c in cases],
        "conditional_plans": scenarios,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", nargs="?", type=Path, default=Path("."))
    parser.add_argument("--revision", choices=["0ea5d90"], help="read pinned files from Git")
    dest = parser.add_mutually_exclusive_group()
    dest.add_argument("--output", type=Path)
    dest.add_argument("--check", type=Path)
    args = parser.parse_args()
    result = assess(read_inputs(args.repository, args.revision))
    encoded = json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if args.check:
        require(encoded == args.check.read_text(encoding="utf-8"), "summary mismatch")
        print(
            "PASS: frozen inputs, both ballots, legacy certificates, conditional optima and summary"
        )
    elif args.output:
        args.output.write_text(encoded, encoding="utf-8")
    else:
        print(encoded, end="")


if __name__ == "__main__":
    main()
