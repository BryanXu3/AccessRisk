"""Create draft orders with details and observe them on authenticated, non-admin RPC clients."""

from accessrisk.odoo_sales import AccessDenied
from accessrisk.term_review import check
from research.odoo_sales import native as sales
from research.quote_scope import roles


class _CancelChange(Exception):
    """Cancel the sandbox transaction through the normal registry rollback path."""


class Fixture:
    def __init__(self, odoo, registry, cards):
        from werkzeug.test import Client

        self.o, self.db = odoo, registry
        self.co, self.users, self.peer = sales.seed(odoo, registry, cards)
        self.clients = {}
        self.counts = {}
        self.lines = {}
        with self.db.manage_changes(), self.db.cursor() as cr:
            env = self.env(cr)
            self.groups = roles.install(env, self.co)
            product = env["product.product"].create(
                {"name": "Annual inspection", "type": "service"}
            )
            for code, (_, _, mapping) in self.users.items():
                self.lines[code] = {}
                for key, rid in mapping.items():
                    line = (
                        env["sale.order.line"]
                        .with_company(self.co[key[0]])
                        .create(
                            {
                                "order_id": rid,
                                "name": "Visit",
                                "product_id": product.id,
                                "price_unit": 10.0,
                            }
                        )
                    )
                    self.lines[code][key] = line.id
        for name, (uid, pwd, _) in self.users.items():
            client = Client(odoo.http.root, use_cookies=False)
            check(
                uid != odoo.SUPERUSER_ID
                and sales.rpc(client, "common", "authenticate", sales.DB, name, pwd, {}) == uid,
                "Subject authentication failed",
            )
            self.clients[name] = client

    def env(self, cr):
        return self.o.api.Environment(
            cr, self.o.SUPERUSER_ID, {"tracking_disable": True, "no_reset_password": True}
        )

    def user(self, env, code):
        return env["res.users"].browse(self.users[code][0])

    def check(self, code, stage):
        with self.db.cursor() as cr:
            env = self.env(cr)
            account = self.user(env, code)
            check(env.ref("base.group_system") not in account.groups_id, "Elevated subject")
            roles.verify_role(
                env, account, self.groups, self.co, stage["sales"], stage["companies"]
            )
            for key, rid in self.users[code][2].items():
                order = env["sale.order"].browse(rid)
                check(
                    order.company_id.id == self.co[key[0]]
                    and order.user_id.id
                    == {"self": account.id, "pool": False, "peer": self.peer}[key.split(".")[1]]
                    and order.state == "draft"
                    and order.order_line.ids == [self.lines[code][key]]
                    and order.order_line.price_unit == 10,
                    "Unexpected quotation or line",
                )

    def swap(self, code, profile, firms, *, original=None, rollback=False):
        # A fixture owns its transaction. Supply the registry lifecycle a normal
        # request would provide, including on cancellation. Re-read after exit.
        try:
            with self.db.manage_changes(), self.db.cursor() as cr:
                env = self.env(cr)
                account = self.user(env, code)
                if original is not None:
                    roles.verify_role(
                        env, account, self.groups, self.co, original["sales"], original["companies"]
                    )
                roles.replace(env, account, self.groups, self.co, profile, firms)
                roles.verify_role(env, account, self.groups, self.co, profile, firms)
                if rollback:
                    raise _CancelChange
        except _CancelChange:
            check(rollback, "Unexpected cancellation")

    def append(self, code, group):
        with self.db.manage_changes(), self.db.cursor() as cr:
            env = self.env(cr)
            key = self.groups[group] if group in self.groups else env.ref(group).id
            self.user(env, code).write({"groups_id": [(4, key)]})

    def execute(self, code, firms, model, method, args):
        uid, pw, _ = self.users[code]
        self.counts[method] = self.counts.get(method, 0) + 1
        return sales.rpc(
            self.clients[code],
            "object",
            "execute_kw",
            sales.DB,
            uid,
            pw,
            model,
            method,
            args,
            {"context": {"allowed_company_ids": [self.co[c] for c in firms]}},
        )

    def query(self, code, firms):
        selection = [("sale.order", self.users[code][2], "state", "draft")]
        selection.append(("sale.order.line", self.lines[code], "price_unit", 10.0))
        result = {}
        for model, ids, field, expected in selection:
            supplied = list(ids.values())
            found = self.execute(code, firms, model, "search", [[["id", "in", supplied]]])
            check(
                isinstance(found, list)
                and all(type(i) is int for i in found)
                and len(found) == len(set(found))
                and set(found) <= set(supplied),
                "Unexpected list",
            )
            seen = [k for k, rid in ids.items() if rid in found]
            reads = []
            for key, rid in ids.items():
                try:
                    record = self.execute(code, firms, model, "read", [[rid], [field]])
                except AccessDenied:
                    continue
                check(record == [{"id": rid, field: expected}], "Wrong quotation or detail")
                reads.append(key)
            check(seen == reads, "List and single reads disagree")
            result["orders" if model == "sale.order" else "lines"] = {"list": seen, "read": reads}
        return result

    def read_only(self, code, firms, key):
        blocked = []
        for model, rid, replacement in [
            ("sale.order", self.users[code][2][key], {"client_order_ref": "Should stay blank"}),
            ("sale.order.line", self.lines[code][key], {"price_unit": 11.0}),
        ]:
            try:
                self.execute(code, firms, model, "write", [[rid], replacement])
            except AccessDenied:
                blocked.append(model)
            else:
                raise ValueError("Read-only fixture allowed an update")
        return blocked
