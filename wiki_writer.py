"""
wiki_writer.py — the knowledge compiler.

Takes an ExtractedFacts object and writes/updates a Markdown wiki page with YAML
frontmatter and [[WikiLinks]], then mirrors the same data into SQLite. It also
auto-creates stub pages for any linked entity we have not scraped yet, so the
Obsidian graph stays fully connected.

This is where raw web data finally becomes durable, interlinked knowledge.
"""

import re
from datetime import datetime, timezone
from pathlib import Path

import yaml

from schemas import ExtractedFacts
from db import init_db, upsert_entity, insert_facts, insert_links

WIKI_DIR = Path(__file__).parent / "wiki"
WIKI_DIR.mkdir(exist_ok=True)

init_db()  # make sure tables exist the first time this module is imported


def safe_filename(title: str) -> str:
    """Turn an entity title into a filesystem-safe .md filename."""
    return re.sub(r"[^\w\-]+", "_", title).strip("_") + ".md"


def _write_stub(name: str, now: str) -> None:
    """Create a placeholder page for a linked-but-unscraped entity."""
    stub_path = WIKI_DIR / safe_filename(name)
    if stub_path.exists():
        return
    fm = {
        "title": name,
        "entity_type": "stub",
        "confidence": 0.0,
        "scraped_at": now,
        "last_updated": now,
    }
    stub_path.write_text(
        f"---\n{yaml.dump(fm, allow_unicode=True)}---\n\n_Stub — linked but not yet scraped._\n",
        encoding="utf-8",
    )


def write_wiki_page(extracted: ExtractedFacts, source_url: str, provenance_hash: str) -> str:
    """
    Write (or overwrite) the Markdown page for an entity and sync SQLite.

    Returns the absolute path of the page written.
    """
    now = datetime.now(timezone.utc).isoformat()
    file_path = WIKI_DIR / safe_filename(extracted.title)

    frontmatter = {
        "title": extracted.title,
        "entity_type": extracted.entity_type,
        "source_url": [source_url],
        "scraped_at": now,
        "last_updated": now,
        "provenance_hash": provenance_hash,
        "confidence": extracted.confidence,
    }

    # Build the human-readable body.
    lines = [f"## Summary\n\n{extracted.summary}\n"]
    if extracted.facts:
        lines.append("## Facts\n")
        for predicate, value in extracted.facts.items():
            lines.append(f"- **{predicate}**: {value}")
        lines.append("")
    if extracted.related_entities:
        lines.append("## Related Entities\n")
        for name in extracted.related_entities:
            lines.append(f"- [[{name}]]")
        lines.append("")
    lines.append("## Sources\n")
    lines.append(f"- [{source_url}]({source_url}) - provenance `{provenance_hash[:16]}`")

    body = "\n".join(lines)
    content = f"---\n{yaml.dump(frontmatter, allow_unicode=True, default_flow_style=False)}---\n\n{body}\n"
    file_path.write_text(content, encoding="utf-8")

    # Mirror into SQLite.
    entity_id = upsert_entity(
        extracted.title, extracted.entity_type, extracted.confidence, str(file_path)
    )
    insert_facts(entity_id, extracted.facts, f"raw/{provenance_hash[:16]}.json")
    insert_links(entity_id, extracted.related_entities)

    # Keep the graph connected with stubs.
    for name in extracted.related_entities:
        _write_stub(name, now)

    return str(file_path)
