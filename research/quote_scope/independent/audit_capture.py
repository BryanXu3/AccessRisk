"""Reconcile synthetic quotation captures against the independent frozen audit.

Python 3.12 -ISB audit_capture.py REPOSITORY FORWARD.json [REVERSE.json]
Only observations are adjudicated. Controls, probe stability, runtime, and the
provenance or authenticity of a claimed readback require separate checks.
"""

import argparse
import hashlib
import importlib.util
import itertools
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

# With -I, the script directory is not on sys.path. Load just the sibling audit.
_spec = importlib.util.spec_from_file_location(
    "independent_assess", Path(__file__).with_name("assess.py")
)
ref = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ref)
require = ref.require

ARMS = {"fixed": (False, "strict"), "expanded": (True, "strict"), "keep": (True, "retain")}
MODELS = {"sale.order", "sale.order.line"}


def inputs(repository, revision):
    data = ref.read_inputs(repository, revision)
    boards, _ = ref.calibration(data["paired_review/results"])
    cases, _ = ref.reconstruct(data, boards)
    residual = ref.old_cohort(cases, boards, data)
    groups = {x["id"]: x["odoo"][0] for x in data["book"]}
    return {c.id: c for c in residual}, boards, groups


def tokens(value, where):
    require(isinstance(value, list) and all(isinstance(s, str) for s in value), where)
    require(len(set(value)) == len(value), "duplicate entry: " + where)
    return frozenset(value)


@dataclass(frozen=True)
class State:
    sales: str
    companies: str
    sources: frozenset
    rights: frozenset
    system: str

    def semantic(self):
        return [self.sales, self.companies, sorted(self.sources), sorted(self.rights), self.system]


def readback(row, boards, tag):
    sales, scope = row["sales"], row["companies"]
    require(isinstance(sales, str) and scope in ("A", "AB"), tag + " scope")
    sources = tokens(row["sources"], tag + " sources")
    require(sources in boards, tag + " unknown source")
    if sales in ("own", "all"):
        expected = ref.legacy(sales, scope)
        denied = set()
    else:
        require(len(sales) == 2 and set(sales) <= set("0123"), tag + " level pair")
        require(scope == "AB" or sales[1] == "0", tag + " out-of-company level")
        expected = ref.QUOTES[tuple(map(int, sales))]
        require(expected, tag + " no visible quotation for write checks")
        denied = MODELS
    for model in ("orders", "lines"):
        for operation in ("list", "read"):
            got = tokens(row[model][operation], f"{tag} {model}.{operation}")
            require(got == expected, f"{tag} {model}.{operation} differs from role")
    require(tokens(row["denied_updates"], tag + " updates") == denied, tag + " update evidence")
    board = tokens(row["dashboards"], tag + " dashboards")
    require(board == boards[sources], tag + " board readback")
    return State(sales, scope, sources, expected | board, row["system"])


def check_track(c, arm, rows, boards, group):
    approved, mode = ARMS[arm]
    label = f"{arm}/{c.id}"
    choices = set(ref.candidates(c, boards, approved, mode))
    trace = [readback(row, boards, f"{label}/{j}") for j, row in enumerate(rows)]
    start = State(group, c.scope, c.sources, c.before, "start")
    require(trace[0] == start, label + " start differs from frozen book")
    if not choices:
        require(not approved and c.expansion and len(trace) == 1, label + " must hold unchanged")
        return trace, False
    protected = c.before & c.may if mode == "retain" else frozenset()
    toggled = set()
    swapped = False
    for j, (prev, now) in enumerate(itertools.pairwise(trace), start=1):
        tag = f"{label}/{j}"
        if now.system == "Odoo":
            require(prev.sources == now.sources and not swapped, tag + " unrelated Odoo change")
            require(
                any(
                    (e.scope, "".join(map(str, e.levels))) == (now.companies, now.sales)
                    for e in choices
                ),
                tag + " unauthorized scope or quote target",
            )
            swapped = True
        elif now.system == "Grafana":
            require(
                (prev.sales, prev.companies) == (now.sales, now.companies), tag + " mixed systems"
            )
            changed = prev.sources ^ now.sources
            require(
                len(changed) == 1 and changed.isdisjoint(toggled), tag + " unrelated source toggle"
            )
            toggled.update(changed)
            source = next(iter(changed))
            if source in now.sources:
                require(source != "direct", tag + " new personal grant")
                require(ref.SOURCE[source] & (c.must - prev.rights), tag + " unneeded source added")
            else:
                # Removing one of two redundant grants can leave the same
                # excess until the second source has also been withdrawn.
                touches_excess = ref.SOURCE[source] & (c.before - c.must - c.may)
                redundant_direct = (
                    source == "direct" and "south" in now.sources and "B.view" in now.rights
                )
                require(touches_excess or redundant_direct, tag + " unrelated source removed")
        else:
            raise ValueError(tag + " unknown intervention")
        require((prev.rights & c.must) | protected <= now.rights, tag + " work lost")
        require(not (now.rights - prev.rights - c.must), tag + " unrelated new rights")
        require(ref.conflicts(now.rights) <= ref.conflicts(prev.rights), tag + " new conflict")
    end = trace[-1]
    require(swapped, label + " missing read-only replacement")
    endpoint = ref.Endpoint(tuple(map(int, end.sales)), end.companies, tuple(sorted(end.sources)))
    require(
        endpoint in choices and end.rights == endpoint.rights(boards), label + " wrong endpoint"
    )
    return trace, True


