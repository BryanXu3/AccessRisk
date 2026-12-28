"""Replay synthetic two-reader changes in one new, local PostgreSQL 17 cluster."""

import argparse
import os
import sys
from pathlib import Path

import psycopg

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from research.grant_reconciliation.database.cluster import private_cluster
from research.grant_reconciliation.database.live import QUERIES
from research.grant_reconciliation.shared import run, verify_live
from scripts import verify_pg_grant_acceptance as fixture

SETUP = (
    fixture.SETUP
    + """
CREATE ROLE gb_reader LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE gb_orders NOLOGIN;
ALTER ROLE ga_reader SET default_transaction_read_only = on;
ALTER ROLE gb_reader SET default_transaction_read_only = on;
GRANT ga_orders TO ga_reader WITH INHERIT TRUE, SET FALSE;
GRANT gb_orders TO gb_reader WITH INHERIT TRUE, SET FALSE;
GRANT ga_team TO ga_reader, gb_reader WITH INHERIT TRUE, SET FALSE;
GRANT SELECT (region, phone) ON public.order_masked TO ga_orders;
GRANT SELECT (order_id, region, phone, state, case_status, service)
    ON public.order_masked TO ga_relief, gb_orders;
CREATE POLICY group_rows ON public.order_masked FOR SELECT TO ga_relief USING (region='south');
CREATE POLICY a_rows ON public.order_masked FOR SELECT TO ga_orders USING (region='north');
CREATE POLICY b_rows ON public.order_masked FOR SELECT TO gb_orders USING (region='south');
"""
)
# All SQL is fixed here. The action list comes from the local offline study.
G = "ALTER POLICY group_rows ON public.order_masked USING "
A = "ALTER POLICY a_rows ON public.order_masked USING "
EAST_NORTH = "(region='east' OR region='north')"
FOUR = "SELECT (order_id, state, case_status, service) ON public.order_masked"
CHANGES = {
    "G.rows=none": G + "(false)",
    "G.rows=east": G + "(region='east')",
    "G.rows=east+north": G + EAST_NORTH,
    "A.rows=east+north": A + EAST_NORTH,
    "A.cols=six": f"GRANT {FOUR} TO ga_orders",
    "A.in_G=no": "REVOKE ga_team FROM ga_reader",
    "B.in_G=no": "REVOKE ga_team FROM gb_reader",
}
RESET = ";".join(
    (
        G + "(region='south')",
        A + "(region='north')",
        f"REVOKE {FOUR} FROM ga_orders",
        "GRANT ga_team TO ga_reader, gb_reader WITH INHERIT TRUE, SET FALSE",
    )
)

# Check both the constituent role grants and the effective reader grants.
GRANTS = """
ARRAY(SELECT has_column_privilege({}, 'public.order_masked', attname, 'SELECT')
      FROM pg_attribute WHERE attrelid='public.order_masked'::regclass
      AND attnum>0 AND NOT attisdropped ORDER BY attnum)
"""
POLICIES = (
    """
SELECT r.rolname, pg_get_expr(p.polqual, p.polrelid), """
    + GRANTS.format("r.oid")
    + """
FROM pg_policy p JOIN pg_roles r ON p.polroles=ARRAY[r.oid]
WHERE p.polrelid='public.order_masked'::regclass AND p.polpermissive AND p.polcmd='r'
    AND NOT r.rolcanlogin AND NOT r.rolsuper AND NOT r.rolbypassrls
ORDER BY r.rolname
"""
)
HEADER = """
SELECT current_user,
    current_user=session_user AND current_setting('transaction_read_only')='on'
    AND current_setting('transaction_isolation')='read committed' AND inet_server_addr() IS NULL
    AND (SELECT rolcanlogin AND NOT (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole)
         FROM pg_roles WHERE rolname=current_user)
    AND (SELECT relowner <> current_user::regrole AND relrowsecurity
         FROM pg_class WHERE oid='public.order_masked'::regclass)
    AND row_security_active('public.order_masked')
    AND NOT has_table_privilege('public.order_masked',
        'SELECT,INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
    AND NOT has_any_column_privilege('public.order_masked','INSERT,UPDATE,REFERENCES')
    AND pg_has_role('ga_team','USAGE') = EXISTS (SELECT FROM pg_auth_members
        WHERE member=current_user::regrole AND roleid='ga_team'::regrole)
    AND EXISTS (SELECT FROM pg_auth_members WHERE member='ga_team'::regrole
        AND roleid='ga_relief'::regrole)
    AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member IN
        (current_user::regrole, 'ga_team'::regrole)
        AND (NOT inherit_option OR set_option OR admin_option)),
    pg_has_role('ga_orders','USAGE'), pg_has_role('gb_orders','USAGE'),
    pg_has_role('ga_team','USAGE'), pg_has_role('ga_relief','USAGE'),
""" + GRANTS.format("current_user")


def connect(folder, user):
    return psycopg.connect(
        user=user,
        dbname="postgres",
        host=folder,
        port=5432,
        connect_timeout=5,
        autocommit=True,
        prepare_threshold=None,
        passfile=str(Path(folder) / "unused-passfile"),
        options="-c statement_timeout=3000 -c lock_timeout=100",
    )


def cell(reader, index):
    try:
        rows = reader.execute(QUERIES[index]).fetchall()
    except psycopg.errors.InsufficientPrivilege:
        return "D"
    if not rows:
        return "F"
    column = fixture.COLUMNS[index % len(fixture.COLUMNS)]
    token = "verified" if column == "phone" else "seen"
    run.require(rows == [(token,)], "Unexpected row count, null or wrong phone mask")
    return "V"


