"""Rolling IAM-UEBA cohorts. Read the published file locally and emit aggregates only."""

import argparse
import csv
import hashlib
import json
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT = ROOT / "web/transition-activity.js"
PIN = "946d31b5398f9e48d217614c012e97205c3924def62cf93d82a69796c2162576"
HEADER = "event_id timestamp event_source actor session action action_target action_data os_family os_variant os_version browser_family browser_version is_mobile geo_ip geo_country geo_city"
WINDOWS, HORIZON, HISTORY = 12, 30, 180
THRESHOLDS = (30, 60, 90, 180)
BUCKETS = ("seen_recently", "idle", "no_history")


@dataclass
class History:
    created: list[int] = field(default_factory=list)
    grants: list[int] = field(default_factory=list)
    logins: list[int] = field(default_factory=list)
    deleted: list[int] = field(default_factory=list)


def read(path):
    digest = hashlib.sha256()

    def lines(f):
        for line in f:
            digest.update(line)
            yield line.decode("utf-8")

    users = defaultdict(History)
    first, last, rows = 10**10, 0, 0
    with path.open("rb") as stream:
        reader = csv.reader(lines(stream), strict=True)
        if next(reader) != HEADER.split():
            raise ValueError("Unexpected IAM-UEBA header")
        for rows, record in enumerate(reader, 1):
            if len(record) != 17:
                raise ValueError("Unexpected row width")
            d = date.fromisoformat(record[1][:10]).toordinal()
            first, last = min(first, d), max(last, d)
            source, actor, action, target = record[2], record[3], record[5], record[6]
            if action == "log_in" and source == "login_portal":
                users[actor].logins.append(d)
            elif action == "delete_user":
                users[target].deleted.append(d)
            elif action == "create_user":
                users[target].created.append(d)
            elif action == "assign_role":
                users[target].grants.append(d)
    if rows != 2_184_272 or digest.hexdigest() != PIN or last - first < HISTORY + WINDOWS * HORIZON:
        raise ValueError("Wrong deposit or incomplete interval")
    for user in users.values():
        for events in (user.logins, user.deleted, user.created, user.grants):
            events.sort()
    return users, last


def observation(user, cut):
    """Use only history strictly before cut to select and classify accounts."""
    if (
        bisect_left(user.created, cut) != 1
        or user.created[0] > cut - HISTORY
        or not user.grants
        or user.grants[0] > cut - HISTORY
        or user.grants[0] < user.created[0]
        or bisect_left(user.deleted, cut)
    ):
        return None
    position = bisect_left(user.logins, cut)
    if position and user.logins[0] < user.created[0]:
        return None
    age = cut - user.logins[position - 1] if position else None
    future = position < len(user.logins) and user.logins[position] < cut + HORIZON
    return age, future


def bucket(age, days):
    # A login on cutoff - days falls in [cutoff - days, cutoff).
    return "no_history" if age is None else "idle" if age > days else "seen_recently"


def summarize(users, last):
    # A day with at least one portal event cannot prove full instrumentation.
    daily = defaultdict(int)
    for history in users.values():
        for d in history.logins:
            if last - WINDOWS * HORIZON <= d < last:
                daily[d] += 1
    traffic = []
    for shift in range(WINDOWS, 0, -1):
        begin = last - shift * HORIZON
        values = [daily[d] for d in range(begin, begin + HORIZON)]
        traffic.append([sum(values), sum(v > 0 for v in values)])
    series = {}
    pooled = {}
    for days in THRESHOLDS:
        records = []
        totals = {b: [0, 0] for b in BUCKETS}
        unique = {b: (set(), set()) for b in BUCKETS}
        for shift in range(WINDOWS, 0, -1):
            cut = last - shift * HORIZON
            counts = {b: [0, 0] for b in BUCKETS}
            for uid, u in users.items():
                result = observation(u, cut)
                if result is None:
                    continue
                age, returned = result
                key = bucket(age, days)
                counts[key][0] += 1
                totals[key][0] += 1
                unique[key][0].add(uid)
                if returned:
                    counts[key][1] += 1
                    totals[key][1] += 1
                    unique[key][1].add(uid)
            records.append(counts)
        series[str(days)] = records
        pooled[str(days)] = {
            name: {
                "observations": n,
                "returns": r,
                "accounts": len(unique[name][0]),
                "returning_accounts": len(unique[name][1]),
            }
            for name, (n, r) in totals.items()
        }
    return {
        "schema": "activity-review/1",
        "history": HISTORY,
        "horizon": HORIZON,
        "rows": 2184272,
        "sha256": PIN,
        "series": series,
        "pooled": pooled,
        "traffic": traffic,
    }


