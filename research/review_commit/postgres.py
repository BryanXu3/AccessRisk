"""Two ordinary sessions on a disposable PostgreSQL 17 instance. No external DSN."""

from __future__ import annotations

import tempfile
from contextlib import ExitStack
from pathlib import Path

from accessrisk.enterprise_catalog import build_catalog
from accessrisk.enterprise_fixture import REGIONS, ROLES
from accessrisk.enterprise_iam import approved, atoms, expand_roles
from research.review_commit.model import CASES, DATA_ID, PAIRS, SUBJECTS, require, subjects
from scripts.verify_pg_grant_acceptance import isolated
from scripts.verify_pooled_postgres import Backend

REVIEWER = "jr_reviewer"
SETUP = """
CREATE ROLE jr_reviewer LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE TABLE roster (person int PRIMARY KEY, revision int NOT NULL DEFAULT 0);
CREATE TABLE route (person int, slot int, expires int NOT NULL, active boolean NOT NULL DEFAULT TRUE,
    PRIMARY KEY(person, slot));
CREATE TABLE covers (person int, slot int, atom int, PRIMARY KEY(person, slot, atom),
    FOREIGN KEY(person,slot) REFERENCES route);
CREATE TABLE need (person int, atom int, expires int NOT NULL, PRIMARY KEY(person, atom));
GRANT SELECT ON roster,route,covers,need TO jr_reviewer;
GRANT UPDATE (active) ON route TO jr_reviewer;
GRANT UPDATE (revision) ON roster TO jr_reviewer;
CREATE VIEW required_days AS
SELECT person, atom, generate_series(0,expires-1) AS day FROM need;
CREATE VIEW paths AS
SELECT person, atom, slot, expires, active FROM covers JOIN route USING (person,slot);
GRANT SELECT ON paths,required_days TO jr_reviewer;
"""
# No uploaded role names, time strings, SQL identifiers or query text.
TABLES = ("roster(person)", "route(person,slot,expires)", "covers", "need")


def insert(table, records):
    require(table in TABLES and records, "Expected fixed local fixture rows")
    rows = []
    for values in records:
        require(all(type(v) is int and 0 <= v < 10000 for v in values), "Invalid index")
        rows.append("(" + ",".join(map(str, values)) + ")")
    return "INSERT INTO " + table + " VALUES " + ",".join(rows) + ";\n"


def number(sid):
    return SUBJECTS.index(sid) + 1


def fixture_sql():
    selected, dictionary = subjects()
    actions = {a["id"]: a for a in build_catalog()["actions"]}
    roles = expand_roles(ROLES, actions)
    index = {tuple(cell): i for i, cell in enumerate(dictionary)}
    routes, paths, needs = [], [], []
    for sid in SUBJECTS:
        pid, person = number(sid), selected[sid]
        horizon = person["posts"][0]["end"]
        ends = {}
        for post in person["posts"]:
            if post["start"] <= 0 < post["end"]:
                for right in approved(post)[0]:
                    ends[right] = max(ends.get(right, 0), min(horizon, post["end"]))
        needs.extend((pid, index[right], end) for right, end in ends.items())
        for grant in person["grants"]:
            scope = grant["scope"]
            areas = sorted(REGIONS) if scope == "all" else [scope]
            rights = atoms(actions, roles[grant["role"]]["effective"], areas)
            key = (pid, grant["source"])
            routes.append((*key, grant["end"]))
            paths.extend((*key, index[right]) for right in rights)
    values = [[(number(sid),) for sid in SUBJECTS], routes, paths, needs]
    return SETUP + "".join(insert(k, sorted(rows)) for k, rows in zip(TABLES, values, strict=True))


def command(session, text):
    # Only the write and commit can legitimately fail in these fixed schedules.
    # Read back SQLSTATE before psql executes anything else.
    session.send(
        "\\set ON_ERROR_STOP off\n" + text + "\n\\echo :SQLSTATE :ROW_COUNT\n\\set ON_ERROR_STOP on"
    )
    (result,) = session.receive()
    state, affected = result.split()
    require(state in ("00000", "40001"), "Unexpected SQL response " + state)
    return state, int(affected)


def measure(session, person, remove=0, today=False):
    """How many formerly covered mandatory atom-days would disappear?"""
    limit = "AND day=0" if today else ""
    # Version and coverage are read in ONE statement at READ COMMITTED.
    sql = f"""
    WITH checks AS (
      SELECT d.day,
        EXISTS (SELECT FROM paths p WHERE p.person=d.person AND p.atom=d.atom
                  AND p.expires>d.day) AS original,
        EXISTS (SELECT FROM paths p WHERE p.person=d.person AND p.atom=d.atom AND p.active
                  AND p.slot<>{remove} AND p.expires>d.day) AS retained
      FROM required_days d WHERE d.person={person} {limit}
    )
    SELECT (SELECT revision FROM roster WHERE person={person}),
           count(*) FILTER (WHERE NOT original),
           count(*) FILTER (WHERE original AND NOT retained),
           coalesce(min(day) FILTER (WHERE original AND NOT retained), -1)
      FROM checks;
    """
    return tuple(int(v) for v in session.query(sql))


