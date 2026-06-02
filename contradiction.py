"""
contradiction.py — the truth-keeper.

Web data is messy: two sources may disagree on the same fact. This module finds
those conflicts with a single SQL self-join on the facts table — whenever two
fact rows share the same entity and predicate but have different values, that is
a contradiction. Each one is recorded in SQLite and written to contradictions/
as a Markdown report for human review.
"""

from datetime import datetime, timezone
from pathlib import Path

from db import get_conn

CONTRADICTIONS_DIR = Path(__file__).parent / "contradictions"
CONTRADICTIONS_DIR.mkdir(exist_ok=True)


def detect_contradictions() -> list[dict]:
    """
    Find every (entity, predicate) with conflicting values across sources.

    Records each in the contradictions table and writes a Markdown report.
    Returns the list of contradictions found.
    """
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT e.title AS title, a.predicate AS predicate,
               a.value AS value_a, a.provenance_file AS src_a,
               b.value AS value_b, b.provenance_file AS src_b
        FROM facts a
        JOIN facts b
          ON a.entity_id = b.entity_id
         AND a.predicate = b.predicate
         AND a.value != b.value
         AND a.id < b.id
        JOIN entities e ON e.id = a.entity_id
        """
    ).fetchall()

    now = datetime.now(timezone.utc).isoformat()
    found: list[dict] = []
    for row in rows:
        d = dict(row)
        report = CONTRADICTIONS_DIR / f"{d['title'].replace(' ', '_')}_{d['predicate']}.md"
        report.write_text(
            f"# Contradiction: {d['title']} — {d['predicate']}\n\n"
            f"> [!WARNING] Data Contradiction\n"
            f"> - **Value A**: {d['value_a']}  (source: `{d['src_a']}`)\n"
            f"> - **Value B**: {d['value_b']}  (source: `{d['src_b']}`)\n\n"
            f"**Resolution**: PENDING\n\nDetected at: {now}\n",
            encoding="utf-8",
        )
        conn.execute(
            "INSERT OR IGNORE INTO contradictions"
            "(entity_title,predicate,value_a,source_a,value_b,source_b,detected_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (d["title"], d["predicate"], d["value_a"], d["src_a"], d["value_b"], d["src_b"], now),
        )
        found.append(d)

    conn.commit()
    conn.close()
    return found
