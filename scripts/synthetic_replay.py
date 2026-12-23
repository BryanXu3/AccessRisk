"""Exercise the day-close ranker and two-source evidence checks using only generated events."""

import csv
import json
from datetime import datetime, timedelta
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

import duckdb

from accessrisk.anchor_evidence import AnchorStore
from accessrisk.anchor_investigation import investigate_anchor
from accessrisk.dataset import CHANNELS, build_events, create_daily_tables
from accessrisk.experiment import ARMS, replay

SEED = 146
FIRST = datetime(2025, 1, 1, 9)
DAYS = 40
ACCOUNTS = 64
# An annotated, low-volume copy is intentionally hard to retrieve by count alone.
EVENTS = {(29, 4): 16, (34, 3): 19, (35, 3): 21, (37, 6): 1, (38, 8): 11}


def simulate(folder: Path) -> None:
    rng = Random(SEED)
    labels = []
    with (
        (folder / "logon.csv").open("w", newline="") as login_file,
        (folder / "file.csv").open("w", newline="") as copy_file,
    ):
        logons, copies = csv.writer(login_file), csv.writer(copy_file)
        logons.writerow(("id", "date", "user", "pc", "activity"))
        copies.writerow(("id", "date", "user", "pc"))
        for day in range(DAYS):
            start = FIRST + timedelta(days=day)
            for number in range(ACCOUNTS):
                account = f"sim-{number:02}"
                key = f"{day}-{number}"
                host = f"desk-{number:02}"
                for login in range(1 + rng.randrange(4)):
                    at = start + timedelta(hours=login)
                    logons.writerow(
                        (
                            f"l-{key}-{login}",
                            at.strftime("%m/%d/%Y %H:%M:%S"),
                            account,
                            host,
                            "Logon",
                        )
                    )
                count = EVENTS.get((day, number), rng.randrange(2 + number % 6))
                for index in range(count):
                    at = start + timedelta(minutes=8 + index)
                    copies.writerow(
                        (f"f-{key}-{index}", at.strftime("%m/%d/%Y %H:%M:%S"), account, host)
                    )
                if (day, number) in EVENTS:
                    labels.append(("file", f"f-{key}-0", account, account, "simulated"))
    with duckdb.connect() as db:
        build_events(db, folder)
        create_daily_tables(db, labels, CHANNELS)
        db.sql("SELECT * FROM user_day ORDER BY day, account").write_parquet(
            str(folder / "days.parquet")
        )
        db.sql(
            "SELECT day, account, account AS incident_id FROM evaluation ORDER BY day, account"
        ).write_parquet(str(folder / "labels.parquet"))


def evidence(folder: Path, login: int, hidden: bool) -> dict:
    fixture = {
        "id": "simulated-read",
        "task": "logon_then_copy",
        "day": (FIRST + timedelta(days=35)).date().isoformat(),
        "account": "sim-03",
        "anchor_id": f"logon:l-35-3-{login}",
        "hidden_source": "file" if hidden else None,
    }
    store = AnchorStore(folder, fixture["day"], fixture["account"])
    result = investigate_anchor(fixture, store, "rule")
    return {"reads": result["query_count"], **result["decision"]}


def run() -> dict:
    with TemporaryDirectory(prefix="simulated-access-") as tmp:
        folder = Path(tmp)
        simulate(folder)
        report = replay(folder / "days.parquet", folder / "scores", SEED, folder / "labels.parquet")
        return {
            "source": "generated",
            "seed": SEED,
            "account_days": {p: row["rows"] for p, row in report["partitions"].items()},
            "test_top_5_per_day": {arm: report["test"][arm]["daily_budget"][0] for arm in ARMS},
            "logon_then_copy": {
                "first_login": evidence(folder, 0, False),
                "later_login": evidence(folder, 1, False),
                "source_missing": evidence(folder, 0, True),
            },
        }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