def begin(session, method):
    level = {"rr": "REPEATABLE READ", "serial": "SERIALIZABLE", "preview": "SERIALIZABLE"}
    session.send(f"BEGIN ISOLATION LEVEL {level.get(method, 'READ COMMITTED')};")
    require(not session.receive(), "Unexpected BEGIN response")


def rollback(session):
    session.send("ROLLBACK;")
    require(not session.receive(), "Unexpected ROLLBACK response")


def apply(session, method, person, slot, revision):
    if method.startswith("revision_"):
        state, count = command(
            session,
            f"UPDATE roster SET revision=revision+1 WHERE person={person} AND revision={revision};",
        )
        require(state == "00000" and count in (0, 1), "Generation update")
        if count == 0:
            rollback(session)
            return "stale"
    state, count = command(
        session, f"UPDATE route SET active=false WHERE person={person} AND slot={slot} AND active;"
    )
    if state == "40001":
        rollback(session)
        return state
    require(count == 1, "Missing source")
    state, _ = command(session, "COMMIT;")
    return None if state == "00000" else state


def run_pair(admin, workers, case, method, order):
    """Both reviewers read before either writes. No random sleeps or race-dependent winner."""
    admin.send("BEGIN; UPDATE route SET active=true; UPDATE roster SET revision=0; COMMIT;")
    require(not admin.receive(), "Reset")
    pair = dict(zip("AB", PAIRS[case], strict=True))
    day_zero = method == "revision_today"
    revision, preview = {}, {}
    for actor, (sid, slot) in pair.items():
        worker = workers[actor]
        if method != "preview":
            begin(worker, method)
        revision[actor], _, preview[actor], _ = measure(worker, number(sid), slot, day_zero)
        require(revision[actor] == preview[actor] == 0, "Independent request is not safe")

    committed, restart, recheck = "", None, None
    for actor in order:
        worker = workers[actor]
        sid, slot = pair[actor]
        pid = number(sid)
        if method == "preview":
            # Stale approval: the serializable transaction contains ONLY the write.
            begin(worker, method)
        reason = apply(worker, method, pid, slot, revision[actor])
        if reason:
            require(actor == order[1] and restart is None, "Unexpected restart")
            restart = reason
            begin(worker, method)
            version, _, recheck, _ = measure(worker, pid, slot, day_zero)
            if recheck:
                rollback(worker)
                continue
            require(apply(worker, method, pid, slot, version) is None, "Second conflict")
        committed += actor

    # Read authoritative state from a third connection, including untouched subjects.
    admin.send("SELECT person,slot FROM route WHERE NOT active ORDER BY person,slot;")
    observed = [tuple(map(int, line.split("|"))) for line in admin.receive()]
    expected = sorted((number(pair[a][0]), pair[a][1]) for a in committed)
    require(observed == expected, "Committed source inventory differs")
    prior = lost = 0
    starts = []
    for sid in sorted({sid for sid, _ in pair.values()}):
        version, existing, additional, first = measure(admin, number(sid))
        expected_version = sum(pair[a][0] == sid for a in committed)
        require(version == (expected_version if method.startswith("revision_") else 0), "Version")
        prior += existing
        lost += additional
        if first >= 0:
            starts.append(first)
    return {
        "case": case,
        "method": method,
        "order": order,
        "preview": [preview["A"], preview["B"]],
        "restart": restart,
        "recheck": recheck,
        "committed": committed,
        "prior": prior,
        "lost": lost,
        "first": min(starts, default=None),
    }


def run():
    ddl = fixture_sql()
    with (
        tempfile.TemporaryDirectory(prefix="joint-review-") as folder,
        isolated(Path(folder)) as fixture,
        ExitStack() as stack,
    ):
        fixture.sql(ddl)
        server = int(fixture.sql("SHOW server_version_num;"))
        require(server // 10000 == 17, "Use the local PostgreSQL 17 fixture")
        admin = Backend(fixture, "postgres")
        stack.callback(admin.close)
        workers = {}
        pids = set()
        for actor in "AB":
            worker = workers[actor] = Backend(fixture, REVIEWER)
            stack.callback(worker.close)
            pid, role, safe = worker.query("""
                SELECT pg_backend_pid(), current_user,
                    NOT rolsuper AND NOT rolbypassrls AND session_user=current_user
                    AND NOT has_table_privilege('need','UPDATE')
                    AND NOT has_table_privilege('route','DELETE')
                    FROM pg_roles WHERE rolname=current_user;
            """)
            require(role == REVIEWER and safe == "t", "Unexpected worker privileges")
            pids.add(pid)
        require(len(pids) == 2, "Independent sessions required")
        trials = [run_pair(admin, workers, *spec) for spec in CASES]
    return {
        "schema": "review-commit/1",
        "input_sha256": DATA_ID,
        "server": server,
        "trials": trials,
    }
