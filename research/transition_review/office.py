"""Dated joins for a read-only IAM review. Never infer business need from a role or a login."""

from __future__ import annotations

import csv
import io
import json
import re
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from accessrisk.transfer_catalog import code, default_catalog, digest, validate_catalog
from accessrisk.transfer_plan import solve
from research.role_transition.build_web import summarize
from research.role_transition.fixtures import cases

MAX_TABLE = 4 * 1024 * 1024
MAX_SUBJECTS = 250
MAX_OUTPUT = 20 * 1024 * 1024
SCHEMA = "staff-review/1"
STAFF = "subject department from_job to_job horizon hr_on tasks_on grants_on offers_on"
DUTIES = "subject task duty region start until"
SOURCES = "subject source role scope via mode start until template"
USAGE = "subject coverage_from coverage_until last_login"
ACTIONS = "subject start period_until decision source via role scope access_until review_id review"
KEYS = ("hr_on", "tasks_on", "grants_on", "offers_on")


def require(test, message):
    if not test:
        raise ValueError(message)


def day(value: str) -> date:
    require(
        isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value),
        "Expected YYYY-MM-DD",
    )
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("Invalid calendar date") from None


def at(origin: date, offset: int) -> str:
    try:
        return (origin + timedelta(days=offset)).isoformat()
    except OverflowError:
        raise ValueError("Calendar outside date range") from None


