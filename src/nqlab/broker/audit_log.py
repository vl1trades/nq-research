"""Structured audit log for Phase 5: every order, fill, and safety
decision gets a line, for later review -- per the original plan's "Log
every order, fill, and system decision." JSONL (one JSON object per
line) so it's trivially appendable, greppable, and loadable into
Polars/DuckDB later without a schema migration.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parents[3] / "logs" / "trading"


def _log_path_for_today() -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return LOG_DIR / f"{date_str}.jsonl"


def log_event(event_type: str, **fields) -> None:
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event_type,
        **fields,
    }
    with open(_log_path_for_today(), "a", encoding="utf-8") as f:
        f.write(json.dumps(record, default=str) + "\n")


def read_events(date_str: str) -> list[dict]:
    path = LOG_DIR / f"{date_str}.jsonl"
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]
