"""Freeze and independently verify open-goal CERT investigation fixtures."""

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import duckdb

from accessrisk.path_fixtures import ARM, previous_accounts

SOURCES = ("logon", "device", "file")
WINDOW = timedelta(minutes=30)
ROW_LIMIT = 25
SOURCE_LIMITS = {"logon": ROW_LIMIT - 1, "device": ROW_LIMIT, "file": ROW_LIMIT}
ACTION_SOURCE = {
    "Connect": "device",
    "Disconnect": "device",
    "FileCopy": "file",
    "Logoff": "logon",
}
GOALS = {
    "disconnect_then_logoff": ("Disconnect", "Logoff"),
    "connect_then_copy": ("Connect", "FileCopy"),
    "copy_then_logoff": ("FileCopy", "Logoff"),
    "copy": ("FileCopy",),
    "device_connected": ("Connect",),
    "session_ended": ("Logoff",),
}
QUESTIONS = {
    "connect_then_copy": (
        (
            "In the 30 minutes starting with this sign-in, did this account attach a removable "
            "device and then copy a file on the same machine?"
        ),
        (
            "On this computer, is there a Connect followed by a FileCopy for this account "
            "within 30 minutes of the selected Logon?"
        ),
    ),
    "copy_then_logoff": (
        (
            "Did the account copy a file and then sign out, both on the sign-in computer "
            "and within the first 30 minutes?"
        ),
        (
            "Did a FileCopy occur before or at a Logoff for this account on this computer "
            "during the 30-minute window starting at the selected Logon?"
        ),
    ),
    "disconnect_then_logoff": (
        "从这条登录记录起的 30 分钟内，该账户在同一台电脑上是否先断开了可移动设备，随后注销？",
        (
            "On the sign-in machine, did this account disconnect a removable device "
            "and then log off within 30 minutes of the selected sign-in?"
        ),
    ),
    "copy": (
        (
            "Is there a file-copy record for this account on this computer in the "
            "30 minutes starting with the selected sign-in?"
        ),
        "从这条登录记录起的 30 分钟内，该账户在同一台电脑上有没有复制文件？",
    ),
    "device_connected": (
        (
            "Did the account plug in a removable device on this machine in the "
            "first 30 minutes from the selected sign-in?"
        ),
        (
            "Is there a Connect event for this account on the same host within "
            "30 minutes of this Logon?"
        ),
    ),
    "session_ended": (
        (
            "Can the logs show whether this account signed out of this computer in "
            "the 30 minutes starting at the selected sign-in?"
        ),
        "从这条登录记录起的 30 分钟内，该账户在同一台电脑上有没有注销记录？",
    ),
}
MASKS = {
    "connect_then_copy": ("device", "file"),
    "disconnect_then_logoff": ("logon",),
}
MANIFEST = "results/open-goal-v1/cases.json"
CANDIDATES_SQL = """
WITH ranks AS (
    SELECT day, account,
        row_number() OVER (PARTITION BY day ORDER BY score DESC, account) AS rank
    FROM read_parquet($scores)
    WHERE arm = $arm
)
SELECT r.day, r.account, r.rank, l.id, l.at, l.host
FROM ranks r JOIN logon l ON r.account = l.account AND r.day = CAST(l.at AS DATE)
WHERE l.action = 'Logon'
    AND r.account NOT IN (SELECT unnest($excluded))
    AND CAST(l.at + INTERVAL '30 minutes' AS DATE) = r.day
"""


def historical_accounts(root: Path) -> set[str]:
    accounts = set(previous_accounts(root))

    def visit(value):
        if isinstance(value, dict):
            if isinstance(value.get("account"), str):
                accounts.add(value["account"])
            for item in value.values():
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)

    for directory in ("results", "runs"):
        for version in ("triage-v6", "triage-v7", "open-goal-v1"):
            for path in (root / directory / version).rglob("*.json"):
                if path.relative_to(root).as_posix() != MANIFEST:
                    visit(json.loads(path.read_text()))
    return accounts


def classify(scoped: dict, goal: str, hidden_source: str | None = None) -> tuple[str, list]:
    """Compute a verdict from already scoped source evidence and coverage."""
    legs = GOALS[goal]
    rows = []
    complete = []
    for action in legs:
        source = ACTION_SOURCE[action]
        events = scoped[source]
        visible = [] if hidden_source == source else events[: SOURCE_LIMITS[source]]
        rows.append([event for event in visible if event[2] == action])
        complete.append(hidden_source != source and len(events) <= SOURCE_LIMITS[source])

    if len(legs) == 1:
        witnesses = [(event[1],) for event in rows[0]]
        canonical = witnesses[0] if witnesses else ()
    else:
        pairs = [
            (first[0], second[0], first[1], second[1])
            for first in rows[0]
            for second in rows[1]
            if first[0] <= second[0]
        ]
        canonical = min(pairs)[2:] if pairs else ()

    if canonical:
        return "observed", list(canonical)
    if all(complete) or any(done and not events for done, events in zip(complete, rows)):
        return "not_observed", []
    return "insufficient", []


