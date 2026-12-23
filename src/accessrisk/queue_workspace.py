"""Expose the observed v2 candidate queue and its supported anchor questions."""

from datetime import date
from pathlib import Path

import duckdb

from .chain_contract import TASKS
from .device_review import ARM, review
from .score_context import CONTEXT_PATH, TOP_K, read_day_context

LIMIT = TOP_K
ACTIONS = {"Logon": "登录", "Connect": "连接设备", "FileCopy": "复制文件"}


class QueueUnavailable(Exception):
    """The required local queue artifacts cannot be read."""


class QueueSelectionError(ValueError):
    """The requested day, position, or option does not exist."""


def validate_day(value: object) -> str:
    message = "Use a queue day in YYYY-MM-DD format."
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(message) from exc
    if parsed.isoformat() != value:
        raise ValueError(message)
    return parsed.isoformat()


def _options(refs: dict) -> list[dict]:
    options = []
    for task, (source, anchor_action, _, followup_action) in TASKS.items():
        event = "connect" if source == "device" else source
        seen = set()
        for position, position_label in (("first", "首次"), ("last", "末次")):
            event_id = refs.get(f"{event}_{position}_id")
            if not event_id or event_id in seen:
                continue
            seen.add(event_id)
            options.append(
                {
                    "id": f"{task}:{position}",
                    "task": task,
                    "question": (
                        f"该账号当日{position_label}{ACTIONS[anchor_action]}后 30 分钟内，"
                        f"同一主机是否出现{ACTIONS[followup_action]}事件？"
                    ),
                    "anchor_id": f"{source}:{event_id}",
                }
            )
    return options


class QueueWorkspace:
    def __init__(self, root: Path):
        self.scores = root / "runs/device-ablation-v2/test_scores.parquet"
        self.staged = root / "data/staged_device"
        self.score_context = root / CONTEXT_PATH

    def days(self) -> dict:
        try:
            with duckdb.connect() as db:
                rows = db.execute(
                    """
                    SELECT CAST(day AS DATE) AS observed_day, count(*) FROM read_parquet(?)
                    WHERE arm = ? GROUP BY observed_day ORDER BY observed_day
                    """,
                    [str(self.scores), ARM],
                ).fetchall()
        except (duckdb.Error, OSError) as exc:
            raise QueueUnavailable from exc
        return {
            "days": [{"day": day.isoformat(), "total": total} for day, total in rows],
            "limit": LIMIT,
        }

    def queue(self, day: str) -> dict:
        validate_day(day)
        total = next((row["total"] for row in self.days()["days"] if row["day"] == day), None)
        if total is None:
            raise QueueSelectionError("No observed candidates for this queue day.")
        try:
            rows = review(self.scores, self.staged, day, LIMIT)
        except (duckdb.Error, OSError, ValueError) as exc:
            raise QueueUnavailable from exc
        contexts = read_day_context(
            self.score_context, self.scores, self.staged / "user_day.parquet", day, rows
        )
        return {
            "day": day,
            "total": total,
            "limit": LIMIT,
            "cases": [
                {
                    "day": case["day"],
                    "account": case["account"],
                    "queue_position": case["queue_position"],
                    "score": case["score"],
                    "signals": case["signals"],
                    "options": _options(case["representative_event_ids"]),
                    **(
                        {
                            "score_context": contexts[case["account"]],
                            "representative_event_ids": case["representative_event_ids"],
                        }
                        if contexts
                        else {}
                    ),
                }
                for case in rows
            ],
        }

    def fixture(self, day: str, rank: int, option_id: str) -> dict:
        if type(rank) is not int or not 1 <= rank <= LIMIT:
            raise QueueSelectionError(f"Choose a queue position between 1 and {LIMIT}.")
        cases = self.queue(day)["cases"]
        if rank > len(cases):
            raise QueueSelectionError("No case at this queue position.")
        case = cases[rank - 1]
        option = next((item for item in case["options"] if item["id"] == option_id), None)
        if option is None:
            raise QueueSelectionError("Choose an available option for this queue position.")
        return {
            "id": f"queue:{day}:{rank}:{option_id}",
            "day": case["day"],
            "account": case["account"],
            "task": option["task"],
            "anchor_id": option["anchor_id"],
            "question": option["question"],
            "hidden_source": None,
        }
