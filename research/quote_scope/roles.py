"""Odoo fixture roles for a blank, disposable Sales database.

Only local numeric IDs created in this database become part of a record rule.
No rule text, target address or credentials are accepted from the outside.
"""

from itertools import combinations

from accessrisk.quote_scope import TIERS
from accessrisk.term_review import check
from research.odoo_sales import native as sales


def _domain(groups, companies, line):
    # Each term is a fixed fragment. A company selector by itself is never sufficient.
    owner = "order_id.user_id" if line else "user_id"
    state = "order_id.state" if line else "state"
    terms = []
    for region in "AB":
        a, b, c = [groups[region + str(i)] for i in (1, 2, 3)]
        kind = (
            f"((1, '=', 1) if {c} in user.groups_id.ids "
            f"else ('{owner}', 'in', [user.id, False]) if {b} in user.groups_id.ids "
            f"else ('{owner}', '=', user.id) if {a} in user.groups_id.ids "
            "else (0, '=', 1))"
        )
        terms.append(f"'&', ('company_id', '=', {companies[region]}), {kind}")
    return f"['&', ('{state}', '=', 'draft'), '|', {terms[0]}, {terms[1]}]"


def install(env, companies):
    """A base read ACL, independent regional selectors and conditional global ceilings."""
    groups = {
        key: env["res.groups"].create({"name": "Quote study " + key}).id
        for key in ["reader", "additive", *[z + level for z in "AB" for level in "123"]]
    }
    check(all(type(i) is int and i > 0 for i in [*groups.values(), *companies.values()]), "Bad ID")
    guard = f"{groups['reader']} in user.groups_id.ids"
    invalid = " or ".join(
        f"({groups[z + a]} in user.groups_id.ids and {groups[z + b]} in user.groups_id.ids)"
        for z in "AB"
        for a, b in combinations("123", 2)
    )
    deny = "[(0, '=', 1)]"
    for model in ("sale.order", "sale.order.line", "sale.report"):
        mid = env["ir.model"]._get_id(model)
        if model != "sale.report":
            env["ir.model.access"].create(
                {
                    "name": f"Quote study read {model}",
                    "model_id": mid,
                    "group_id": groups["reader"],
                    "perm_read": True,
                    "perm_create": False,
                    "perm_write": False,
                    "perm_unlink": False,
                }
            )
            read = _domain(groups, companies, model == "sale.order.line")
            read = f"({deny} if {invalid} else {read})"
        else:
            read = deny
        for mode, domain in (("read", read), ("mutate", deny)):
            # A group rule could be widened by a second group. Global rules intersect.
            env["ir.rule"].create(
                {
                    "name": f"Quote study ceiling {model} {mode}",
                    "model_id": mid,
                    "domain_force": f"{domain} if {guard} else []",
                    "perm_read": mode == "read",
                    "perm_write": mode == "mutate",
                    "perm_create": mode == "mutate",
                    "perm_unlink": mode == "mutate",
                }
            )
    # Negative control: a narrower *group* rule without replacing the existing Sales role.
    env["ir.rule"].create(
        {
            "name": "Quote study additive own records",
            "model_id": env["ir.model"]._get_id("sale.order"),
            "groups": [(6, 0, [groups["additive"]])],
            "domain_force": "[('user_id', '=', user.id)]",
            "perm_read": True,
            "perm_write": False,
            "perm_create": False,
            "perm_unlink": False,
        }
    )
    return groups


def selectors(profile):
    check(profile in TIERS, "Unknown regional tier")
    return ["reader", *[z + n for z, n in zip("AB", profile, strict=True) if n != "0"]]


def replace(env, account, groups, company, profile, firms):
    """One transaction replaces the fixture's Sales role and the company set together."""
    check(firms == "AB" or (firms == "A" and profile[1] == "0"), "Company boundary")
    base = sales.settings(env, "none", [company[z] for z in firms])
    base["groups_id"][0][2].extend(groups[key] for key in selectors(profile))
    account.write(base)


def verify_role(env, account, groups, company, profile, firms):
    check(
        set(account.company_ids.ids) == {company[z] for z in firms}
        and account.company_id.id == company["A"],
        "Company drift",
    )
    expected = set(selectors(profile)) if profile in TIERS else set()
    known = {name for name, i in groups.items() if i in account.groups_id.ids}
    check(known == expected, "Unexpected selector or profile")
    actual_roles = {
        g for g in set().union(*sales.GROUPS.values()) if env.ref(g) in account.groups_id
    }
    expected = set(sales.GROUPS.get(profile, []))
    if profile == "all":
        expected.update(sales.GROUPS["own"])
    check(actual_roles == expected, "Sales or finance drift")
