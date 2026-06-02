# webscraperbysanam

An **Autonomous Web Scraping Knowledge Base** built as a custom **MCP server** in
Python. Instead of brittle scraping scripts that return JSON and forget, this is a
*knowledge compiler*: it fetches web pages, extracts structured facts with an LLM
(Claude, Gemini, or a free local model), and compiles them into a persistent,
interlinked Markdown wiki backed by SQLite.

Built step-by-step as a beginner tutorial. Three docs, three jobs:

| Doc | What it's for |
|-----|---------------|
| **[INSTALLATION.md](INSTALLATION.md)** | Get it running on your machine |
| **[SCRAPING_WIKI_PLAN.md](SCRAPING_WIKI_PLAN.md)** | The full 5-phase tutorial with every concept explained |
| **[BUILD_LOG.md](BUILD_LOG.md)** | How it was actually built — every error and its fix |

## What it does

```
URL ─▶ fetch (httpx / Playwright) ─▶ save raw (immutable) ─▶ extract facts (LLM)
     ─▶ Markdown wiki page + [[WikiLinks]] ─▶ SQLite index ─▶ search / graph / lint
```

## The 12 MCP tools

| Phase | Tools |
|-------|-------|
| 1 — Hello | `hello`, `add` |
| 2 — Scrape | `scrape_static`, `scrape_js`, `list_raw_files` |
| 3 — Extract | `scrape_and_extract` |
| 4 — Wiki | `save_to_wiki`, `check_contradictions`, `query_wiki` |
| 5 — Autonomous | `check_stale_pages`, `search_knowledge`, `explore_entity_graph` |

## Multi-LLM tiers

| Tier | Model | Use |
|------|-------|-----|
| `fast` | Claude Haiku | cheap, quick cloud extraction |
| `smart` | Claude Sonnet | best quality |
| `google` | Gemini Flash | backup provider |
| `local` | Ollama (qwen2.5:3b) | **free, offline, no API key** |

## Quick start

```powershell
git clone https://github.com/sanamsitoula/webscraperbysanam.git
cd webscraperbysanam
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
Copy-Item .env.example .env   # then add a key, or use the free local tier
```

Full setup (Claude Desktop wiring, Ollama, troubleshooting): see
[INSTALLATION.md](INSTALLATION.md).

## Stack

Python 3.12 · fastmcp · httpx · BeautifulSoup · Playwright · trafilatura ·
Pydantic · LiteLLM · Instructor · SQLite · Obsidian-compatible Markdown

## Status

All 5 phases built and verified end-to-end with the free local LLM tier. Verified
on Windows 11 / Python 3.12.3.

> **Security:** secrets live only in `.env` (gitignored). Never commit real keys.
