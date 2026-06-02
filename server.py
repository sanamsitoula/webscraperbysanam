"""
web-wiki MCP server.

This is the single entry point Claude Desktop (or any MCP client) launches.
It exposes "tools" — plain Python functions decorated with @mcp.tool() — that
the LLM can call by name.

PHASE 1 (this file at the start): just `hello` and `add`, to prove the wiring
works. Later phases add scraping, extraction, and wiki tools to THIS same file.

IMPORTANT for MCP over stdio:
  Claude talks to this script over stdin/stdout. Anything written to stdout that
  is not a protocol message corrupts the channel. So we NEVER use print().
  All logging goes to stderr instead (configured below).
"""

import sys
import json
import logging

from fastmcp import FastMCP

from scraper import fetch_static, fetch_js, extract_main_text
from storage import save_raw, list_raw
from schemas import ExtractedFacts
from extractor import extract_structured
from wiki_writer import write_wiki_page
from contradiction import detect_contradictions
from db import get_conn, init_db
from linter import lint_wiki, lint_stubs
from graph import search as graph_search, traverse_graph
from event_log import log_event

init_db()  # ensure tables exist on server startup

# Route all logs to stderr. stdout is reserved for the MCP protocol.
logging.basicConfig(stream=sys.stderr, level=logging.INFO)
log = logging.getLogger("web-wiki")

# The server object. The name "web-wiki" is what shows up in the client.
mcp = FastMCP("web-wiki")


@mcp.tool()
def hello(name: str) -> str:
    """Return a greeting. Use this to verify the MCP server is running."""
    log.info("hello called with name=%s", name)
    return f"Hello, {name}! The web-wiki MCP server is working."


@mcp.tool()
def add(a: int, b: int) -> int:
    """Add two integers together."""
    log.info("add called with a=%s b=%s", a, b)
    return a + b


# ---------------------------------------------------------------------------
# PHASE 2: scraping tools
# ---------------------------------------------------------------------------


@mcp.tool()
async def scrape_static(url: str) -> str:
    """
    Fetch a normal (server-rendered) web page, save the raw HTML, and return the
    clean article text plus a content hash. Use this first for most pages.
    """
    log.info("scrape_static url=%s", url)
    try:
        html, status = await fetch_static(url)
    except Exception as exc:  # network/parse failure — report, don't crash
        return json.dumps({"error": f"fetch failed: {exc}", "url": url})

    digest = save_raw(url, html, status)
    text = extract_main_text(html)
    return json.dumps(
        {
            "url": url,
            "status_code": status,
            "content_hash": digest,
            "text_length": len(text or ""),
            "text": (text or "")[:4000],  # cap so the tool response stays small
            "needs_js": bool(text is None or len(text or "") < 200),
        },
        indent=2,
    )


@mcp.tool()
async def scrape_js(url: str) -> str:
    """
    Fetch a JavaScript-heavy page using a real headless browser, save the raw
    HTML, and return clean article text. Use only when scrape_static reports
    needs_js=true or returns almost no text.
    """
    log.info("scrape_js url=%s", url)
    try:
        html, status = await fetch_js(url)
    except Exception as exc:
        return json.dumps({"error": f"browser fetch failed: {exc}", "url": url})

    digest = save_raw(url, html, status)
    text = extract_main_text(html)
    return json.dumps(
        {
            "url": url,
            "status_code": status,
            "content_hash": digest,
            "text_length": len(text or ""),
            "text": (text or "")[:4000],
        },
        indent=2,
    )


@mcp.tool()
def list_raw_files() -> str:
    """List every page already fetched into the raw/ store (newest first)."""
    pages = [
        {
            "url": p.get("url"),
            "scraped_at": p.get("scraped_at"),
            "hash": p.get("content_hash", "")[:16],
        }
        for p in list_raw()
    ]
    return json.dumps(pages, indent=2)


# ---------------------------------------------------------------------------
# PHASE 3: LLM extraction tools
# ---------------------------------------------------------------------------

_EXTRACT_PROMPT = (
    "Extract the single main entity from this text. Give its canonical title, "
    "entity_type (Person/Organization/Product/Concept), a 2-3 sentence summary, "
    "facts as predicate->value pairs, and related_entities (names of other "
    "people, organizations, or products mentioned). Set a confidence 0-1."
)


@mcp.tool()
async def scrape_and_extract(url: str, tier: str = "fast", use_browser: bool = False) -> str:
    """
    Full ingest of one URL: fetch -> save raw -> extract structured facts with an
    LLM. tier is one of fast|smart|google|local. Set use_browser=true for
    JavaScript-heavy pages. Returns the structured facts as JSON.
    """
    log.info("scrape_and_extract url=%s tier=%s browser=%s", url, tier, use_browser)
    try:
        html, status = await (fetch_js(url) if use_browser else fetch_static(url))
    except Exception as exc:
        return json.dumps({"error": f"fetch failed: {exc}", "url": url})

    digest = save_raw(url, html, status)
    text = extract_main_text(html)
    if not text:
        return json.dumps(
            {"error": "no readable text (try use_browser=true)", "content_hash": digest}
        )

    try:
        facts = extract_structured(text, ExtractedFacts, _EXTRACT_PROMPT, tier=tier)
    except Exception as exc:
        return json.dumps(
            {"error": f"extraction failed: {exc}", "content_hash": digest, "url": url}
        )

    out = facts.model_dump()
    out["content_hash"] = digest
    out["source_url"] = url
    return json.dumps(out, indent=2)