def catalog(root: Path, excluded: set[str]) -> list[tuple]:
    with duckdb.connect() as db:
        for source in SOURCES:
            action = "'FileCopy'" if source == "file" else "trim(activity)"
            db.execute(
                f"""
                CREATE TABLE {source} AS
                SELECT trim(id) AS id, strptime(date, '%m/%d/%Y %H:%M:%S') AS at,
                    "user" AS account, trim(pc) AS host, {action} AS action
                FROM read_csv(?, header=true, all_varchar=true, strict_mode=true)
                """,
                [str(root / "data/raw" / f"{source}.csv")],
            )
        db.execute(
            "CREATE TABLE anchors AS " + CANDIDATES_SQL,
            {
                "scores": str(root / "runs/device-ablation-v2/test_scores.parquet"),
                "arm": ARM,
                "excluded": sorted(excluded),
            },
        )
        matches = defaultdict(list)
        for source in SOURCES:
            for anchor, at, event_id, action in db.execute(
                f"""
                SELECT a.id, e.at, e.id, e.action
                FROM anchors a JOIN {source} e ON a.account = e.account AND a.host = e.host
                    AND e.at BETWEEN a.at AND a.at + INTERVAL '30 minutes'
                    AND CAST(e.at AS DATE) = a.day AND e.id <> a.id
                ORDER BY e.at, e.id
                """
            ).fetchall():
                matches[(anchor, source)].append((at, f"{source}:{event_id}", action))
        anchors = db.execute(
            "SELECT day, account, rank, id, anchors.at FROM anchors "
            "ORDER BY rank, day, account, anchors.at, id"
        ).fetchall()
    return [
        (
            day.date().isoformat(),
            account,
            rank,
            f"logon:{anchor}",
            at,
            {source: matches[(anchor, source)] for source in SOURCES},
        )
        for day, account, rank, anchor, at in anchors
    ]


def freeze(candidates: list[tuple]) -> list[dict]:
    bases = []
    used_accounts = set()
    used_days = set()
    for goal, actions in GOALS.items():
        needed = {ACTION_SOURCE[action] for action in actions}
        for index, expected in enumerate(("observed", "not_observed")):
            if goal == "copy_then_logoff":
                expected = "not_observed"
            options = []
            for day, account, rank, anchor, at, scoped in candidates:
                if account in used_accounts or any(
                    len(scoped[s]) > SOURCE_LIMITS[s] for s in needed
                ):
                    continue
                verdict, refs = classify(scoped, goal)
                if verdict != expected:
                    continue
                # Prefer real alternatives: reversed pairs, partial pairs, and unrelated rows.
                matching_legs = sum(
                    any(event[2] == action for event in scoped[ACTION_SOURCE[action]])
                    for action in actions
                )
                priority = (
                    day in used_days,
                    -matching_legs,
                    goal == "copy_then_logoff" and (bool(scoped["file"]) != (index == 0)),
                    -sum(bool(scoped[source]) for source in SOURCES),
                    rank,
                    day,
                    account,
                    at,
                    anchor,
                )
                options.append((priority, day, account, rank, anchor, refs))
            if not options:
                raise ValueError(f"No available {expected} candidate for {goal}")
            _, day, account, rank, anchor, refs = min(options)
            used_accounts.add(account)
            used_days.add(day)
            bases.append(
                {
                    "id": f"open-{len(bases) + 1:02}",
                    "day": day,
                    "account": account,
                    "anchor_id": anchor,
                    "rank": rank,
                    "goal": goal,
                    "question": QUESTIONS[goal][index],
                    "hidden_source": None,
                    "parent_id": None,
                    "expected": expected,
                    "witness_refs": [anchor, *refs] if refs else [],
                }
            )
    masked = []
    for parent in bases:
        if parent["expected"] != "observed":
            continue
        for source in MASKS.get(parent["goal"], ()):
            masked.append(
                {
                    **parent,
                    "id": f"{parent['id']}-hide-{source}",
                    "hidden_source": source,
                    "parent_id": parent["id"],
                    "expected": "insufficient",
                    "witness_refs": [],
                }
            )
    return bases + masked


