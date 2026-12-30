"""Observe a quotation role split in disposable Odoo Sales databases only."""

import argparse
import json
import subprocess
import sys
from contextlib import suppress
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from accessrisk.odoo_sales import EvidenceError, Reader
from research.odoo_sales import native as sales
from research.odoo_sales.cases import KEYS

PEOPLE = {"T12": "S32", "T13": "S33", "T14": "S34"}
OPERATIONS = ("read", "write", "create", "unlink")
# Each change applies to the first n workers, in one transaction.
CHANGES = (
    ("bulk", 3, ("narrow",)),
    ("restored", 3, ("sales",)),
    ("add", 1, ("sales", "narrow")),
    ("finish_add", 1, ("narrow",)),
    ("reset", 1, ("sales",)),
    ("drop", 1, ()),
    ("finish_drop", 1, ("narrow",)),
    ("reset_again", 1, ("sales",)),
    ("rolled_back", 1, ("narrow",)),
    ("replace", 1, ("narrow",)),
)


def require(condition, message):
    if not condition:
        raise EvidenceError(message)


def cards():
    roster = json.loads((ROOT / "research/term_review/roster.json").read_text(encoding="utf-8"))
    subjects = [(p["id"], p["erp"], p["odoo"]) for p in roster["people"] if p["id"] in PEOPLE]
    expected = [(person, login, ["own", "none", "A"]) for person, login in PEOPLE.items()]
    require(sorted(subjects) == expected, "Roster no longer matches the three starting roles")
    return [(login, "own/none", "A", []) for login in PEOPLE.values()]


def install_group(odoo, registry):
    """Add one group, one ACL and one group-specific rule. Leave stock controls in place."""
    with registry.cursor() as cr:
        env = odoo.api.Environment(cr, odoo.SUPERUSER_ID, {"tracking_disable": True})
        group = env["res.groups"].create({"name": "Fixture quotation reader"})
        access = {
            "model_id": env.ref("sale.model_sale_order").id,
            "perm_read": True,
            "perm_write": False,
            "perm_create": False,
            "perm_unlink": False,
        }
        env["ir.model.access"].create(
            dict(access, name="Fixture quotation read", group_id=group.id)
        )
        env["ir.rule"].create(
            dict(
                access,
                name="Fixture own quotations",
                groups=[(4, group.id)],
                domain_force="[('user_id', '=', user.id)]",
            )
        )
        groups = {"sales": env.ref("sales_team.group_sale_salesman").id, "narrow": group.id}
        cr.commit()
    return groups


def ledger(users):
    """Number the 18 synthetic drafts by panel and label, independently of Odoo IDs."""
    inventory, records = [], {}
    for person, login in PEOPLE.items():
        mapping = users[login][2]
        require(list(mapping) == KEYS, "Incomplete fixture panel")
        for key in KEYS:
            company, kind = key.split(".")
            row = len(inventory) + 1
            owner = person if kind == "self" else kind
            inventory.append({"row": row, "company": company, "owner": owner})
            records[str(row)] = mapping[key]
    require(len(set(records.values())) == 18, "Expected 18 distinct drafts")
    return inventory, records


def membership(account, groups):
    return [key for key, gid in groups.items() if gid in account.groups_id.ids]


class RollbackRequested(Exception):
    """Abort this one fixture change via Odoo's managed transaction boundary."""


def transition(odoo, registry, users, groups, stage, count, target):
    # Exit the cursor and registry before handling the deliberate rollback.
    # Any other exception must stop the capture.
    with suppress(RollbackRequested), registry.manage_changes(), registry.cursor() as cr:
        env = odoo.api.Environment(cr, odoo.SUPERUSER_ID, {"tracking_disable": True})
        accounts = env["res.users"].browse(
            [users[name][0] for name in list(PEOPLE.values())[:count]]
        )
        current = membership(accounts[0], groups)
        require(all(membership(a, groups) == current for a in accounts), "Mixed starting roles")
        commands = [
            (4 if key in target else 3, gid)
            for key, gid in groups.items()
            if (key in target) != (key in current)
        ]
        require(commands, "Expected a real group change")
        accounts.write({"groups_id": commands})
        env.flush_all()
        accounts.invalidate_recordset(["groups_id"])
        require(
            all(membership(a, groups) == list(target) for a in accounts),
            "Group change missing before transaction end",
        )
        if stage == "rolled_back":
            raise RollbackRequested


