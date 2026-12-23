"""Verify only a newly created, network-isolated PostgreSQL 17 projection."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import signal
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from accessrisk.pg_grant_acceptance import (
    COLUMNS,
    REGIONS,
    SCENARIOS,
    check_approval,
    encode,
    summarize,
)

if __package__:
    from . import verify_v3_postgres as v3
else:
    import verify_v3_postgres as v3

WEB = Path(__file__).resolve().parents[1] / "web/grant-acceptance-data.js"

# A deliberately small, already projected relation. All values are synthetic.
SETUP = """
CREATE ROLE ga_reader LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE ga_orders NOLOGIN;
CREATE ROLE ga_team NOLOGIN;
CREATE ROLE ga_relief NOLOGIN;
GRANT ga_relief TO ga_team WITH INHERIT TRUE, SET FALSE;
CREATE TABLE public.order_masked (
    order_id int PRIMARY KEY,
    region text UNIQUE NOT NULL,
    phone text NOT NULL,
    state text NOT NULL,
    case_status text NOT NULL,
    service text NOT NULL,
    control_only text NOT NULL
);
INSERT INTO public.order_masked VALUES
    (1, 'east',  '****1011', 'open', 'new', 'a', 'c1'),
    (2, 'south', '****2022', 'open', 'new', 'b', 'c2'),
    (3, 'west',  '****3033', 'open', 'new', 'c', 'c3'),
    (4, 'north', '****4044', 'open', 'new', 'd', 'c4');
ALTER TABLE public.order_masked ENABLE ROW LEVEL SECURITY;
"""

GRANT_SIX = """
GRANT SELECT (order_id, region, phone, state, case_status, service)
    ON public.order_masked TO ga_orders;
"""
EAST = """
CREATE POLICY east_orders ON public.order_masked FOR SELECT TO ga_orders USING (region='east');
"""
JOIN_ORDERS = "GRANT ga_orders TO ga_reader WITH INHERIT TRUE, SET FALSE;"

# Changes are cumulative within one disposable database. No statement contains outside input.
CHANGES = {
    "matched": GRANT_SIX + EAST + JOIN_ORDERS,
    "missing_column": "REVOKE SELECT (service) ON public.order_masked FROM ga_orders;",
    "wide_rows": """
        GRANT SELECT (service) ON public.order_masked TO ga_orders;
        ALTER POLICY east_orders ON public.order_masked USING (true);
    """,
    "table_grant": """
        ALTER POLICY east_orders ON public.order_masked USING (region='east');
        GRANT SELECT ON public.order_masked TO ga_orders;
    """,
    "inherited": "REVOKE SELECT ON public.order_masked FROM ga_orders;"
    + GRANT_SIX
    + """
        GRANT SELECT (region, phone, control_only) ON public.order_masked TO ga_relief;
        CREATE POLICY relief ON public.order_masked FOR SELECT TO ga_relief
            USING (region IN ('east','south'));
        GRANT ga_team TO ga_reader WITH INHERIT TRUE, SET FALSE;
    """,
    "residual": "REVOKE ga_orders FROM ga_reader;",
    "no_policy": """
        REVOKE ga_team FROM ga_reader;
        DROP POLICY relief ON public.order_masked;
        DROP POLICY east_orders ON public.order_masked;
    """
    + JOIN_ORDERS,
    "bad_mask": EAST + "UPDATE public.order_masked SET phone='****9099' WHERE region='east';",
    "repaired": "UPDATE public.order_masked SET phone='****1011' WHERE region='east';",
    "revoked": "REVOKE ga_orders FROM ga_reader;",
}

# The owner separately proves an empty response cannot be caused by an absent fixture row.
INVENTORY = """
SELECT current_setting('server_version_num'),
    (SELECT count(*)=4 AND count(DISTINCT region)=4 AND
        bool_and(region IN ('east','south','west','north')) FROM public.order_masked)
    AND (SELECT array_agg(attname::text ORDER BY attnum) =
        ARRAY['order_id','region','phone','state','case_status','service','control_only']
        FROM pg_attribute WHERE attrelid='public.order_masked'::regclass
        AND attnum>0 AND NOT attisdropped);
"""

READER = """
SELECT 'reader',
    current_user = 'ga_reader' AND session_user = current_user
    AND (SELECT rolcanlogin AND NOT rolsuper AND NOT rolbypassrls
        FROM pg_roles WHERE rolname=current_user)
    AND (SELECT relowner <> current_user::regrole AND relrowsecurity
        FROM pg_class WHERE oid='public.order_masked'::regclass)
    AND row_security_active('public.order_masked')
    AND NOT has_table_privilege('public.order_masked',
        'INSERT,UPDATE,DELETE,TRUNCATE,REFERENCES,TRIGGER')
    AND NOT has_any_column_privilege('public.order_masked','INSERT,UPDATE,REFERENCES')
    AND pg_has_role('ga_orders','USAGE') = EXISTS (
        SELECT FROM pg_auth_members WHERE member=current_user::regrole
        AND roleid='ga_orders'::regrole AND inherit_option AND NOT set_option)
    AND pg_has_role('ga_team','USAGE') = EXISTS (
        SELECT FROM pg_auth_members WHERE member=current_user::regrole
        AND roleid='ga_team'::regrole AND inherit_option AND NOT set_option)
    AND EXISTS (SELECT FROM pg_auth_members WHERE member='ga_team'::regrole
        AND roleid='ga_relief'::regrole AND inherit_option AND NOT set_option)
    AND pg_has_role('ga_team','USAGE') = pg_has_role('ga_relief','USAGE'),
    has_table_privilege('public.order_masked','SELECT'),
    pg_has_role('ga_orders','USAGE'), pg_has_role('ga_relief','USAGE'),
