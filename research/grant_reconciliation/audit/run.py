"""Choose checks for the east order duty from a frozen PostgreSQL status grid."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path[:0] = [str(HERE.parents[2] / "src"), str(HERE.parents[2])]

from research.grant_reconciliation import run as duties
from research.grant_reconciliation.audit import verify
from research.grant_reconciliation.database import run as pg

CELLS = tuple(f"{r}.{c}" for r in pg.grid.AREAS for c in pg.grid.COLUMNS)
ROW_ORDER = tuple(range(len(CELLS)))
REQUIRED = ROW_ORDER[:6]
PHONE = CELLS.index("east.phone")
# Same six cells as minimize.py's independent exposure optimum. Reorder for early pruning.
SPARSE = tuple(
    CELLS.index(key)
    for key in (
        "east.order_id",
        "south.phone",
        "west.case_status",
        "north.service",
        "south.state",
        "east.control_only",
    )
)
OUTPUT = HERE / "results.json"


def read_grid():
    raw = pg.RESULTS.read_bytes()
    data = json.loads(raw)
    pg.verify(data)
    if raw != pg.encode(data):
        raise ValueError("Noncanonical grid")
    return data, hashlib.sha256(raw).hexdigest()


def visible_errors(row):
    """Direct missing or excess visibility, ignoring unknowns and value correctness."""
    return [i for i, s in enumerate(row) if s != "U" and (s == "V") != (i in REQUIRED)]


class Audit:
    """One bit per recorded setting. A U supplies no constraint, including on retries."""

    def __init__(self, rows):
        self.rows = tuple(rows)
        if len(self.rows) != pg.SIZE or any(
            type(r) is not str or len(r) != len(CELLS) or set(r) - set("VFD") for r in self.rows
        ):
            raise ValueError("Use complete V/F/D records from the validated grid")
        (self.target,) = (i for i, row in enumerate(self.rows) if not visible_errors(row))
        self.goal = self.rows[self.target]
        self.all = (1 << len(self.rows)) - 1
        self.index = [
            {s: sum(1 << i for i, value in enumerate(col) if value == s) for s in "VFD"}
            for col in zip(*self.rows, strict=True)
        ]

    def choose(self, candidates, unknown=()):
        # If the answer agrees with the target, which question leaves the fewest
        # alternatives? Prefer fresh observations, then the approved phone, then row order.
        def score(i):
            keep = candidates & self.index[i][self.goal[i]]
            return keep.bit_count(), i in unknown, i != PHONE, i

        return min(ROW_ORDER, key=score)

    def schedule(self):
        survivors = self.all
        selected = []
        while survivors.bit_count() > 1:
            i = self.choose(survivors)
            selected.append(i)
            survivors &= self.index[i][self.goal[i]]
        return tuple(selected)

    def order(self, name):
        first = {"paired": self.schedule(), "row": (), "sparse": SPARSE}[name]
        return first + tuple(i for i in ROW_ORDER if i not in first)

    def assess(self, observations):
        """Accept distinct (region.column, state) pairs for one synthetic snapshot."""
        seen = {}
        survivors = self.all
        for name, state in observations:
            if name not in CELLS or type(state) is not str or state not in {"V", "F", "D", "U"}:
                raise ValueError("Use region.column and a single V, F, D or U")
            i = CELLS.index(name)
            if i in seen:
                raise ValueError("Each cell may occur only once")
            seen[i] = state
            if state != "U":
                survivors &= self.index[i][state]
        compatible = bool(survivors & (1 << self.target))
        if not survivors:
            status = "outside_grid"
        elif not compatible:
            status = "target_excluded"
        elif survivors.bit_count() == 1:
            status = "target_only"
        else:
            status = "ambiguous"

        known = "".join(seen.get(i, "U") for i in ROW_ORDER)
        unknown = [i for i in seen if seen[i] == "U"]
        report = {
            "target": self.target,
            "model_status": status,
            "compatible_settings": survivors.bit_count(),
            "observations": {CELLS[i]: seen[i] for i in seen},
            "unchecked_or_unknown": known.count("U"),
            "direct_visibility_errors": [CELLS[i] for i in visible_errors(known)],
            "phone_value": "not_assessed",
            "next": None,
            "counterexample": None,
        }
        if status == "ambiguous":
            q = self.choose(survivors, unknown)
            keep = survivors & self.index[q][self.goal[q]]
            report["next"] = {
                "cell": CELLS[q],
                "retry_unknown": q in unknown,
                "expected": self.goal[q],
                "alternatives_if_expected": keep.bit_count() - 1,
            }
            # Show a real, compatible setting whose next answer would differ.
            options = survivors ^ keep
            other = min(
                (i for i in range(len(self.rows)) if (options >> i) & 1),
                key=lambda i: ((i ^ self.target).bit_count(), i),
            )
            row = self.rows[other]
            report["counterexample"] = {
                "setting": other,
                "answer": row[q],
                "visibility_errors": [CELLS[i] for i in visible_errors(row)],
            }
        return report


def profile(rows, target, order, *, binary=False):
    """Counterexamples still consistent with target answers at every budget."""
    remaining = set(range(len(rows))) - {target}
    counts = [len(remaining)]
    for i in order:
        if binary:
            remaining = {j for j in remaining if (rows[j][i] == "V") == (rows[target][i] == "V")}
        else:
            remaining = {j for j in remaining if rows[j][i] == rows[target][i]}
        counts.append(len(remaining))
    return {
        "order": [CELLS[i] for i in order],
        "remaining": counts,
        "first_unique": counts.index(0) if 0 in counts else None,
        "visible_on_target": [CELLS[i] for i in order if rows[target][i] == "V"],
    }


def study(data, digest):
    rows = data["cells"]
    model = Audit(rows)
    paired = model.schedule()
    # With D/F merged, probe five non-selector fields in the east, the control,
    # then one selector in each other region. Independent witnesses certify the bound.
    binary = (2, 0, 3, 4, 5, 6, 8, 15, 22)
    strategies = {
        "paired": profile(rows, model.target, paired),
        "row": profile(rows, model.target, ROW_ORDER),
        "sparse": profile(rows, model.target, SPARSE),
        "approved_only": profile(rows, model.target, REQUIRED),
        "paired_binary": profile(rows, model.target, paired, binary=True),
        "binary": profile(rows, model.target, binary, binary=True),
    }
    bad = next(
        case
        for case in duties.recorded(duties.SNAPSHOT.read_bytes())["cases"]
        if case["id"] == "bad_mask"
    )
    mask_row = "".join(state[0].upper() for row in bad["cells"] for state in row)
    if mask_row != model.goal or bad["mask"][0] != "mismatch":
        raise ValueError("The separate recorded mask control changed")
    return {
        "schema": "grant-audit/1",
        "postgres": data["postgres"],
        "input_sha256": digest,
        "synthetic": True,
        "database_queries": 0,
        "target": model.target,
        "settings": len(rows),
        "strategies": strategies,
        "independent_checks": verify.check(rows, model.target, paired, strategies),
        "separate_mask_control": {"case": bad["id"], "same_28_statuses": True, "east": "mismatch"},
    }


def encode(result):
    return (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="recompute and check the report")
    mode.add_argument("--print", action="store_true", help="emit the full study")
    mode.add_argument("--case", type=int, metavar="SETTING", help="replay a sampled prefix")
    mode.add_argument("--observe", nargs="+", metavar="REGION.COLUMN=V|F|D|U")
    parser.add_argument("--budget", type=int, help="0 to 28 for --case (default 3)")
    parser.add_argument(
        "--order", choices=("paired", "row", "sparse"), help="--case only, default paired"
    )
    args = parser.parse_args()
    if args.case is None and (args.budget is not None or args.order):
        parser.error("--budget and --order require --case")
    data, digest = read_grid()
    if args.check or args.print:
        result = study(data, digest)
        raw = encode(result)
        if args.check:
            if raw != OUTPUT.read_bytes():
                raise SystemExit("Audit report differs")
            print("Verified all settings, budget bounds, baselines and visibility stress cases.")
        else:
            sys.stdout.buffer.write(raw)
        return
    model = Audit(data["cells"])
    if args.case is not None:
        k = args.budget if args.budget is not None else 3
        if not (0 <= args.case < len(model.rows) and 0 <= k <= len(CELLS)):
            parser.error("Use a setting from 0 to 1023 and a budget from 0 to 28")
        order = model.order(args.order or "paired")
        pairs = [(CELLS[i], model.rows[args.case][i]) for i in order[:k]]
    else:
        pairs = [item.split("=", 1) for item in args.observe]
    try:
        result = model.assess(pairs)
    except ValueError as exc:
        parser.error(str(exc))
    if args.case is not None:
        result["replay"] = {
            "setting": args.case,
            "order": args.order or "paired",
            "next_in_order": CELLS[order[k]] if k < len(order) else None,
            "visible": sum(state == "V" for _, state in pairs),
            "visible_phone": sum(state == "V" and name.endswith(".phone") for name, state in pairs),
        }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
