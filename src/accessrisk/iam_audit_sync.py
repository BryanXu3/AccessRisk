"""Pull a bounded Keycloak audit window into a durable local ledger."""

import argparse
import json
import os
import time
from pathlib import Path

from .iam_audit_store import DEFAULT_STATE, AuditStoreError, IamAuditStore
from .keycloak_audit import fetch_admin_events
from .pilot_store import validate_baseline

SETTLE_MS = 2_000
TOKEN_ENV = "ACCESSRISK_KEYCLOAK_AUDIT_TOKEN"


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def sync_window(
    store: IamAuditStore,
    config: dict,
    token: str,
    *,
    cutoff_ms: int,
    page_size: int = 100,
) -> bool:
    """Return False when the checkpoint is already caught up with the cutoff."""
    baseline = config["baseline"]
    validate_baseline(baseline["tenant"], baseline)
    store.initialize(config["realm"], config["realm_id"], config["source"], config["start_ms"])
    window = store.begin(cutoff_ms, now_ms())
    if window is None:
        return False
    serial, start, end = window
    try:
        rows = fetch_admin_events(
            config["base_url"],
            config["realm"],
            token,
            start,
            end,
            page_size=page_size,
        )
        store.apply(window, rows, baseline)
    except (AuditStoreError, ValueError):
        store.fail(serial)
        raise
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True, help="Audit config with no secrets")
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--page-size", type=int, default=100)
    args = parser.parse_args()
    token = os.environ.get(TOKEN_ENV)
    if not token:
        parser.error(f"Supply a short-lived audit token in {TOKEN_ENV}.")
    try:
        config = json.loads(args.config.read_bytes())
        store = IamAuditStore(args.state)
        sync_window(store, config, token, cutoff_ms=now_ms() - SETTLE_MS, page_size=args.page_size)
        print(json.dumps(store.snapshot(), ensure_ascii=False, indent=2))
    except (KeyError, TypeError, ValueError, OSError, AuditStoreError) as exc:
        parser.exit(2, f"Audit sync could not advance: {exc}\n")


if __name__ == "__main__":
    main()
