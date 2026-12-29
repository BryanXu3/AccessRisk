"""Odoo Community Sales study in an isolated cluster. No remote target or existing DB option."""

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from xmlrpc import client as xml

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "src")]

from accessrisk.odoo_sales import AccessDenied, EvidenceError, Reader
from research.odoo_sales.cases import CARDS, KEYS, A, card, transitions

DB = "ar_sales"
USER = "ar_user"
GROUPS = {
    "own": ["sales_team.group_sale_salesman"],
    "all": ["sales_team.group_sale_salesman_all_leads"],
    "none": [],
    "both": ["account.group_account_invoice", "sales_team.group_sale_salesman"],
    "invoice": ["account.group_account_invoice"],
}
GROUPS["readonly"] = ["account.group_account_readonly"]
for sales in ("none", "own", "all"):
    for finance in ("none", "invoice", "readonly"):
        GROUPS[f"{sales}/{finance}"] = GROUPS[sales] + GROUPS[finance]
BATCHES = 20


def timer(start):
    return round((time.perf_counter() - start) * 1000, 2)


def rpc(app, service, method, *args):
    request = xml.dumps(args, methodname=method)
    response = app.post("/xmlrpc/2/" + service, data=request, content_type="text/xml")
    if response.status_code != 200:
        raise EvidenceError("Odoo transport unavailable")
    try:
        return xml.loads(response.data)[0][0]
    except xml.Fault as exc:
        # A login failure is fault 3. It is never a negative permission observation.
        if service == "object" and exc.faultCode == 4:
            raise AccessDenied from None
        raise EvidenceError(f"Unexpected Odoo fault {exc.faultCode}") from None


def settings(env, role, companies):
    groups = [env.ref(name).id for name in ["base.group_user"] + GROUPS[role]]
    return {
        "company_id": companies[0],
        "company_ids": [(6, 0, companies)],
        "groups_id": [(6, 0, groups)],
    }


def seed(odoo, registry, cards=None):
    # Fixture setup only. No admin privileges or admin session carried into the RPC probes.
    with registry.cursor() as cr:
        env = odoo.api.Environment(
            cr, odoo.SUPERUSER_ID, {"no_reset_password": True, "tracking_disable": True}
        )
        if env["sale.order"].search_count([]):
            raise EvidenceError("Expected an empty database")
        co = {"A": env.company.id, "B": env["res.company"].create({"name": "South"}).id}
        customer = env["res.partner"].create({"name": "Fixture customer"})
        owners = env["res.users"]
        peer = owners.create(
            dict(name="Peer", login="peer", **settings(env, "own", list(co.values())))
        )
        users = {}
        for code, role, comp, required in (
            cards if cards is not None else CARDS + [("C09", "both", "A", A)]
        ):
            password = secrets.token_urlsafe(24)
            account = owners.create(
                dict(
                    name=code,
                    login=code,
                    password=password,
                    **settings(env, "own", list(co.values())),
                )
            )
            mapping = {}
            for key in KEYS:
                company, kind = key.split(".")
                owner = {"peer": peer.id, "pool": False, "self": account.id}[kind]
                rec = (
                    env["sale.order"]
                    .with_company(co[company])
                    .create(
                        {"partner_id": customer.id, "user_id": owner, "company_id": co[company]}
                    )
                )
                if rec.user_id.id != owner:
                    rec.write({"user_id": owner})
                if (
                    rec.user_id.id != owner
                    or rec.company_id.id != co[company]
                    or rec.state != "draft"
                ):
                    raise EvidenceError("Canary assignment did not persist")
                mapping[key] = rec.id
            account.write(settings(env, role, [co[c] for c in comp]))
            users[code] = (account.id, password, mapping)
        cr.commit()
    return co, users, peer.id