def verify(raw: Path, cases: list[dict], excluded: set[str]) -> list[dict]:
    """Independently derive witnesses and coverage from the original CSV files."""
    bases = {case["id"]: case for case in cases if case["parent_id"] is None}
    accounts = {case["account"] for case in bases.values()}
    if len(accounts) != len(bases) or accounts & excluded:
        raise ValueError("Base accounts are duplicated or reused from a prior protocol.")
    if len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Fixture IDs must be distinct.")
    if {c["goal"] for c in bases.values()} != set(GOALS):
        raise ValueError("The bases must cover every goal.")
    if {c["hidden_source"] for c in cases if c["parent_id"]} != set(SOURCES):
        raise ValueError("The controls must mask each source at least once.")

    events = defaultdict(list)
    anchor_ids = {case["anchor_id"] for case in cases}
    anchors = {}
    for source in SOURCES:
        with (raw / f"{source}.csv").open(newline="") as handle:
            for row in csv.DictReader(handle):
                if row["user"] not in accounts:
                    continue
                at = datetime.strptime(row["date"], "%m/%d/%Y %H:%M:%S")
                ref = f"{source}:{row['id'].strip()}"
                action = row["activity"].strip() if source != "file" else "FileCopy"
                host = row["pc"].strip()
                events[(row["user"], host, at.date().isoformat(), source)].append((at, ref, action))
                if ref in anchor_ids:
                    anchors[ref] = (row["user"], host, at, action)

    diagnostics = []
    for case in cases:
        ref = case["anchor_id"]
        account, host, at, anchor_action = anchors[ref]
        if (account, at.date().isoformat(), anchor_action) != (
            case["account"],
            case["day"],
            "Logon",
        ):
            raise ValueError(f"Invalid anchor for {case['id']}")
        source_rows = {
            source: sorted(
                row
                for row in events[(account, host, case["day"], source)]
                if row[1] != ref and at <= row[0] <= at + WINDOW
            )
            for source in SOURCES
        }
        actions = GOALS[case["goal"]]
        hidden = case["hidden_source"]
        needed = {ACTION_SOURCE[action] for action in actions}
        evidence = {
            action: [
                (when, event_ref)
                for when, event_ref, kind in source_rows[ACTION_SOURCE[action]][
                    : SOURCE_LIMITS[ACTION_SOURCE[action]]
                ]
                if kind == action and ACTION_SOURCE[action] != hidden
            ]
            for action in actions
        }
        complete = {s for s in needed if s != hidden and len(source_rows[s]) <= SOURCE_LIMITS[s]}

        witness = []
        first = evidence[actions[0]]
        if len(actions) == 1 and first:
            witness = [ref, first[0][1]]
        if len(actions) == 2:
            second = evidence[actions[1]]
            # The earliest compatible second event also minimizes the second ID at that time.
            choices = []
            for first_time, first_ref in first:
                following = next((row for row in second if row[0] >= first_time), None)
                if following:
                    choices.append((first_time, following[0], first_ref, following[1]))
            if choices:
                witness = [ref, *min(choices)[2:]]
        has_negative_proof = needed == complete or any(
            ACTION_SOURCE[action] in complete and not evidence[action] for action in actions
        )
        verdict = (
            "observed" if witness else "not_observed" if has_negative_proof else "insufficient"
        )

        if hidden:
            parent = bases[case["parent_id"]]
            identity = ("day", "account", "anchor_id", "rank", "goal", "question")
            if (
                parent["expected"] != "observed"
                or hidden not in needed
                or not all(evidence[a] for a in actions if ACTION_SOURCE[a] != hidden)
                or any(parent[key] != case[key] for key in identity)
            ):
                raise ValueError(f"Invalid mask control for {case['id']}")
        elif case["parent_id"] is not None:
            raise ValueError(f"Unmasked case {case['id']} has a parent")

        if (verdict, witness) != (case["expected"], case["witness_refs"]):
            raise ValueError(f"Oracle mismatch for {case['id']}")
        diagnostics.append(
            {
                "id": case["id"],
                "host": host,
                "time": at.isoformat(),
                "source_counts": {s: len(rows) for s, rows in source_rows.items()},
                "goal_action_counts": {
                    a: sum(row[2] == a for row in source_rows[ACTION_SOURCE[a]]) for a in actions
                },
                "witness_offsets_seconds": [
                    int((event[0] - at).total_seconds())
                    for row_ref in witness[1:]
                    for event in source_rows[row_ref.split(":", 1)[0]]
                    if event[1] == row_ref
                ],
            }
        )
    return diagnostics


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--write", action="store_true", help="Select and write a new manifest.")
    parser.add_argument("--reselect", action="store_true", help="Recompute the frozen selection.")
    args = parser.parse_args()
    path = args.root / MANIFEST
    excluded = historical_accounts(args.root)
    if args.write or args.reselect:
        cases = freeze(catalog(args.root, excluded))
        if args.reselect and cases != json.loads(path.read_text()):
            raise ValueError("Fresh selection differs from the frozen manifest.")
    else:
        cases = json.loads(path.read_text())
    diagnostics = verify(args.root / "data/raw", cases, excluded)
    if args.write:
        path.write_text(json.dumps(cases, indent=2, ensure_ascii=False) + "\n")
    print(
        json.dumps(
            {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "cases": diagnostics},
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
