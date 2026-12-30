"""Support checks on fresh quotation fixtures, outside the twelve-person denominator."""

from accessrisk.quote_scope import TIERS

CARDS = [
    ("Grid", "own/none", "AB", []),
    ("Overlay", "own/none", "A", []),
    ("Rollback", "own/none", "A", []),
    ("Unchanged", "all/none", "AB", []),
]


def exercise(f, reverse):
    checks = {"unmanaged_before": f.query("Unchanged", "AB")}
    grid = {}
    for tier in TIERS[::-1] if reverse else TIERS:
        f.swap("Grid", tier, "AB")
        grid[tier] = {ctx: f.query("Grid", ctx) for ctx in ("A", "B", "AB")}
    checks["grid"] = grid
    checks["old"] = f.query("Overlay", "A")
    f.append("Overlay", "additive")
    checks["add"] = f.query("Overlay", "A")
    f.swap("Overlay", "10", "A")
    checks["replaced"] = f.query("Overlay", "A")
    f.append("Overlay", "sales_team.group_sale_salesman_all_leads")
    checks["late_sales"] = f.query("Overlay", "A")
    checks["late_denied"] = f.read_only("Overlay", "A", "A.self")
    f.append("Overlay", "A2")
    checks["duplicate"] = f.query("Overlay", "A")
    checks["original"] = f.query("Rollback", "A")
    f.swap("Rollback", "02", "AB", rollback=True)
    f.check("Rollback", {"sales": "own", "companies": "A"})
    checks["rolled_back"] = f.query("Rollback", "A")
    checks["unmanaged_after"] = f.query("Unchanged", "AB")
    return checks