def checked_reader(odoo, registry, co, users, peer, clients, counts, code, role, comp):
    uid, pw, mapping = users[code]
    firms = [co[c] for c in comp]
    # Independent fixture inventory, never used for the subject's access decision.
    with registry.cursor() as cr:
        env = odoo.api.Environment(cr, odoo.SUPERUSER_ID, {})
        account = env["res.users"].browse(uid)
        actual = {
            name for name in set().union(*GROUPS.values()) if env.ref(name) in account.groups_id
        }
        expected = set(GROUPS[role])
        if set(GROUPS["all"]) <= expected:
            expected.update(GROUPS["own"])
        if (
            actual != expected
            or set(account.company_ids.ids) != set(firms)
            or account.company_id.id != firms[0]
        ):
            raise EvidenceError(f"Unexpected fixture configuration in {code}: {actual}")
        for key, rid in mapping.items():
            row = env["sale.order"].browse(rid)
            if (
                row.state != "draft"
                or row.company_id.id != co[key[0]]
                or row.user_id.id != {"self": uid, "pool": False, "peer": peer}[key.split(".")[1]]
            ):
                raise EvidenceError("Canary inventory changed")

    def execute(model, method, args, kw):
        counts[method] += 1
        return rpc(clients[code], "object", "execute_kw", DB, uid, pw, model, method, args, kw)

    return Reader(execute, firms, mapping)


def observe(odoo, registry):
    from werkzeug.test import Client

    start = time.perf_counter()
    co, users, peer = seed(odoo, registry)
    metrics = {"seed_ms": timer(start)}
    clients = {}
    start = time.perf_counter()
    for code, (uid, pw, _) in users.items():
        app = Client(odoo.http.root, use_cookies=False)
        if rpc(app, "common", "authenticate", DB, code, pw, {}) != uid:
            raise EvidenceError("Identity check failed")
        clients[code] = app
    metrics["login_ms"] = timer(start)
    counts = {"search": 0, "read": 0}

    def reader(code, role, comp):
        return checked_reader(odoo, registry, co, users, peer, clients, counts, code, role, comp)

    readers = {code: reader(code, role, comp) for code, role, comp, _ in CARDS}
    results = []
    for case in CARDS:
        item = card(*case)
        r = readers[item["id"]]
        item["primary"], item["primary_status"] = r.search([co["A"]])
        item["observed"], item["search_status"] = r.search(r.companies)
        item["confirmed"] = [key for key in KEYS if r.read_one(key)]
        results.append(item)

    # Same set of eight accounts, alternating order to avoid always timing one method first.
    for name in ["search", "read"]:
        metrics[name + "_ms"] = []
    before = counts.copy()
    for i in range(BATCHES):
        for name in ["search", "read"] if i % 2 == 0 else ["read", "search"]:
            start = time.perf_counter()
            for item in results:
                r = readers[item["id"]]
                if name == "search":
                    if r.search(r.companies) != (item["observed"], item["search_status"]):
                        raise EvidenceError("Unstable list")
                elif [k for k in KEYS if r.read_one(k)] != item["confirmed"]:
                    raise EvidenceError("Unstable read")
            metrics[name + "_ms"].append(timer(start))
    for name, count in counts.items():
        metrics[name + "_calls"] = (count - before[name]) // BATCHES

    changes = []
    for code, required, steps in [
        ("C05", A, [("保留两家公司", "own", "AB"), ("仅保留华东", "own", "A")]),
        (
            "C04",
            A,
            [
                ("全部单据 · 两家公司", "all", "AB"),
                ("改为个人单据", "own", "AB"),
                ("仅保留华东", "own", "A"),
            ],
        ),
        ("C01", A[:1], [("个人单据", "own", "A"), ("取消销售组", "none", "A")]),
        (
            "C09",
            A,
            [
                ("个人销售与开票", "both", "A"),
                ("只保留开票", "invoice", "A"),
                ("仅保留个人销售", "own", "A"),
            ],
        ),
    ]:
        history = []
        for n, (label, role, comp) in enumerate(steps):
            if n:
                with registry.cursor() as cr:
                    env = odoo.api.Environment(cr, odoo.SUPERUSER_ID, {"tracking_disable": True})
                    env["res.users"].browse(users[code][0]).write(
                        settings(env, role, [co[c] for c in comp])
                    )
                    cr.commit()
            r = reader(code, role, comp)
            rows, status = r.search(r.companies)
            history.append(
                {
                    "label": label,
                    "role": role,
                    "companies": list(comp),
                    "observed": rows,
                    "search_status": status,
                    "confirmed": [k for k in KEYS if r.read_one(k)],
                }
            )
        changes.append({"id": code, "required": required, "steps": history})

    def evaluate(state):
        sales, finance, companies = state
        role = f"{sales}/{finance}"
        with registry.cursor() as cr:
            env = odoo.api.Environment(cr, odoo.SUPERUSER_ID, {"tracking_disable": True})
            env["res.users"].browse(users["C09"][0]).write(
                settings(env, role, [co[c] for c in companies])
            )
            cr.commit()
        r = reader("C09", role, companies)
        listed, status = r.search(r.companies)
        return {
            "state": list(state),
            "listed": listed,
            "status": status,
            "read": [k for k in KEYS if r.read_one(k)],
        }

    # Commit and read both endpoints every time, even if a state has been seen before.
    start = time.perf_counter()
    edges = [{"before": evaluate(a), "after": evaluate(b)} for a, b in transitions()]
    metrics["edges_ms"] = timer(start)
    return {"cases": results, "changes": changes, "timings": metrics, "transitions": edges}


