"""
event_log.py — the append-only audit trail.

Every meaningful operation (page saved, staleness detected, entity updated) is
appended as one JSON line to a per-day log file in logs/. JSONL (one JSON object
per line) is trivial to append to and easy to grep or replay later.

This is the "event-sourced knowledge" idea: we keep the history of what happened,
not just the current state.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

LOGS_DIR = Path(__file__).parent / "logs"
LOGS_DIR.mkdir(exist_ok=True)


def log_event(event_type: str, entity_title: str, **extra) -> None:
    """Append one event to today's JSONL log file."""
    now = datetime.now(timezone.utc)
    daily_log = LOGS_DIR / f"{now.strftime('%Y-%m-%d')}.jsonl"
    event = {
        "event_type": event_type,
        "entity_title": entity_title,
        "timestamp": now.isoformat(),
        **extra,
    }
    with daily_log.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")
