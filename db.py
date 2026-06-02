"""
db.py — the structured index that lives alongside the Markdown wiki.

Markdown files are great for humans and Obsidian; SQLite is great for queries
like "which entities are stale?" or "find contradictions". We keep both in sync:
every wiki page also has rows here.

Tables:
  entities       one row per wiki page (title, type, confidence, last_updated)
  facts          predicate/value rows, each pointing back to its raw/ source
  links          [[WikiLink]] edges: source entity -> target title
  contradictions detected conflicts between facts

No server needed — SQLite is a single file at indexes/knowledge.db.
"""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).parent / "indexes" / "knowledge.db"
DB_PATH.parent.mkdir(exist_ok=True)


def get_conn() -> sqlite3.Connection:
    """Open a connection with row access by name and WAL for safe concurrency."""
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    """Create all tables if they do not exist. Safe to call on every startup."""
    conn = get_conn()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS entities (
            id INTEGER PRIMARY KEY,
            title TEXT UNIQUE NOT NULL,
            entity_type TEXT,
            confidence REAL DEFAULT 0.5,
            last_updated TEXT,
            file_path TEXT
        );
        CREATE TABLE IF NOT EXISTS facts (
            id INTEGER PRIMARY KEY,
            entity_id INTEGER REFERENCES entities(id),
            predicate TEXT NOT NULL,
            value TEXT NOT NULL,
            provenance_file TEXT,
            scraped_at TEXT
        );
        CREATE TABLE IF NOT EXISTS links (
            id INTEGER PRIMARY KEY,
            source_id INTEGER REFERENCES entities(id),
            target_title TEXT NOT NULL,
            UNIQUE(source_id, target_title)
        );
        CREATE TABLE IF NOT EXISTS contradictions (
            id INTEGER PRIMARY KEY,
            entity_title TEXT,
            predicate TEXT,
            value_a TEXT,
            source_a TEXT,
            value_b TEXT,
            source_b TEXT,
            detected_at TEXT,
            resolved INTEGER DEFAULT 0,
            UNIQUE(entity_title, predicate, value_a, value_b)
        );
        """
    )
    conn.commit()
    conn.close()


def upsert_entity(title: str, entity_type: str, confidence: float, file_path: str) -> int:
    """Insert or update an entity row by title. Returns its id."""
    conn = get_conn()
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "INSERT INTO entities(title,entity_type,confidence,last_updated,file_path) "
        "VALUES(?,?,?,?,?) "
        "ON CONFLICT(title) DO UPDATE SET entity_type=excluded.entity_type, "
        "confidence=excluded.confidence, last_updated=excluded.last_updated, "
        "file_path=excluded.file_path",
        (title, entity_type, confidence, now, file_path),
    )
    row = conn.execute("SELECT id FROM entities WHERE title=?", (title,)).fetchone()
    conn.commit()
    entity_id = row["id"]
    conn.close()
    return entity_id


def insert_facts(entity_id: int, facts: dict, provenance_file: str) -> None:
    """Append fact rows for an entity, each tagged with its raw/ source file."""
    conn = get_conn()
    now = datetime.now(timezone.utc).isoformat()
    for predicate, value in facts.items():
        conn.execute(
            "INSERT INTO facts(entity_id,predicate,value,provenance_file,scraped_at) "
            "VALUES(?,?,?,?,?)",
            (entity_id, predicate, str(value), provenance_file, now),
        )
    conn.commit()
    conn.close()


def insert_links(source_id: int, target_titles: list[str]) -> None:
    """Record [[WikiLink]] edges from one entity to others (deduped)."""
    conn = get_conn()
    for title in target_titles:
        conn.execute(
            "INSERT OR IGNORE INTO links(source_id,target_title) VALUES(?,?)",
            (source_id, title),
        )
    conn.commit()
    conn.close()
