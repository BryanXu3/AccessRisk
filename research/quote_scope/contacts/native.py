"""Observe independent directory work on synthetic users of a disposable Odoo instance."""

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.odoo_sales import AccessDenied
from accessrisk.term_review import check
from research.odoo_sales import native as sales
from research.quote_scope import roles
from research.quote_scope.contacts.design import CONTACT_GROUP, SCHEMA, cohort, contract
from research.quote_scope.fixture import Fixture


def seed(f, people):
    pairs = {}
    with f.db.manage_changes(), f.db.cursor() as cr:
        env = f.env(cr)
        directory = env.ref(CONTACT_GROUP)
        guard = env["res.groups"].create({"name": "Quote study East directory"}).id
        check(type(guard) is int and type(f.co["A"]) is int, "Invalid selector")
        # Preserve the treatment of internal and company-neutral records by the baseline.
        # The measured records are ordinary company-specific external contacts only.
        domain = (
            f"['|', '|', ('partner_share', '=', False), ('company_id', '=', False), "
            f"('company_id', '=', {f.co['A']})] if {guard} in user.groups_id.ids else []"
        )
        env["ir.rule"].create(
            {
                "name": "Quote study East directory limit",
                "model_id": env["ir.model"]._get_id("res.partner"),
                "domain_force": domain,
                "perm_read": True,
                "perm_write": True,
                "perm_create": True,
                "perm_unlink": True,
            }
        )
        for person in people:
            code = person["account"]
            account = f.user(env, code)
            check(directory not in account.groups_id, "Contact manager already assigned")
            account.write({"groups_id": [(4, directory.id)]})
            pairs[code] = {}
            for zone in "AB":
                record = env["res.partner"].create(
                    {
                        "name": "Directory " + code + zone,
                        "company_id": f.co[zone],
                        "ref": "initial",
                    }
                )
                check(record.company_id.id == f.co[zone] and record.partner_share, "Bad fixture")
                pairs[code][zone] = record.id
    return guard, pairs


def patch(f, person, original, guard):
    """Only the local study uses this closed set of implicit and explicit memberships."""
    code, before, after = (person[k] for k in ("account", "from", "to"))
    profile, firms = after["sales"], after["companies"]
    with f.db.manage_changes(), f.db.cursor() as cr:
        env = f.env(cr)
        user = f.user(env, code)
        roles.verify_role(env, user, f.groups, f.co, before["sales"], before["companies"])
        check(set(user.groups_id.ids) == original, "Inventory changed")
        check(env.ref(CONTACT_GROUP) in user.groups_id, "Directory task changed")
        if person["arm"] == "reset":
            roles.replace(env, user, f.groups, f.co, profile, firms)
        else:
            outdated = {env.ref(ref).id for name in ("own", "all") for ref in sales.GROUPS[name]}
            added = {f.groups[name] for name in roles.selectors(profile)}
            if person["ceiling"]:
                check(person["directory"] == "A" and firms == "AB", "Unexpected directory change")
                added.add(guard)
            user.write(
                {
                    "groups_id": [(3, g) for g in sorted(outdated & original)]
                    + [(4, g) for g in sorted(added)],
                    "company_ids": [(6, 0, [f.co[z] for z in firms])],
                }
            )
            # Company membership also maintains Odoo's own multi-company indicator.
            auto = {env.ref("base.group_multi_company").id}
            check(
                set(user.groups_id.ids) - auto == (original - outdated | added) - auto,
                "Unrelated group changed",
            )
        roles.verify_role(env, user, f.groups, f.co, profile, firms)


def directory(f, code, firms, pair, previous, phase):
    ids = list(pair.values())
    listed = f.execute(code, firms, "res.partner", "search", [[["id", "in", ids]]])
    check(
        type(listed) is list
        and all(type(i) is int for i in listed)
        and len(listed) == len(set(listed))
        and set(listed) <= set(ids),
        "Unexpected directory rows",
    )
    result = {"list": [z for z in pair if pair[z] in listed], "read": [], "edit": []}
    for zone, rid in pair.items():
        try:
            rows = f.execute(code, firms, "res.partner", "read", [[rid], ["ref"]])
        except AccessDenied:
            pass
        else:
            check(rows == [{"id": rid, "ref": previous[zone]}], "Unexpected contact")
            result["read"].append(zone)
        try:
            ok = f.execute(code, firms, "res.partner", "write", [[rid], {"ref": phase}])
        except AccessDenied:
            pass
        else:
            check(ok is True, "Unconfirmed edit")
            previous[zone] = phase
            result["edit"].append(zone)
    # Positive and negative writes must also match the database outside the request.
    with f.db.cursor() as cr:
        env = f.env(cr)
        for zone, rid in pair.items():
            partner = env["res.partner"].browse(rid)
            check(
                partner.ref == previous[zone]
                and partner.company_id.id == f.co[zone]
                and partner.partner_share,
                "Edit receipt and directory differ",
            )
    check(result["list"] == result["read"], "Directory list differs from individual reads")
    return result


def observe(f, person, phase, pair, previous, guard):
    code = person["account"]
    stage = person["from" if phase == "before" else "to"]
    firms = stage["companies"]
    f.check(code, stage)
    with f.db.cursor() as cr:
        env = f.env(cr)
        user = f.user(env, code)
        groups = set(user.groups_id.ids)
        assigned = env.ref(CONTACT_GROUP).id in groups
    result = {
        "directory_role": assigned,
        "ceiling": guard in groups,
        "directory": directory(f, code, firms, pair, previous, phase),
        **f.query(code, firms),
    }
    return groups, result


def study(odoo, reg, people):
    cards = [
        (r["account"], r["from"]["sales"] + "/none", r["from"]["companies"], []) for r in people
    ]
    fixture = Fixture(odoo, reg, cards)
    guard, pairs = seed(fixture, people)
    observed = []
    for person in people:
        code = person["account"]
        previous = dict.fromkeys("AB", "initial")
        groups, before = observe(fixture, person, "before", pairs[code], previous, guard)
        patch(fixture, person, groups, guard)
        _, after = observe(fixture, person, "after", pairs[code], previous, guard)
        observed.append(
            {
                "id": person["id"],
                "account": code,
                "arm": person["arm"],
                "before": before,
                "after": after,
            }
        )
    return {"observations": observed, "timings": {"rpc": fixture.counts}}


def capture(source, reverse):
    people = cohort(reverse)
    started = time.perf_counter()
    result = sales.launch(source, lambda o, db: study(o, db, people))
    result["timings"]["total_ms"] = sales.timer(started)
    root = source / "odoo/addons/base/security"
    result["source"]["directory"] = {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in ("base_security.xml", "ir.model.access.csv")
    }
    return {"schema": SCHEMA, "reverse": reverse, "design": contract(people), **result}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--source", type=Path, required=True)
    cli.add_argument("--reverse", action="store_true")
    args = cli.parse_args()
    print(json.dumps(capture(args.source.resolve(), args.reverse), separators=(",", ":")))
