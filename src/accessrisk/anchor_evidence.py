"""Read exact anchors and bounded follow-up metadata for a synthetic CERT account-day."""

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

import duckdb

from accessrisk.triage_evidence import EVENT_LIMIT, SOURCES


@dataclass(frozen=True, slots=True)
class AnchorStore:
    raw_dir: Path
    day: str
    account: str
    row_limit: int = field(default=EVENT_LIMIT, kw_only=True)
    _anchors: dict = field(default_factory=dict, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if date.fromisoformat(self.day).isoformat() != self.day:
            raise ValueError("Expected a canonical case day in YYYY-MM-DD format.")
        if not self.account or self.account.strip() != self.account:
            raise ValueError("Expected a nonempty case account without surrounding whitespace.")
        if type(self.row_limit) is not int or not 1 <= self.row_limit <= EVENT_LIMIT:
            raise ValueError(f"Expected a row limit between 1 and {EVENT_LIMIT}.")
        object.__setattr__(self, "raw_dir", self.raw_dir.resolve())

    def anchor(self, source: str, event_id: str) -> dict | None:
        """Resolve one exact stable ID within the configured account and day."""
        receipt = self.anchor_observation(source, event_id)
        return receipt["events"][0] if receipt["total"] == 1 else None

    def anchor_observation(self, source: str, event_id: str) -> dict:
        """Resolve the exact anchor, preserving missing-row and unavailable-source evidence."""
        if source not in SOURCES:
            raise ValueError("Unknown evidence source.")
        prefix, separator, original_id = event_id.partition(":")
        if prefix != source or not separator or not original_id:
            return _unavailable(source)
        if event_id not in self._anchors:
            self._anchors[event_id] = self._read(source, "id = ?", [original_id], 1)
        return deepcopy(self._anchors[event_id])

    def followup(self, source: str, anchor: dict, host: str, *, unavailable: bool = False) -> dict:
        """Read events on the anchor host from the anchor time through 30 minutes."""
        if source not in SOURCES:
            raise ValueError("Unknown evidence source.")
        if unavailable or not host or host != anchor.get("host"):
            return _unavailable(source)
        event_id = anchor.get("id")
        if not isinstance(event_id, str):
            return _unavailable(source)
        receipt = self._anchors.get(event_id)
        if not receipt or receipt["total"] != 1 or receipt["events"] != [anchor]:
            return _unavailable(source)
        start = datetime.fromisoformat(anchor["time"])
        return self._read(
            source,
            "host = ? AND event_time BETWEEN ? AND (? + INTERVAL '30 minutes')",
            [host, start, start],
            self.row_limit,
        )

    def _read(self, source: str, predicate: str, parameters: list, limit: int) -> dict:
        path = self.raw_dir / f"{source}.csv"
        if any(char in str(path) for char in "*?["):
            return _unavailable(source)
        action = "'FileCopy'" if source == "file" else "trim(activity)"
        try:
            if path.is_symlink() or not path.is_file():
                return _unavailable(source)
            with duckdb.connect() as db:
                rows = db.execute(
                    f"""
                    WITH account_events AS (
                        SELECT trim(id) AS id,
                               try_strptime(date, '%m/%d/%Y %H:%M:%S') AS event_time,
                               trim(pc) AS host, {action} AS event_action
                        FROM read_csv(?, header=true, all_varchar=true, strict_mode=true)
                        WHERE "user" = ?
                    ), account_day AS MATERIALIZED (
                        SELECT id, event_time, host, event_action
                        FROM account_events
                        WHERE CAST(event_time AS DATE) = CAST(? AS DATE) OR event_time IS NULL
                    ), validation AS (
                        SELECT count(*) = count(DISTINCT id) AND count(*) FILTER (
                            WHERE event_time IS NULL OR coalesce(id, '') = ''
                            OR coalesce(host, '') = '' OR coalesce(event_action, '') = ''
                        ) = 0 AS valid
                        FROM account_day
                    ), scoped AS MATERIALIZED (
                        SELECT * FROM account_day WHERE {predicate}
                    ), counts AS (
                        SELECT count(*) AS total FROM scoped
                    ), sampled AS (
                        SELECT * FROM scoped ORDER BY event_time, id LIMIT ?
                    )
                    SELECT valid, total, id, event_time, host, event_action
                    FROM validation CROSS JOIN counts LEFT JOIN sampled ON true
                    ORDER BY event_time, id
                    """,
                    [str(path), self.account, self.day, *parameters, limit],
                ).fetchall()
        except (duckdb.Error, OSError):
            return _unavailable(source)

        valid, total, *_ = rows[0]
        if not valid:
            return _unavailable(source)
        return {
            "source": source,
            "coverage": "truncated" if total > limit else "complete",
            "total": total,
            "events": [
                {"id": f"{source}:{event_id}", "time": at.isoformat(), "host": host, "action": kind}
                for _, _, event_id, at, host, kind in rows
                if event_id is not None
            ],
        }


def _unavailable(source: str) -> dict:
    return {"source": source, "coverage": "unavailable", "total": None, "events": []}