def aggregate(pairs):
    ends = [(c, seq[-1].rights) for c, seq, _ in pairs]
    return {
        "accounts_per_system": len(ends),
        "checkpoints": sum(len(seq) for _, seq, _ in pairs),
        "changed_to_read_only": sum(changed for _, _, changed in pairs),
        "unchanged": sorted(c.id for c, _, changed in pairs if not changed),
        "company_expansions": sorted(c.id for c, seq, _ in pairs if c.scope != seq[-1].companies),
        "board_source_changes": sum(s.system == "Grafana" for _, seq, _ in pairs for s in seq),
        "reported_update_denials": sum(2 for _, seq, _ in pairs for s in seq if s.sales.isdigit()),
        "end_required_held": sum(len(x & c.must) for c, x in ends),
        "end_optional_held": sum(len(x & c.may) for c, x in ends),
        "end_gaps": sum(len(c.must - x) for c, x in ends),
        "end_excess": sum(len(x - c.must - c.may) for c, x in ends),
        "end_conflicts": sum(len(ref.conflicts(x)) for _, x in ends),
    }


def audit(obj, baseline):
    cases, boards, groups = baseline
    require(obj["schema"] == "accessrisk.quote-observation.v1", "capture schema")
    require(type(obj["reverse"]) is bool and isinstance(obj["observations"], list), "capture shape")
    tracks, bound = defaultdict(list), {"erp": {}, "board": {}}
    for row in obj["observations"]:
        key = row["arm"], row["id"]
        require(key[0] in ARMS and key[1] in cases, "unknown arm or synthetic subject")
        require(type(row["step"]) is int and row["step"] == len(tracks[key]), "step sequence")
        for system, aliases in bound.items():
            alias = row[system]
            require(isinstance(alias, str) and alias and alias.strip() == alias, "invalid alias")
            require(aliases.setdefault(alias, key) == key, "reused account: " + system)
            require(
                not tracks[key] or tracks[key][0][system] == alias, "changed account: " + system
            )
        tracks[key].append(row)
    require(set(tracks) == {(a, i) for a in ARMS for i in cases}, "missing track")
    outcomes, semantic = {}, []
    for arm in ARMS:
        pairs = []
        for key, c in sorted(cases.items()):
            seq, changed = check_track(c, arm, tracks[arm, key], boards, groups[key])
            pairs.append((c, seq, changed))
            semantic.append([arm, key, [s.semantic() for s in seq]])
        outcomes[arm] = aggregate(pairs)
    digest = hashlib.sha256(json.dumps(semantic, separators=(",", ":")).encode()).hexdigest()
    return {
        "reverse": obj["reverse"],
        "tracks": len(tracks),
        "arms": outcomes,
        "semantic_trace_sha256": digest,
    }, semantic


def run(paths, baseline):
    require(1 <= len(paths) <= 2, "expected one or two captures")
    reports, traces = {}, {}
    for path in paths:
        raw = path.read_bytes()
        report, trace = audit(json.loads(raw), baseline)
        reverse = report["reverse"]
        require(reverse not in reports, "duplicate direction")
        report["input_sha256"] = hashlib.sha256(raw).hexdigest()
        reports[reverse], traces[reverse] = report, trace
    if len(traces) == 2:
        require(traces[False] == traces[True], "forward and reverse semantic traces differ")
    return {
        "schema": "accessrisk.independent-capture-audit.v1",
        "matched_both_directions": len(reports) == 2,
        "captures": [reports[x] for x in sorted(reports)],
        "scope": [
            "Checks the recorded observations against the pinned synthetic business review.",
            "Assumes a single atomic sales replacement and single-source board changes.",
            "Reconciles each ordered track. Cross-run comparison ignores aliases and inter-track ordering.",
            "Does not authenticate the capture, inspect controls or prove complete write isolation.",
        ],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("repository", type=Path)
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--revision", choices=["0ea5d90"])
    g = p.add_mutually_exclusive_group()
    g.add_argument("--output", type=Path)
    g.add_argument("--check", type=Path)
    args = p.parse_args()
    report = run(args.files, inputs(args.repository, args.revision))
    payload = json.dumps(report, sort_keys=True, indent=2) + "\n"
    if args.check:
        require(payload == args.check.read_text(encoding="utf-8"), "capture audit mismatch")
        print("PASS: all recorded tracks and independent audit summary")
    elif args.output:
        args.output.write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
