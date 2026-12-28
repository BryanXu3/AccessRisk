"""Review two overlapping removals. No database driver or real identities are required."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SNAPSHOT = ROOT / "web/governance-batch-data.js"
OBSERVATIONS = HERE / "observations.json"
DATA_ID = "bd948065ba8184887f8a1c1614c209da040ce3b83a7d103e34c8ef6cd3e00da3"
# (synthetic subject, source). The final pair belongs to different subjects.
PAIRS = {
    "duplicate": (("S00022", 1), ("S00022", 2)),
    "delayed": (("S02375", 1), ("S02375", 2)),
    "prior": (("S00014", 2), ("S00014", 3)),
    "optional": (("S00411", 1), ("S00411", 2)),
    "retained": (("S02000", 2), ("S02000", 3)),
    "separate": (("S00022", 1), ("S02375", 2)),
}
METHODS = ("preview", "rc", "rr", "serial", "revision_today", "revision_term")
ORDERS = ("AB", "BA")
CASES = tuple((name, method, order) for name in PAIRS for method in METHODS for order in ORDERS)
SUBJECTS = sorted({key for pair in PAIRS.values() for key, _ in pair})


def require(condition, message):
    if not condition:
        raise ValueError(message)


@cache
def _expected_snapshot():
    """Cache only the independently regenerated digest, never the file under review."""
    from scripts.study_governance_batch import encode, study

    rebuilt = study()
    require(
        rebuilt["input_sha256"] == DATA_ID and rebuilt["as_of"] == "2026-12-13",
        "Unexpected source tables or review date",
    )
    return hashlib.sha256(encode(rebuilt)).digest()


def subjects():
    """Bind the dates, ordered fields and employee records before reading five subjects."""
    try:
        raw = SNAPSHOT.read_bytes()
    except OSError as error:
        raise ValueError("Missing synthetic inventory snapshot") from error
    require(
        hashlib.sha256(raw).digest() == _expected_snapshot(),
        "Inventory snapshot differs from the synthetic replay",
    )
    text = raw.decode("utf-8")
    data = json.loads(text.removeprefix("window.GOVERNANCE_BATCH = ").removesuffix(";\n"))
    require(
        data["schema"] == "governance-batch/1"
        and data["synthetic"] is True
        and data["input_sha256"] == DATA_ID,
        "Expected the fixed synthetic governance roster",
    )
    picked = {p["id"]: p for p in data["people"] if p["id"] in SUBJECTS}
    require(sorted(picked) == SUBJECTS, "Missing example")
    for row in picked.values():
        require(row["evaluated"] and row["status"] != "left", "Not an eligible employee")
        require(all(g["start"] <= 0 < g["end"] for g in row["grants"]), "Unexpected start")
        require(row["posts"][0]["kind"] == "primary", "Missing horizon")
    return picked, data["policy_atoms"]


@dataclass(frozen=True)
class Gaps:
    prior: int
    lost: int
    first: int | None
    today: int


def reference(roster, pair, removed):
    """Daily oracle using fixed business requirements and a separate flat grant matrix."""
    from accessrisk.enterprise_fixture import DUTIES, PERMITTED_FIELDS, REGIONS
    from scripts.study_governance_batch import MATRIX

    def expand(operations, areas):
        result = set()
        for op in operations:
            table, names = PERMITTED_FIELDS[op].split(":")
            result.update((op, table, field, area) for field in names.split() for area in areas)
        return result

    prior = lost = today = 0
    first = None
    for sid in sorted({sid for sid, _ in pair}):
        employee = roster[sid]
        rights = {}
        for grant in employee["grants"]:
            scope = grant["scope"]
            rights[grant["source"]] = expand(
                MATRIX[grant["role"]].split(), REGIONS if scope == "all" else [scope]
            )
        for day in range(employee["posts"][0]["end"]):
            required, had, keep = set(), set(), set()
            for job in employee["posts"]:
                if job["start"] <= day < job["end"]:
                    duty = DUTIES[job["duty"]]
                    areas = REGIONS if duty["nationwide"] else [job["region"]]
                    required |= expand(duty["needs"], areas)
            for grant in employee["grants"]:
                if grant["start"] <= day < grant["end"]:
                    source = grant["source"]
                    had |= rights[source]
                    if (sid, source) not in removed:
                        keep |= rights[source]
            prior += len(required - had)
            if loss := (required & had) - keep:
                if day == 0:
                    today += len(loss)
                lost += len(loss)
                first = day if first is None else min(first, day)
    return Gaps(prior, lost, first, today)


def oracle():
    roster, _ = subjects()
    out = {}
    for name, pair in PAIRS.items():
        for sid, source in pair:
            grant_ids = {g["source"] for g in roster[sid]["grants"]}
            require(source in grant_ids, name)
            require(not reference(roster, pair, {(sid, source)}).lost, name)
        out[name] = reference(roster, pair, set(pair))
    return out


def verify(doc):
    """Reconstruct decisions without SQL. Fail on missing, repeated or impossible schedules."""
    require(
        isinstance(doc, dict) and set(doc) == {"schema", "input_sha256", "server", "trials"},
        "Document keys",
    )
    require(doc["schema"] == "review-commit/1" and doc["input_sha256"] == DATA_ID, "Snapshot")
    require(type(doc["server"]) is int and 170000 <= doc["server"] < 180000, "PG 17 only")
    trials = doc["trials"]
    require(
        isinstance(trials, list)
        and all(
            isinstance(row, dict) and {"case", "method", "order"} <= row.keys() for row in trials
        ),
        "Trial list",
    )
    expected = oracle()
    require([(t["case"], t["method"], t["order"]) for t in trials] == list(CASES), "Schedules")
    totals = {
        method: {"schedules": 0, "gaps": 0, "lost": 0, "commits": 0, "restarts": 0, "holds": 0}
        for method in METHODS
    }
    for row in trials:
        case, method, order = row["case"], row["method"], row["order"]
        pair, risk = PAIRS[case], expected[case]
        same = pair[0][0] == pair[1][0]
        require(
            set(row)
            == {
                "case",
                "method",
                "order",
                "preview",
                "restart",
                "recheck",
                "committed",
                "lost",
                "first",
                "prior",
            },
            "Unexpected observation fields",
        )
        mode = row["restart"]
        require(compact(row["preview"]) == "[0,0]", "Both previews must pass")
        require(all(type(row[field]) is int for field in ("prior", "lost")), "Invalid count")
        require(
            all(row[field] is None or type(row[field]) is int for field in ("first", "recheck")),
            "Invalid day or recheck",
        )
        if method.startswith("revision_"):
            require(mode == ("stale" if same else None), "Version check")
        elif method == "serial":
            # A safe pair need not conflict. Sharing a subject alone does not imply a cycle.
            require(mode == "40001" or (not risk.lost and mode is None), "Serialization conflict")
        else:
            require(mode is None, "Unexpected restart")
        hold = False
        if mode:
            check = risk.today if method == "revision_today" else risk.lost
            require(row["recheck"] == check, "Second decision did not cover the expected range")
            hold = bool(check)
        else:
            require(row["recheck"] is None, "Unexpected recheck")
        require(row["committed"] == order[: 1 if hold else 2], "Committed actors")
        require(row["prior"] == risk.prior, "Prior gap")
        require(row["first"] == (None if hold else risk.first), "When the new loss begins")
        require(row["lost"] == (0 if hold else risk.lost), "Final permission-days")
        stats = totals[method]
        stats["schedules"] += 1
        stats["gaps"] += int(row["lost"] > 0)
        stats["lost"] += row["lost"]
        stats["commits"] += len(row["committed"])
        stats["restarts"] += int(mode is not None)
        stats["holds"] += int(hold)
    return totals


def compact(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