def trial(source, socket, home, observer):
    sys.path.insert(0, str(source))
    import odoo
    from odoo.service.server import load_server_wide_modules

    odoo.tools.config.parse_config(
        [
            "-d",
            DB,
            "-r",
            USER,
            "--db_host",
            str(socket),
            "--data-dir",
            str(home),
            "--no-http",
            "--log-level=error",
            "--db-filter=^ar_sales$",
        ]
    )
    odoo.netsvc.init_logger()
    load_server_wide_modules()
    registry = odoo.modules.registry.Registry(DB)
    try:
        result = observer(odoo, registry)
        sale = source / "odoo/addons/sale/security"
        result["source"] = {
            "odoo": odoo.release.version,
            **{
                f: hashlib.sha256((sale / f).read_bytes()).hexdigest()
                for f in ["ir_rules.xml", "ir.model.access.csv"]
            },
        }
        return result
    finally:
        odoo.sql_db.close_all()


def launch(source, observer=observe):
    # Short, private Unix socket, independent of an existing Odoo or PG installation.
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="ar-") as td:
        folder = Path(td)
        home = folder / "home"
        home.mkdir()
        os.environ.update(HOME=str(home), ODOO_RC=str(home / ".odoorc"))
        for k in list(os.environ):
            if k.startswith("PG") or k in ("PYTHONPATH", "OPENERP_SERVER"):
                del os.environ[k]

        def command(*args):
            subprocess.run(args, check=True, stdout=subprocess.DEVNULL)

        start = time.perf_counter()
        db = folder / "db"
        command("initdb", "-D", db, "-A", "trust", "-U", "lab_owner", "--locale=C", "-E", "UTF8")
        command(
            "pg_ctl", "-D", db, "-l", folder / "pg.log", "-o", f"-h '' -k {folder}", "-w", "start"
        )
        try:
            command("createuser", "-h", folder, "-U", "lab_owner", "-D", "-S", "-R", USER)
            command("createdb", "-h", folder, "-U", "lab_owner", "-O", USER, DB)
            pg_ms = timer(start)
            start = time.perf_counter()
            subprocess.run(
                [
                    sys.executable,
                    "-sB",
                    "-m",
                    "odoo",
                    "-d",
                    DB,
                    "-r",
                    USER,
                    "--db_host",
                    folder,
                    "--data-dir",
                    home,
                    "--no-http",
                    "--stop-after-init",
                    "--without-demo=all",
                    "-i",
                    "sale",
                    "--log-level=error",
                ],
                cwd=source,
                check=True,
                stdout=subprocess.DEVNULL,
            )
            install_ms = timer(start)
            result = trial(source, folder, home, observer)
            result["timings"].update(postgres_ms=pg_ms, install_ms=install_ms)
            result["source"]["postgres"] = subprocess.check_output(
                ["postgres", "-V"], text=True
            ).strip()
        finally:
            command("pg_ctl", "-D", db, "-m", "fast", "-w", "stop")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--source", type=Path, required=True, help="Trusted extracted Odoo 18 source release"
    )
    source = p.parse_args().source.resolve()
    if not (source / "odoo/addons/sale/security/ir_rules.xml").is_file():
        p.error("Expected Odoo source distribution with Sales")
    result = launch(source)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