def encode(report):
    return (
        "window.TRANSITION_ACTIVITY = "
        + json.dumps(report, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
        + ";\n"
    )


def validate(report):
    if report.keys() != {
        "schema",
        "history",
        "horizon",
        "rows",
        "sha256",
        "series",
        "pooled",
        "traffic",
    } or (
        report["schema"],
        report["history"],
        report["horizon"],
        report["rows"],
        report["sha256"],
    ) != ("activity-review/1", HISTORY, HORIZON, 2184272, PIN):
        raise ValueError("Unexpected report")
    if len(report["traffic"]) != WINDOWS or not all(
        type(n) is int
        and type(days) is int
        and 0 <= days <= HORIZON
        and sum(v[1] for v in report["series"]["90"][i].values()) <= n
        and days <= n
        for i, (n, days) in enumerate(report["traffic"])
    ):
        raise ValueError("Invalid portal volume")
    keys = {str(d) for d in THRESHOLDS}
    if set(report["series"]) != keys or set(report["pooled"]) != keys:
        raise ValueError("Threshold coverage")
    for d in keys:
        data = report["series"][d]
        pool = report["pooled"][d]
        if len(data) != WINDOWS or set(pool) != set(BUCKETS):
            raise ValueError("Cohort coverage")
        for window in data:
            if set(window) != set(BUCKETS) or not all(
                type(pair) is list
                and len(pair) == 2
                and all(type(x) is int for x in pair)
                and 0 <= pair[1] <= pair[0]
                for pair in window.values()
            ):
                raise ValueError("Invalid return count")
        for name in BUCKETS:
            stats = pool[name]
            if set(stats) != {"observations", "returns", "accounts", "returning_accounts"} or any(
                type(value) is not int for value in stats.values()
            ):
                raise ValueError("Invalid aggregate")
            for i, metric in enumerate(("observations", "returns")):
                summed = sum(day[name][i] for day in data)
                unique = stats[("accounts", "returning_accounts")[i]]
                if (
                    stats[metric] != summed
                    or not max(day[name][i] for day in data) <= unique <= summed
                    or unique > stats["accounts"]
                ):
                    raise ValueError("Inconsistent aggregate")
    for w in range(WINDOWS):
        series = [report["series"][str(d)][w] for d in THRESHOLDS]
        for a, b in pairwise(series):
            for j in (0, 1):
                if (
                    a["no_history"] != b["no_history"]
                    or a["idle"][j] < b["idle"][j]
                    or sum(p[j] for p in a.values()) != sum(p[j] for p in b.values())
                ):
                    raise ValueError("Inconsistent nested cohorts")


def saved():
    text = ARTIFACT.read_text()
    report = json.loads(text.removeprefix("window.TRANSITION_ACTIVITY = ").removesuffix(";\n"))
    validate(report)
    if encode(report) != text:
        raise ValueError("Noncanonical snapshot")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Local IAM-UEBA v1 events.csv")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--print", action="store_true")
    args = parser.parse_args()
    if args.source:
        report = summarize(*read(args.source))
        validate(report)
        if args.check and report != saved():
            raise ValueError("Event replay differs")
    else:
        report = saved()
    if args.print:
        print(encode(report), end="")
    else:
        print(
            "IAM-UEBA", "raw replay" if args.source else "saved arithmetic", report["pooled"]["90"]
        )


if __name__ == "__main__":
    main()