def inspect(reader, who):
    user, valid, a, b, team, relief, grants = reader.execute(HEADER).fetchone()
    expected = ("ga_reader", True, False) if who == "A" else ("gb_reader", False, True)
    run.require(valid and (user, a, b) == expected and team == relief, "Reader metadata")
    cells = "".join(cell(reader, i) for i in range(len(QUERIES)))
    phones = cells[fixture.COLUMNS.index("phone") :: len(fixture.COLUMNS)]
    return {
        "member": team,
        "columns": grants,
        "cells": cells,
        "mask_verified": [
            area for area, code in zip(fixture.REGIONS, phones, strict=True) if code == "V"
        ],
    }


def precommit(reader):
    # This catalog query does not touch order_masked. Never infer SELECT
    # visibility from it, especially when an in-flight ALTER POLICY holds locks.
    member, relief = reader.execute(
        "SELECT pg_has_role('ga_team','USAGE'), pg_has_role('ga_relief','USAGE')"
    ).fetchone()
    run.require(member == relief, "Unexpected team inheritance")
    try:
        status = cell(reader, fixture.COLUMNS.index("service"))  # east.service
    except psycopg.errors.LockNotAvailable as error:
        run.require(error.sqlstate == "55P03", "Unexpected lock exception")
        status = "55P03"
    return {"member": member, "east.service": status}


PREDICATES = {
    "(region = 'east'::text)": "east",
    "(region = 'south'::text)": "south",
    "(region = 'north'::text)": "north",
    "((region = 'east'::text) OR (region = 'north'::text))": "east+north",
    "false": "none",
}
ROLES = {"ga_orders": "A", "ga_relief": "G", "gb_orders": "B"}


def replay(owner, readers, model):
    samples, separate, transactions = [], [], []
    version, intact = owner.execute(fixture.INVENTORY).fetchone()
    run.require(intact and int(version) // 10000 == 17, "Expected PostgreSQL 17")
    pids = {db.info.backend_pid for db in (owner, *readers.values())}
    run.require(len(pids) == 3, "Three independent sessions required")

    def sample():
        run.require(owner.execute(fixture.INVENTORY).fetchone() == (version, True), "Fixture drift")
        roles = owner.execute(POLICIES).fetchall()
        run.require(len(roles) == 3, "Unexpected policy count")
        state = {
            "roles": {ROLES[r]: [PREDICATES[expr], cols] for r, expr, cols in roles},
            "readers": {p: inspect(db, p) for p, db in readers.items()},
        }
        # Deduplicate only after observing each session on every call.
        if state not in samples:
            samples.append(state)
        return samples.index(state)

    for mode in ("joint", "personal_A_only"):
        for route in model["comparisons"][mode]["routes"]:
            owner.execute(RESET)
            states = [sample()]
            actions = [s["edit"] for s in route["steps"]]
            for action in actions:
                owner.execute(CHANGES[action])  # autocommit, then actual reader probes
                states.append(sample())
            separate.append({"mode": mode, "actions": actions, "states": states})

    edits = ["G.rows=east", "B.in_G=no"]
    for outcome in ("commit", "rollback"):
        for actions in (edits, edits[::-1]):
            owner.execute(RESET)
            before = sample()
            pending = []
            with owner.transaction(force_rollback=outcome == "rollback"):
                for action in actions:
                    owner.execute(CHANGES[action])
                    locks = owner.execute("""
                        SELECT mode FROM pg_locks WHERE pid=pg_backend_pid() AND granted
                        AND relation='public.order_masked'::regclass ORDER BY mode
                    """).fetchall()
                    pending.append(
                        {
                            "writer_table_locks": [row[0] for row in locks],
                            "readers": {p: precommit(db) for p, db in readers.items()},
                        }
                    )
            transactions.append(
                {
                    "outcome": outcome,
                    "actions": actions,
                    "before": before,
                    "pending": pending,
                    "after": sample(),
                }
            )
    result = {
        "schema": "two-reader-replay/1",
        "synthetic": True,
        "postgres": f"17.{int(version) % 10000}",
        "regions": list(fixture.REGIONS),
        "columns": list(fixture.COLUMNS),
        "samples": samples,
        "separate": separate,
        "transactions": transactions,
    }
    result["summary"] = verify_live.audit(result, model)
    return result


def capture(bin_dir):
    # No external DSN, ambient service file, TCP listener, or user SQL.
    saved = {k: os.environ.pop(k) for k in list(os.environ) if k.startswith("PG")}
    try:
        model = run.study()
        with private_cluster(bin_dir) as folder, connect(folder, "fixture_owner") as owner:
            run.require(
                owner.execute(
                    "SELECT current_setting('listen_addresses')='', inet_server_addr() IS NULL"
                ).fetchone()
                == (True, True),
                "Private socket required",
            )
            owner.execute(SETUP)
            with connect(folder, "ga_reader") as a, connect(folder, "gb_reader") as b:
                return replay(owner, {"A": a, "B": b}, model)
    finally:
        os.environ.update(saved)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres-bin", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = capture(args.postgres_bin)
    if args.check:
        expected = (HERE / "live_results.json").read_bytes()
        run.require(run.encode(result) == expected, "Live snapshot drift")
        print(result["postgres"], result["summary"])
    else:
        sys.stdout.buffer.write(run.encode(result))


if __name__ == "__main__":
    main()
