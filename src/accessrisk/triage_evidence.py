"""Read bounded, label-free evidence for a fixed synthetic CERT account-day."""

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import duckdb

SOURCES = ("logon", "device", "file")
EVENT_LIMIT = 25


@dataclass(frozen=True, slots=True)
class EvidenceStore:
    """Scope evidence to one case and scan each requested source once."""

    raw_dir: Path
    day: str
    account: str
    _cache: dict = field(default_factory=dict, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if date.fromisoformat(self.day).isoformat() != self.day:
            raise ValueError("Expected a canonical case day in YYYY-MM-DD format.")
        if not self.account or self.account.strip() != self.account:
            raise ValueError("Expected a nonempty case account without surrounding whitespace.")
        object.__setattr__(self, "raw_dir", self.raw_dir.resolve())

    def query(self, source: str) -> dict:
        """Return source coverage, exact count when available and bounded event metadata."""
        if source not in SOURCES:
            raise ValueError("Unknown evidence source.")
        if source not in self._cache:
            self._cache[source] = self._load(source)
        return deepcopy(self._cache[source])

    def _load(self, source: str) -> dict:
        path = self.raw_dir / f"{source}.csv"
        unavailable = {"source": source, "coverage": "unavailable", "total": None, "events": []}
        # DuckDB accepts glob patterns. Reject such paths to keep each scan to a fixed file.
        if any(char in str(path) for char in "*?["):
            return unavailable
        action = "'FileCopy'" if source == "file" else "trim(activity)"
        try:
            if not path.is_file():
                return unavailable
            with duckdb.connect() as db:
                rows = db.execute(
                    f"""
                    WITH account_events AS (
                        SELECT trim(id) AS id,
                               try_strptime(date, '%m/%d/%Y %H:%M:%S') AS event_time,
                               trim(pc) AS host, {action} AS event_action
                        FROM read_csv(?, header=true, all_varchar=true, strict_mode=true)
                        WHERE "user" = ?
                    ), scoped AS MATERIALIZED (
                        SELECT id, event_time, host, event_action
                        FROM account_events
                        WHERE CAST(event_time AS DATE) = CAST(? AS DATE) OR event_time IS NULL
                    ), counts AS (
                        SELECT count(*) AS total, count(DISTINCT id) AS distinct_ids,
                               count(*) FILTER (
                                   WHERE event_time IS NULL OR coalesce(id, '') = ''
                                   OR coalesce(host, '') = '' OR coalesce(event_action, '') = ''
                               ) AS invalid_count
                        FROM scoped
                    ), sampled_events AS (
                        SELECT * FROM scoped ORDER BY event_time, id LIMIT ?
                    )
                    SELECT total, distinct_ids, invalid_count, id, event_time, host, event_action
                    FROM counts LEFT JOIN sampled_events ON true
                    ORDER BY event_time, id
                    """,
                    [str(path), self.account, self.day, EVENT_LIMIT],
                ).fetchall()
        except (duckdb.Error, OSError):
            return unavailable

        total, distinct_ids, invalid_count, *_ = rows[0]
        if invalid_count or distinct_ids != total:
            return unavailable
        return {
            "source": source,
            "coverage": "truncated" if total > EVENT_LIMIT else "complete",
            "total": total,
            "events": [
                {"id": f"{source}:{event_id}", "time": at.isoformat(), "host": host, "action": kind}
                for _, _, _, event_id, at, host, kind in rows
                if event_id is not None
            ],
        }