def load(path: Path, max_bytes=None) -> str:
    limit = MAX_TABLE if max_bytes is None else max_bytes
    require(path.is_file() and not path.is_symlink(), "Missing or indirect input file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit and b"\x00" not in data, "Invalid input length or NUL")
    return data.decode("utf-8-sig")


def read_json(path):
    def unique(rows):
        obj = dict(rows)
        require(len(obj) == len(rows), "Duplicate JSON key")
        return obj

    return json.loads(load(path), object_pairs_hook=unique)


def table(path: Path, columns: str, maximum=MAX_SUBJECTS * 64, *, max_bytes=None):
    yield from parse(load(path, max_bytes), path.name, columns, maximum)


def parse(text, name, columns, maximum=MAX_SUBJECTS * 64):
    raw = csv.reader(io.StringIO(text, newline=""), strict=True)
    names = columns.split()
    require(next(raw, None) == names, f"{name}: expected {columns}")
    for n, record in enumerate(raw, 2):
        require(
            n - 1 <= maximum and len(record) == len(names),
            f"{name}: row count or width at {n}",
        )
        require(
            all(s == s.strip() and s.isprintable() and len(s) <= 96 for s in record),
            f"{name}: invalid cell at {n}",
        )
        yield dict(zip(names, record, strict=True))


def as_csv(columns, records):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(columns.split())
    for record in records:
        require(len(record) == len(columns.split()), "Record width")
        require(
            all(not str(s).lstrip().startswith(("=", "+", "-", "@")) for s in record),
            "Formula-like export cell",
        )
        writer.writerow(record)
    return out.getvalue()


def write_new(folder: Path, texts: dict[str, str]):
    """Build every file in memory first. Refuse existing destinations."""
    require(
        sum(len(t.encode()) for t in texts.values()) <= MAX_OUTPUT, "Output too large; split roster"
    )
    folder.mkdir(mode=0o700, parents=False, exist_ok=False)
    for name, text in texts.items():
        with (folder / name).open("x", encoding="utf-8", newline="") as stream:
            stream.write(text)


SHEETS = {"staff": STAFF, "tasks": DUTIES, "sources": SOURCES}


def read_tables(folder):
    return {
        key: list(
            table(
                folder / (key + ".csv"),
                header,
                MAX_SUBJECTS if key == "staff" else MAX_SUBJECTS * 64,
            )
        )
        for key, header in SHEETS.items()
    }


def evidence(tables):
    # CSV quoting, row order and transport line endings are not part of the policy.
    return {
        name: {"rows": len(rows), "sha256": digest(sorted(rows, key=digest))}
        for name, rows in tables.items()
    }


def manifest(stamp, catalog, tables):
    return {
        "schema": SCHEMA,
        "as_of": stamp,
        "catalog_sha256": digest(catalog),
        "tables": evidence(tables),
    }


def issue(directory, stamp, counts):
    """Export-side only. The independent totals must refer to the three source systems."""
    day(stamp)
    catalog = read_json(directory / "catalog.json")
    validate_catalog(catalog)
    tables = read_tables(directory)
    require(
        counts == {key: len(rows) for key, rows in tables.items()} and counts["staff"] > 0,
        "Counts do not match the source systems",
    )
    out = json.dumps(manifest(stamp, catalog, tables), indent=2) + "\n"
    with (directory / "review.json").open("x", encoding="utf-8") as f:
        f.write(out)


def sample():
    origin = date(2026, 12, 13)
    stamp = origin.isoformat()
    directory, work, access, activity = [], [], [], []
    catalog = default_catalog()
    # This fixture covers the modern systems only. The unverified legacy exporter is
    # out of scope, not a source of silently inferred denial evidence.
    del (
        catalog["roles"]["legacy"],
        catalog["actions"]["legacy_export"],
        catalog["systems"]["legacy"],
    )
    catalog["fields"] = {
        k: v for k, v in catalog["fields"].items() if not k.startswith("legacy_report.")
    }
    catalog["revision"] = "retail-assessed-v1"
    for row in cases():
        q = row["request"]
        employee = q["subject"]
        directory.append(
            [
                employee,
                row["department"],
                row["from_job"],
                row["to_job"],
                q["horizon"],
                *[stamp] * 4,
            ]
        )
        for job in q["posts"]:
            work.append(
                [
                    employee,
                    job["id"],
                    job["duty"],
                    job["region"],
                    at(origin, job["start"]),
                    at(origin, job["end"]),
                ]
            )
        for route in q["sources"]:
            access.append(
                [
                    employee,
                    route["id"],
                    route["role"],
                    route["scope"],
                    route["via"],
                    route["mode"],
                    at(origin, route["start"]),
                    at(origin, route["end"]),
                    int(route["id"] in q["template"]),
                ]
            )
        if row["id"] in {"handover", "backup", "rotation", "gap"}:
            ago = {"handover": 5, "backup": 121, "rotation": 3, "gap": None}[row["id"]]
            activity.append([employee, at(origin, -180), stamp, at(origin, -ago) if ago else ""])
    files = {
        "catalog.json": json.dumps(catalog, indent=2, ensure_ascii=False) + "\n",
        "staff.csv": as_csv(STAFF, directory),
        "tasks.csv": as_csv(DUTIES, work),
        "sources.csv": as_csv(SOURCES, access),
        "activity.csv": as_csv(USAGE, activity),
    }
    tables = {key: list(parse(files[key + ".csv"], key, header)) for key, header in SHEETS.items()}
    files["review.json"] = json.dumps(manifest(stamp, catalog, tables), indent=2) + "\n"
    return files


def _activity(folder, subjects, origin):
    evidence = {}
    path = folder / "activity.csv"
    if not path.exists():
        return evidence
    for row in table(path, USAGE, MAX_SUBJECTS):
        key = row["subject"]
        require(key in subjects and key not in evidence, "Unknown or repeated activity subject")
        left, right = day(row["coverage_from"]), day(row["coverage_until"])
        seen = day(row["last_login"]) if row["last_login"] else None
        require(
            left < right <= origin and (not seen or left <= seen < right),
            "Activity outside observation",
        )
        evidence[key] = {
            "complete_through_cut": right == origin,
            "covered_days": (right - left).days,
            "days_since_login": (origin - seen).days if seen else None,
        }
    return evidence


def review(folder: Path):
    manifest = read_json(folder / "review.json")
    require(
        isinstance(manifest, dict)
        and set(manifest) == {"schema", "as_of", "catalog_sha256", "tables"}
        and manifest["schema"] == SCHEMA,
        "Invalid review manifest",
    )
    origin = day(manifest["as_of"])
    cat = read_json(folder / "catalog.json")
    roles = validate_catalog(cat)
    require(
        digest(cat) == manifest["catalog_sha256"],
        "Policy or field catalog changed; revalidate first",
    )
    tables = read_tables(folder)
    require(
        digest(manifest["tables"]) == digest(evidence(tables)),
        "Staff, tasks or sources differ from the original export",
    )
    roster = {}
    for row in tables["staff"]:
        uid = row["subject"]
        require(code(uid) and uid not in roster, "Invalid or repeated staff key")
        require(all(row[k] for k in ("department", "from_job", "to_job")), "Missing staff label")
        require(re.fullmatch(r"[1-9][0-9]{0,2}", row["horizon"]), "Invalid horizon")
        at(origin, int(row["horizon"]))
        roster[uid] = row
    require(roster, "Empty roster")
    jobs = defaultdict(list)
    grants = defaultdict(list)
    template = defaultdict(list)
    for row in tables["tasks"]:
        uid = row["subject"]
        require(uid in roster, "Unmatched duty subject")
        jobs[uid].append(
            {
                "id": row["task"],
                "duty": row["duty"],
                "region": row["region"],
                "start": (day(row["start"]) - origin).days,
                "end": (day(row["until"]) - origin).days,
            }
        )
    for row in tables["sources"]:
        uid = row["subject"]
        require(uid in roster and row["template"] in {"0", "1"}, "Unmatched source or template")
        grants[uid].append(
            {
                "id": row["source"],
                "role": row["role"],
                "scope": row["scope"],
                "via": row["via"],
                "mode": row["mode"],
                "start": (day(row["start"]) - origin).days,
                "end": (day(row["until"]) - origin).days,
            }
        )
        if row["template"] == "1":
            template[uid].append(row["source"])
    usage = _activity(folder, roster, origin)
    reports = []
    size = 0
    for uid, person in sorted(roster.items()):
        stale = [key for key in KEYS if not person[key] or day(person[key]) != origin]

        def order(row):
            return row["id"]

        req = {
            "subject": uid,
            "horizon": int(person["horizon"]),
            "verified": not stale,
            "posts": sorted(jobs[uid], key=order),
            "sources": sorted(grants[uid], key=order),
            "template": sorted(template[uid]),
        }
        result = solve(req, catalog=cat)
        result.update({key: person[key] for key in ("department", "from_job", "to_job")})
        result.update(
            id=uid,
            title=person["from_job"] + " → " + person["to_job"],
            story="由本地表格按人员代码关联。岗位名称与登录频率只用于复核，任务依据来自独立排班。",
            stale=stale,
            snapshots={key: person[key] for key in KEYS},
            usage=usage.get(uid),
        )
        size += len(json.dumps(result, ensure_ascii=False).encode())
        require(size <= MAX_OUTPUT // 3, "Combined evidence too large; split roster")
        reports.append(result)
    bundle = {
        "schema": reports[0]["schema"],
        "as_of": origin.isoformat(),
        "inputs": manifest["tables"],
        "catalog": cat | {"roles": roles},
        "cases": reports,
        "summary": summarize(reports),
    }
    bundle["review_id"] = digest(bundle)
    return bundle


def worklist(bundle):
    origin = day(bundle["as_of"])
    for result in bundle["cases"]:
        plan = result["methods"].get("plan")
        uid = result["subject"]
        if not plan:
            yield [
                uid,
                origin.isoformat(),
                at(origin, result["request"]["horizon"]),
                "hold",
                "",
                "",
                "",
                "",
                "",
                bundle["review_id"],
                result["reason"],
            ]
            continue
        sources = {s["id"]: s for s in result["request"]["sources"]}
        periods = list(zip(result["periods"], plan["periods"], strict=True))
        # A change to an unrelated task or source can split a continuous grant.
        ends = [{} for _ in periods]
        for i in reversed(range(len(periods))):
            period, step = periods[i]
            later = ends[i + 1] if i + 1 < len(periods) else {}
            ends[i] = {k: later.get(k, period["end"]) for k in step["selected"]}
        for i, (period, step) in enumerate(periods):
            stamp = [uid, at(origin, period["start"]), at(origin, period["end"])]
            manual = step["overlap_conflicts"] or step["remove_first_missing"]
            flags = "coordinate" if manual else "review"
            for action in ("remove", "add", "expired", "activated"):
                for key in step[action]:
                    row = sources[key]
                    until = at(origin, ends[i][key]) if action in {"add", "activated"} else ""
                    yield [
                        *stamp,
                        action,
                        key,
                        row["via"],
                        row["role"],
                        row["scope"],
                        until,
                        bundle["review_id"],
                        flags,
                    ]
            if not any(step[tag] for tag in ("remove", "add", "expired", "activated")):
                yield [*stamp, "retain", "", "", "", "", "", bundle["review_id"], flags]
        for key in plan["review_after"]:
            row = sources[key]
            yield [
                uid,
                at(origin, result["request"]["horizon"]),
                "",
                "recheck",
                key,
                row["via"],
                row["role"],
                row["scope"],
                "",
                bundle["review_id"],
                "expires_later",
            ]
