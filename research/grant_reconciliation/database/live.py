"""Probe a private database through the actual reader account. No external DSN."""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path

import psycopg

from accessrisk.pg_grant_acceptance import COLUMNS, REGIONS, SCENARIOS, check_approval, summarize
from scripts import verify_pg_grant_acceptance as original

from .cluster import private_cluster

OPTIONAL_COLUMNS = tuple(c for c in COLUMNS if c != "region")
HEADER = original.READER + ", ".join(
    f"has_column_privilege('public.order_masked','{column}','SELECT')" for column in COLUMNS
)
ALL = 2 ** (len(OPTIONAL_COLUMNS) + len(REGIONS))


def probes():
    for area in REGIONS:
        for column in COLUMNS:
            observed = (
                f"CASE WHEN phone='****{original.TAILS[area]}' THEN 'verified' ELSE 'mismatch' END"
                if column == "phone"
                else f"CASE WHEN {column} IS NOT NULL THEN 'seen' ELSE 'null' END"
            )
            yield f"SELECT {observed} FROM public.order_masked WHERE region='{area}'"


QUERIES = tuple(probes())


@contextmanager
def _cluster(bin_dir: Path):
    # Ignore ambient client settings. The caller supplies trusted binaries only.
    defaults = {key: os.environ.pop(key) for key in list(os.environ) if key.startswith("PG")}
    try:
        with private_cluster(bin_dir) as folder:

            def connect(role):
                return psycopg.connect(
                    user=role,
                    dbname="postgres",
                    host=folder,
                    port=5432,
                    connect_timeout=5,
                    autocommit=True,
                    prepare_threshold=None,
                    options="-c statement_timeout=5000 -c lock_timeout=3000",
                )

            with connect("fixture_owner") as owner:
                owner.execute(original.SETUP)
                version, intact = owner.execute(original.INVENTORY).fetchone()
                if not intact or int(version) // 10000 != 17:
                    raise ValueError("Unexpected fixture contents or PostgreSQL version")
                with connect("ga_reader") as plain, connect("ga_reader") as planned:
                    ids = {db.info.backend_pid for db in (owner, plain, planned)}
                    if len(ids) != 3:
                        raise RuntimeError("Three independent sessions required")
                    yield owner, plain, planned, f"17.{int(version) % 10000}"
    finally:
        os.environ.update(defaults)


def _observe(reader, *, prepared=False):
    identity = reader.execute(HEADER).fetchone()
    if identity[:2] != ("reader", True) or any(type(x) is not bool for x in identity[1:]):
        raise RuntimeError("Reader identity or policy cannot be verified")
    output = ["reader|" + "|".join("t" if bit else "f" for bit in identity[1:])]
    for i, query in enumerate(QUERIES):
        r, c = divmod(i, len(COLUMNS))
        try:
            cursor = reader.execute(f"EXECUTE cell_{i}" if prepared else query)
            values = cursor.fetchall()
        except psycopg.errors.InsufficientPrivilege as error:
            if error.sqlstate != "42501":
                raise
            status = "42501 0"
        else:
            if len(values) > 1:
                raise RuntimeError("Expected one synthetic row per region")
            if values:
                output.append(values[0][0])
            status = f"00000 {len(values)}"
        output.append(f"cell {r} {c} {status}")
    return "\n".join([*output, "finished"])


def baseline(bin_dir):
    """Reproduce the original ten cases with an actual login over a private Unix socket."""
    check_approval()
    with _cluster(bin_dir) as (owner, reader, _, version):
        samples = {}
        for case in SCENARIOS:
            owner.execute(original.CHANGES[case.key])
            if not owner.execute(original.INVENTORY).fetchone()[1]:
                raise ValueError("Fixture was changed unexpectedly")
            samples[case.key] = _observe(reader)
        report = summarize(version, samples)
        # Other 17.x patch versions can be compared on outcomes independently.
        data = original.WEB.read_text(encoding="utf-8")
        expected = json.loads(data.removeprefix("window.GRANT_ACCEPTANCE = ").removesuffix(";\n"))
        if (
            report.pop("postgres") != version
            or not expected.pop("postgres").startswith("17.")
            or report != expected
        ):
            raise ValueError("Original four-region probe differs from the recorded observations")
        return version


def apply(owner, previous, mask):
    """One independent policy setting changes at a time. Each update is committed before reads."""
    bit = mask ^ previous
    if bit.bit_count() != 1:
        raise ValueError("Expected a single change")
    index = bit.bit_length() - 1
    if index < len(REGIONS):
        names = [f"'{area}'" for i, area in enumerate(REGIONS) if mask & (1 << i)]
        where = "region IN (" + ",".join(names) + ")" if names else "false"
        owner.execute(f"ALTER POLICY area_visibility ON public.order_masked USING ({where})")
    else:
        column = OPTIONAL_COLUMNS[index - len(REGIONS)]
        statement = (
            "GRANT SELECT ({}) ON public.order_masked TO ga_relief"
            if mask & bit
            else "REVOKE SELECT ({}) ON public.order_masked FROM ga_relief"
        )
        owner.execute(statement.format(column))


def run_grid(bin_dir):
    """Compare ad-hoc SQL and session-local prepared statements after each committed change."""
    with _cluster(bin_dir) as (owner, plain, planned, version):
        owner.execute("""
        GRANT ga_team TO ga_reader WITH INHERIT TRUE, SET FALSE;
        CREATE POLICY area_visibility ON public.order_masked FOR SELECT TO ga_relief USING (true);
        GRANT SELECT (order_id, region, phone, state, case_status, service, control_only)
            ON public.order_masked TO ga_relief;
        """)
        for i, query in enumerate(QUERIES):
            planned.execute(f"PREPARE cell_{i} AS {query}")
        result = [None] * ALL
        old = ALL - 1
        for step in range(ALL):
            mask = (ALL - 1) ^ (step ^ (step >> 1))
            if step:
                apply(owner, old, mask)
            old = mask
            regular = _observe(plain)
            cached = _observe(planned, prepared=True)
            if regular != cached or result[mask] is not None:
                raise ValueError(f"Reader disagreement or repeated configuration at {step}")
            result[mask] = regular
        if planned.execute("SELECT count(*) FROM pg_prepared_statements").fetchone() != (
            len(QUERIES),
        ):
            raise RuntimeError("Prepared statements did not persist")
        return version, result