# ---------------------------------------------------------------------------
# PHASE 4: wiki knowledge layer tools
# ---------------------------------------------------------------------------


@mcp.tool()
async def save_to_wiki(url: str, tier: str = "fast", use_browser: bool = False) -> str:
    """
    Full pipeline for one URL: fetch -> save raw -> LLM extract -> write a
    Markdown wiki page + SQLite rows + stub pages for linked entities. Returns
    the saved file path and a summary of what was stored.
    """
    log.info("save_to_wiki url=%s tier=%s", url, tier)
    try:
        html, status = await (fetch_js(url) if use_browser else fetch_static(url))
    except Exception as exc:
        return json.dumps({"error": f"fetch failed: {exc}", "url": url})

    digest = save_raw(url, html, status)
    if status >= 400:
        return json.dumps(
            {
                "error": f"site returned HTTP {status} (blocked or not found). "
                "Some sites (e.g. Wikipedia) reject scrapers — try a different "
                "source or use_browser=true.",
                "status_code": status,
                "content_hash": digest,
            }
        )
    text = extract_main_text(html)
    if not text:
        return json.dumps(
            {"error": "no readable text (try use_browser=true)", "content_hash": digest}
        )

    try:
        facts = extract_structured(text, ExtractedFacts, _EXTRACT_PROMPT, tier=tier)
    except Exception as exc:
        return json.dumps({"error": f"extraction failed: {exc}", "content_hash": digest})

    path = write_wiki_page(facts, url, digest)
    log_event("ENTITY_SAVED", facts.title, source_url=url, tier=tier, provenance=digest[:16])
    return json.dumps(
        {
            "saved_to": path,
            "entity": facts.title,
            "entity_type": facts.entity_type,
            "facts_count": len(facts.facts),
            "related_entities": facts.related_entities,
            "provenance_hash": digest,
        },
        indent=2,
    )


@mcp.tool()
def check_contradictions() -> str:
    """
    Scan the knowledge base for facts that conflict across sources (same entity
    and predicate, different value). Writes reports to contradictions/ and
    returns the list of conflicts found.
    """
    found = detect_contradictions()
    if not found:
        return json.dumps({"message": "No contradictions found.", "count": 0})
    return json.dumps({"contradictions": found, "count": len(found)}, indent=2)


@mcp.tool()
def query_wiki(search_term: str) -> str:
    """
    Search the wiki index for entities whose title or type matches a term.
    Returns each match with its stored facts.
    """
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, title, entity_type, confidence, file_path FROM entities "
        "WHERE title LIKE ? OR entity_type LIKE ?",
        (f"%{search_term}%", f"%{search_term}%"),
    ).fetchall()
    results = []
    for row in rows:
        entity = dict(row)
        fact_rows = conn.execute(
            "SELECT predicate, value FROM facts WHERE entity_id=?", (entity["id"],)
        ).fetchall()
        entity["facts"] = {r["predicate"]: r["value"] for r in fact_rows}
        results.append(entity)
    conn.close()
    return json.dumps(results, indent=2)


# ---------------------------------------------------------------------------
# PHASE 5: autonomous knowledge operations
# ---------------------------------------------------------------------------


@mcp.tool()
def check_stale_pages(staleness_days: int = 7) -> str:
    """
    Find wiki pages not updated within `staleness_days` days, plus stub pages
    that were linked but never scraped. Use the results to decide what to
    re-scrape with save_to_wiki.
    """
    stale = lint_wiki(staleness_days)
    stubs = lint_stubs()
    return json.dumps(
        {
            "stale_entities": stale,
            "stub_entities": stubs[:20],
            "stale_count": len(stale),
            "stub_count": len(stubs),
        },
        indent=2,
    )


@mcp.tool()
def search_knowledge(query: str) -> str:
    """Search the knowledge base for entities matching a term. Returns matches."""
    results = graph_search(query)
    if not results:
        return json.dumps({"message": f'No entities match "{query}".', "results": []})
    return json.dumps({"query": query, "results": results, "count": len(results)}, indent=2)


@mcp.tool()
def explore_entity_graph(entity_title: str, depth: int = 2) -> str:
    """
    Walk the entity graph from `entity_title` up to `depth` hops via WikiLinks
    (max 3). Use this to answer questions that combine facts across related
    entities. Returns every visited entity with its facts and outgoing links.
    """
    depth = min(depth, 3)
    graph = traverse_graph(entity_title, max_depth=depth)
    return json.dumps(
        {"start": entity_title, "depth": depth, "entities_visited": len(graph), "graph": graph},
        indent=2,
    )


if __name__ == "__main__":
    # stdio transport by default: the client launches us as a subprocess.
    mcp.run()