"""

# Prespecified synthetic suffixes. A shape-only check would miss the same-name mutation.
TAILS = {"north": "4044", "south": "2022", "east": "1011", "west": "3033"}


def probes():
    privileges = [
        f"has_column_privilege('public.order_masked','{name}','SELECT')" for name in COLUMNS
    ]
    lines = [READER + ", ".join(privileges) + ";", r"\set ON_ERROR_STOP off"]
    for i, region in enumerate(REGIONS):
        for j, column in enumerate(COLUMNS):
            test = (
                f"CASE WHEN phone='****{TAILS[region]}' THEN 'verified' ELSE 'mismatch' END"
                if column == "phone"
                else f"CASE WHEN {column} IS NOT NULL THEN 'seen' ELSE 'null' END"
            )
            lines.append(f"SELECT {test} FROM public.order_masked WHERE region='{region}';")
            lines.append(rf"\echo cell {i} {j} :SQLSTATE :ROW_COUNT")
    return "\n".join([*lines, r"\set ON_ERROR_STOP on", r"\echo finished", ""])


@contextmanager
def isolated(work: Path):
    """Use a local immutable image reference and only remove Docker's own receipt ID."""
    if os.environ.get(
        "DOCKER_HOST"
    ) != f"unix://{Path.home()}/.colima/default/docker.sock" or os.environ.get("DOCKER_CONTEXT"):
        raise RuntimeError("Use only the local default Colima socket, without DOCKER_CONTEXT")
    image = v3.docker("image", "inspect", v3.IMAGE, "--format", "{{.Id}}")
    if not re.fullmatch("sha256:[0-9a-f]{64}", image):
        raise RuntimeError("The pre-existing local PostgreSQL image is required")
    receipt = work / "owned.cid"
    if receipt.exists() or receipt.is_symlink():
        raise RuntimeError("A new, private container receipt is required")
    try:
        cid = v3.docker(
            "run",
            "--detach",
            "--rm",
            "--pull=never",
            "--network",
            "none",
            "--name",
            "accessrisk-accept-" + uuid4().hex,
            "--cidfile",
            str(receipt),
            "--tmpfs",
            "/var/lib/postgresql/data",
            "--log-driver",
            "none",
            "-e",
            "POSTGRES_HOST_AUTH_METHOD=trust",
            image,
            "postgres",
            "-c",
            "listen_addresses=",
            "-c",
            "log_min_messages=panic",
            "-c",
            "log_min_error_statement=panic",
        )
        if not re.fullmatch("[0-9a-f]{64}", cid) or receipt.read_text().strip() != cid:
            raise RuntimeError("Container receipt mismatch")
        info = v3.docker(
            "container",
            "inspect",
            cid,
            "--format",
            "{{.Id}} {{.Image}} {{.HostConfig.NetworkMode}} {{.HostConfig.AutoRemove}} "
            "{{if .HostConfig.PortBindings}}published{{else}}private{{end}}",
        )
        if info.split() != [cid, image, "none", "true", "private"]:
            raise RuntimeError("Unexpected fixture settings")
        fixture = v3.Fixture(cid)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                if (
                    v3.docker("exec", cid, "cat", "/proc/1/comm") == "postgres"
                    and fixture.sql("SELECT current_setting('listen_addresses') = '';") == "t"
                ):
                    break
            except RuntimeError:
                pass
            time.sleep(0.25)
        else:
            raise RuntimeError("Isolated PostgreSQL was not ready")
        yield fixture
    finally:
        if receipt.exists():
            owned = receipt.read_text().strip()
            if not re.fullmatch("[0-9a-f]{64}", owned):
                raise RuntimeError("Invalid owner receipt")
            subprocess.run(
                ["docker", "rm", "--force", owned], capture_output=True, check=False, timeout=30
            )
            if v3.docker("ps", "-a", "-q", "--filter", "id=" + owned):
                raise RuntimeError("The temporary PostgreSQL container did not exit")


def run():
    check_approval()
    observations = {}
    with (
        tempfile.TemporaryDirectory(prefix="pg-accept-") as folder,
        isolated(Path(folder)) as fixture,
    ):
        fixture.sql(SETUP)
        for step in SCENARIOS:
            version, intact = fixture.sql(CHANGES[step.key] + "\n" + INVENTORY).split("|")
            if int(version) // 10000 != 17 or intact != "t":
                raise RuntimeError("Unexpected PostgreSQL version or fixture contents")
            observations[step.key] = fixture.sql(probes(), role="ga_reader")
    return summarize(f"17.{int(version) % 10000}", observations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--write-web", action="store_true")
    flags.add_argument("--check", action="store_true")
    args = parser.parse_args()

    def stop(signum, _):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, stop)
    data = run()
    snapshot = encode(data)
    if args.write_web:
        WEB.write_bytes(snapshot)
    if args.check and WEB.read_bytes() != snapshot:
        raise SystemExit("Acceptance snapshot differs from the isolated run")
    print(json.dumps(data["totals"], sort_keys=True))
    print(f"PostgreSQL {data['postgres']}, SHA-256 {hashlib.sha256(snapshot).hexdigest()}")


if __name__ == "__main__":
    main()
