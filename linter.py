"""
linter.py — the wiki maintenance pass.

Web data rots. The linter finds two kinds of pages that need attention:

  stale entities  - real pages whose last_updated is older than a threshold,
                    so they should be re-scraped.
  stub entities   - placeholder pages created from [[WikiLinks]] that have never
                    actually been scraped.

The linter only *reports*; the decision to re-scrape is left to the caller (the
LLM via an MCP tool), keeping a human/agent in the loop.
"""

from datetime import datetime, timezone, timedelta

from db import get_conn
from event_log import log_event

DEFAULT_STALENESS_DAYS = 7


def lint_wiki(staleness_days: int = DEFAULT_STALENESS_DAYS) -> list[dict]:
    """Return real entities not updated within `staleness_days` days."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=staleness_days)).isoformat()
    conn = get_conn()
    rows = conn.execute(
        "SELECT title, entity_type, confidence, last_updated, file_path "
        "FROM entities WHERE last_updated < ? AND entity_type != 'stub' "
        "ORDER BY last_updated ASC",
        (cutoff,),
    ).fetchall()
    conn.close()
    stale = [dict(r) for r in rows]
    for s in stale:
        log_event("STALENESS_DETECTED", s["title"], last_updated=s["last_updated"])
    return stale


def lint_stubs() -> list[dict]:
    """Return placeholder entities that have never been scraped."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT title, entity_type, last_updated FROM entities WHERE entity_type = 'stub'"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
