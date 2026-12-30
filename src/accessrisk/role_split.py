"""A scoped substitution study for the measured East sales panel.

A role design is not an access grant. The caller supplies a separately reconciled
membership census and the business owner confirms where a read-only job is viable.
No Odoo configuration is written. The regular cross-system catalog is unchanged.
"""

from .cross_review import ordered
from .term_review import (
    boundary,
    check,
    day,
    expand,
    keys,
    sequence,
    unique,
    validate,
)

ORDER = frozenset(f"{region}.{kind}" for region in "AB" for kind in ("self", "pool", "peer"))
SALES = ("sales",)
NARROW = ("narrow",)
BOTH = SALES + NARROW
MEMBERSHIPS = ((), NARROW, SALES, BOTH)
PANEL = "accessrisk.sales-panel.v1"
PLAN = "accessrisk.sales-proposal.v1"


def join_panel(roster, scope, model):
    """Bind HR, subject, ERP, revision and all active tickets before projecting read scope."""
    definitions = validate(roster, model)
    keys(scope, "schema as_of members")
    check(
        scope["schema"] == PANEL and day(scope["as_of"]) == day(roster["as_of"]),
        "Wrong panel or review date",
    )
    checked = {}
    ids = set()
    for item in sequence(scope["members"], 100):
        keys(
            item,
            "id erp revision department job tickets required allowed in_scope read_only_confirmed",
        )
        unique(item["id"], ids)
        check(
            type(item["revision"]) is int
            and all(type(item[n]) is bool for n in ("in_scope", "read_only_confirmed")),
            "Require explicit revision, scope and read-only confirmation",
        )
        checked[item["id"]] = item
    check(
        checked.keys() == {w["id"] for w in roster["people"]},
        "Reconcile the complete membership panel first",
    )

    result = []
    for person in sorted(roster["people"], key=lambda p: p["id"]):
        owner = checked[person["id"]]
        check(
            (owner["erp"], owner["revision"]) == (person["erp"], person["revision"]),
            "Account or revision mismatch",
        )
        check(person["odoo"] == ["own", "none", "A"], "Outside the measured East sales panel")
        check(
            person["complete"] and person["confirmed_on"] == roster["as_of"],
            "Incomplete or stale duty snapshot",
        )
        now = boundary(expand(person["tickets"], definitions), roster["as_of"])
        required = ORDER.intersection(now["required"])
        allowed = ORDER.intersection(now["allowed"])
        check("A.self" in required, "Check other duties before considering role removal")
        check(
            (owner["department"], owner["job"]) == (person["department"], person["job"])
            and owner["tickets"] == sorted(now["active"])
            and owner["required"] == ordered(required)
            and owner["allowed"] == ordered(allowed),
            "Role, active tickets or approved sales scope changed",
        )
        result.append(
            {
                **{k: person[k] for k in ("id", "erp", "department", "job", "revision")},
                "tickets": sorted(now["active"]),
                "required": ordered(required),
                "allowed": ordered(allowed),
                "in_scope": owner["in_scope"],
                "read_only_confirmed": owner["read_only_confirmed"],
            }
        )
    return result


def select_roles(panel, catalog):
    """Minimize surplus allowed reads, then memberships and changes for independent accounts.

    The only shared operation considered here is an all-member *comparison*. Edits to
    a shared definition and implicit changes to bystanders are outside the choice set.
    No cross-person constraints besides the fixed scope: the additive objective separates.
    """
    check(
        type(catalog) is dict
        and catalog.keys() == set(MEMBERSHIPS)
        and all(type(v) is frozenset and v <= ORDER for v in catalog.values()),
        "Incomplete or unsupported read catalog",
    )
    check(
        catalog[SALES] == catalog[BOTH] == frozenset({"A.pool", "A.self"})
        and catalog[NARROW] == frozenset({"A.self"})
        and not catalog[()],
        "Sales role evidence changed",
    )
    plan = []
    issues = []
    for person in panel:
        required, allowed = set(person["required"]), set(person["allowed"])
        allowed_roles = (
            MEMBERSHIPS if person["in_scope"] and person["read_only_confirmed"] else (SALES,)
        )
        feasible = [roles for roles in allowed_roles if required <= catalog[roles] <= allowed]
        if not feasible:
            reason = (
                "outside_scope"
                if not person["in_scope"]
                else "confirm_other_duties"
                if not person["read_only_confirmed"]
                else "no_matching_read_role"
            )
            issues.append({"id": person["id"], "reason": reason})
            continue
        choice = min(feasible, key=lambda r: (len(catalog[r] - required), len(r), r != SALES, r))
        plan.append(
            {
                "id": person["id"],
                "erp": person["erp"],
                "from": list(SALES),
                "to": list(choice),
                "method": "replace_membership_in_one_commit" if choice != SALES else "keep",
                "model_acl_lost": ["write", "create"] if choice == NARROW else [],
                "verify_reads": ordered(catalog[choice]),
                "verify_denials": ordered(ORDER - catalog[choice]),
                "kept": ordered(catalog[SALES] & catalog[choice]),
                "removed": ordered(catalog[SALES] - catalog[choice]),
                "added": ordered(catalog[choice] - catalog[SALES]),
                "optional_removed": ordered((catalog[SALES] - catalog[choice]) & allowed),
            }
        )
    # Never emit a partial substitution sheet for an infeasible batch.
    changed = any(row["from"] != row["to"] for row in plan)
    return {
        "status": "hold" if issues else "review" if changed else "unchanged",
        "issues": issues,
        "proposals": [] if issues else plan,
    }


def propose(roster, scope, model, catalog):
    panel = join_panel(roster, scope, model)
    return {
        "schema": PLAN,
        "as_of": roster["as_of"],
        "scope": "sale.order.read",
        "people": panel,
        **select_roles(panel, catalog),
    }


def differences(person, observed, prior):
    required, allowed = set(person["required"]), set(person["allowed"])
    reads, old = set(observed["read"]), set(prior["read"])
    return {
        "missing": ordered(required - reads),
        "extra": ordered(reads - allowed),
        "dropped": ordered(old - reads),
        "added": ordered(reads - old),
        "optional_dropped": ordered((old - reads) & (allowed - required)),
        "outside_scope_change": not person["in_scope"]
        and any(prior[k] != observed[k] for k in ("groups", "read_ids", "operations")),
    }
