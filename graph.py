"""
graph.py — querying the knowledge graph.

Two read operations over the SQLite index:

  search(query)             - find entities whose title or type matches a term.
  traverse_graph(start, n)  - breadth-first walk from one entity, following
                              [[WikiLink]] edges up to n hops. This is how you
                              answer questions that span several related entities
                              ("what connects Anthropic to OpenAI?").
"""

from db import get_conn


def search(query: str, limit: int = 10) -> list[dict]:
    """Substring search over entity titles and types."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT title, entity_type, confidence FROM entities "
        "WHERE title LIKE ? OR entity_type LIKE ? LIMIT ?",
        (f"%{query}%", f"%{query}%", limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def traverse_graph(start_title: str, max_depth: int = 2) -> dict:
    """
    Breadth-first traversal from `start_title`, following links up to max_depth.

    Returns {title: {entity_type, facts, links_to}} for every visited entity.
    Entities that are only referenced (never scraped) appear with type 'unknown'.
    """
    conn = get_conn()
    visited: dict[str, dict] = {}
    queue: list[tuple[str, int]] = [(start_title, 0)]
    seen: set[str] = set()

    while queue:
        title, depth = queue.pop(0)
        if title in seen or depth > max_depth:
            continue
        seen.add(title)

        row = conn.execute(
            "SELECT id, entity_type FROM entities WHERE title=?", (title,)
        ).fetchone()
        if row is None:
            visited[title] = {"entity_type": "unknown", "facts": {}, "links_to": []}
            continue

        entity_id = row["id"]
        fact_rows = conn.execute(
            "SELECT predicate, value FROM facts WHERE entity_id=?", (entity_id,)
        ).fetchall()
        link_rows = conn.execute(
            "SELECT target_title FROM links WHERE source_id=?", (entity_id,)
        ).fetchall()
        targets = [r["target_title"] for r in link_rows]

        visited[title] = {
            "entity_type": row["entity_type"],
            "facts": {r["predicate"]: r["value"] for r in fact_rows},
            "links_to": targets,
        }
        for target in targets:
            if target not in seen:
                queue.append((target, depth + 1))

    conn.close()
    return visited