def inspect_fixture(odoo, registry, users, peer, companies, groups, inventory, records):
    """Recheck every row and identity with a fresh cursor, outside the observer requests."""
    with registry.cursor() as cr:
        env = odoo.api.Environment(cr, odoo.SUPERUSER_ID, {})
        owners = {person: users[login][0] for person, login in PEOPLE.items()}
        owners.update(peer=peer, pool=False)
        orders = env["sale.order"].browse(list(records.values())).exists()
        require(
            set(orders.ids) == set(records.values())
            and env["sale.order"].search_count([]) == len(records),
            "Unexpected quotation inventory",
        )
        by_id = {order.id: order for order in orders}
        for item in inventory:
            order = by_id[records[str(item["row"])]]
            require(
                order.state == "draft"
                and order.company_id.id == companies[item["company"]]
                and order.user_id.id == owners[item["owner"]],
                "Draft status, company or assignment changed",
            )
        excluded = [
            env.ref(name) for role in ("all", "invoice", "readonly") for name in sales.GROUPS[role]
        ]
        observed = {}
        for person, login in PEOPLE.items():
            account = env["res.users"].browse(owners[person])
            require(
                account.login == login
                and account.id != odoo.SUPERUSER_ID
                and account.company_id.id == companies["A"]
                and account.company_ids.ids == [companies["A"]]
                and env.ref("base.group_user") in account.groups_id
                and all(group not in account.groups_id for group in excluded),
                "Unexpected fixture account or company",
            )
            observed[person] = membership(account, groups)
    return observed


def labels(inventory, person, ids):
    categories = set()
    for item in inventory:
        if item["row"] in ids:
            owner = item["owner"]
            kind = "self" if owner == person else "pool" if owner == "pool" else "peer"
            categories.add(item["company"] + "." + kind)
    return [key for key in KEYS if key in categories]


def sample(odoo, person, account, company, groups, inventory, records):
    from werkzeug.test import Client

    uid, password, _ = account
    client = Client(odoo.http.root, use_cookies=False)
    authenticated = sales.rpc(
        client, "common", "authenticate", sales.DB, PEOPLE[person], password, {}
    )
    require(type(authenticated) is int and authenticated == uid, "Wrong authenticated worker")

    def execute(model, method, args, kw):
        return sales.rpc(
            client, "object", "execute_kw", sales.DB, uid, password, model, method, args, kw
        )

    reader = Reader(execute, [company], records)
    listed, status = reader.search([company])
    search_ids = sorted(map(int, listed))
    read_ids = [int(key) for key in records if reader.read_one(key)]
    operations = []
    for mode in OPERATIONS:
        allowed = execute(
            "ir.model.access",
            "check",
            ["sale.order", mode, False],
            {"context": {"allowed_company_ids": [company]}},
        )
        require(type(allowed) is bool, "Expected a boolean ACL result")
        if allowed:
            operations.append(mode)
    require((status == "ok") == ("read" in operations), "Model ACL and search status disagree")
    return {
        "id": person,
        "groups": groups,
        "search_status": status,
        "search_ids": search_ids,
        "read_ids": read_ids,
        "search": labels(inventory, person, search_ids),
        "read": labels(inventory, person, read_ids),
        "operations": operations,
    }


def observe(odoo, registry):
    with registry.manage_changes():
        companies, users, peer = sales.seed(odoo, registry, cards())
        groups = install_group(odoo, registry)
    inventory, records = ledger(users)
    states = []
    expected = {person: ["sales"] for person in PEOPLE}
    for stage, count, target in (("base", 0, ()), *CHANGES):
        if count:
            transition(odoo, registry, users, groups, stage, count, target)
            if stage != "rolled_back":
                for person in list(PEOPLE)[:count]:
                    expected[person] = list(target)
        actual = inspect_fixture(odoo, registry, users, peer, companies, groups, inventory, records)
        require(actual == expected, "Unexpected persisted group membership at " + stage)
        people = [
            sample(odoo, p, users[login], companies["A"], actual[p], inventory, records)
            for p, login in PEOPLE.items()
        ]
        states.append({"stage": stage, "people": people})
    return {"inventory": inventory, "states": states, "timings": {}}


def capture(source):
    result = sales.launch(source, observe)
    return {
        "schema": "accessrisk.sales-split.v1",
        "source": result["source"],
        "inventory": result["inventory"],
        "states": result["states"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", required=True, type=Path, help="Trusted extracted Odoo 18 release"
    )
    parser.add_argument("--once", action="store_true", help="Run a single isolated capture")
    args = parser.parse_args()
    source = args.source.resolve()
    if not (source / "odoo/addons/sale/security/ir_rules.xml").is_file():
        parser.error("Expected an Odoo source distribution with Sales")
    if args.once:
        print(json.dumps(capture(source), ensure_ascii=False, indent=2))
        return
    # Separate interpreters prevent an Odoo registry from leaking between clean clusters.
    command = [sys.executable, "-IB", __file__, "--source", str(source), "--once"]
    first = subprocess.check_output(command)
    second = subprocess.check_output(command)
    require(first == second, "Independent Odoo captures differ")
    sys.stdout.buffer.write(first)


if __name__ == "__main__":
    main()
