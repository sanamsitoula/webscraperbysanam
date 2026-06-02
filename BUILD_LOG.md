# Build Log — webscraperbysanam

A faithful, step-by-step record of how this project was built, including **every
error encountered and exactly how it was fixed**. Read this alongside
[SCRAPING_WIKI_PLAN.md](SCRAPING_WIKI_PLAN.md) (the full tutorial) and
[INSTALLATION.md](INSTALLATION.md) (setup only).

Environment used while building:

| Tool   | Version          |
|--------|------------------|
| OS     | Windows 11       |
| Python | 3.12.3           |
| pip    | 25.1.1           |
| Node   | 24.16.0          |
| Git    | 2.47.1           |

> **Convention:** every phase below lists what was built, the commands run, and a
> **Errors & Fixes** subsection. If a phase had no errors, that is stated explicitly.

---

## Phase 1 — Environment + Hello World MCP server

### What was built
- Project scaffolding: `.gitignore`, `.env.example`, and the data folders
  `raw/ wiki/ indexes/ logs/ contradictions/` (each with a `.gitkeep`).
- A Python virtual environment at `.venv/`.
- `server.py` exposing two MCP tools: `hello(name)` and `add(a, b)`.
- `requirements.txt` (pinned via `pip freeze`).

### Commands run
```powershell
# from the repo root
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install fastmcp
.\.venv\Scripts\python.exe -m pip freeze > requirements.txt
```

Installed: **fastmcp 3.3.1** (which also brings in `httpx`, `pydantic`,
`python-dotenv`, and `pyyaml` — dependencies we reuse in later phases).

### How it was verified
We cannot call `mcp.run()` to test, because that blocks forever waiting for a
client on stdin/stdout. Instead we imported the module and inspected it:

```powershell
.\.venv\Scripts\python.exe -c "import asyncio, server; print(server.hello('World')); print(server.add(7,13)); print([t.name for t in asyncio.run(server.mcp.list_tools())])"
```

Output (success):
```
Hello, World! The web-wiki MCP server is working.
20
REGISTERED TOOLS: ['hello', 'add']
```

### Errors & Fixes

**Error 1 — `AttributeError: 'FastMCP' object has no attribute 'get_tools'`**

The original plan suggested introspecting tools with `mcp.get_tools()`. On
**fastmcp 3.3.1** that method does not exist.

*How it was diagnosed:* listed the real methods with
`[m for m in dir(server.mcp) if 'tool' in m.lower()]`, which showed
`list_tools`, `get_tool` (singular), `call_tool`, `add_tool`, etc.

*Fix:* use the async `mcp.list_tools()` and read each tool's `.name`:
```python
import asyncio
tools = asyncio.run(server.mcp.list_tools())
print([t.name for t in tools])
```

**Error 2 (non-error) — red "NativeCommandError" text in PowerShell**

When running the verification one-liner, PowerShell printed the `INFO:web-wiki:...`
log lines as red error text. This is **not** a failure. Our logging is configured
to write to **stderr** (required for MCP — stdout is reserved for the protocol),
and PowerShell renders any native-process stderr in red. The actual results
(`Hello, World!...`, `20`, the tool list) printed correctly on stdout.

*Takeaway:* on Windows PowerShell, do not redirect a native exe's stderr with
`2>&1` and do not treat red stderr text as a crash — check the real stdout output.

### Concepts locked in
- An MCP "tool" is just a typed Python function plus a docstring; `@mcp.tool()`
  registers it.
- stdout is sacred for MCP — all logging goes to stderr.
- In fastmcp 3.x the decorated function remains directly callable (great for unit
  tests), and tool discovery is `await mcp.list_tools()`.

---

## Phase 2 — Scraping foundation

### What was built
- `storage.py` — the immutable raw layer. `save_raw()` writes `<slug>.html` +
  `<slug>.json` named by SHA-256, giving free deduplication. Helpers
  `load_raw_html()` and `list_raw()`.
- `scraper.py` — `fetch_static()` (httpx + BeautifulSoup), `fetch_js()`
  (Playwright headless Chromium), and `extract_main_text()` (trafilatura).
- Three new tools added to `server.py`: `scrape_static`, `scrape_js`,
  `list_raw_files`.

### Commands run
```powershell
.\.venv\Scripts\python.exe -m pip install beautifulsoup4 lxml trafilatura playwright
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m pip freeze > requirements.txt
```

Installed: **beautifulsoup4 4.14.3, lxml 6.1.1, trafilatura 2.0.0,
playwright 1.60.0** plus the Chromium browser binary.

### How it was verified
Static path:
```powershell
.\.venv\Scripts\python.exe scraper.py https://example.com
# -> status=200 html_len=528 text_len=112  (clean article text printed)
```

Full tool + storage round-trip:
```powershell
.\.venv\Scripts\python.exe -c "import asyncio,json,server; d=json.loads(asyncio.run(server.scrape_static('https://example.com'))); print(d['status_code'], d['content_hash'][:16]); print(server.list_raw_files())"
# -> 200 fb91d75a6bb43078 ; raw/ now contains the saved page
```

JS / browser path:
```powershell
.\.venv\Scripts\python.exe -c "import asyncio,scraper; h,s=asyncio.run(scraper.fetch_js('https://example.com')); print(s, len(h))"
# -> JS fetch status: 200 | html_len: 528
```

Tools registered after Phase 2: `hello, add, scrape_static, scrape_js,
list_raw_files`.

### Errors & Fixes
**None.** Phase 2 ran clean on the first attempt. Two deliberate design choices
prevented common failures:
- `fetch_js` imports `playwright.async_api` *lazily inside the function*, so the
  module still imports even on a machine where `playwright install` was skipped.
  The error only surfaces if you actually call the browser path.
- Every scrape tool wraps the network call in `try/except` and returns a JSON
  `{"error": ...}` payload instead of throwing, so a dead URL never crashes the
  MCP server.

> **Note on `needs_js`:** `scrape_static` returns `needs_js=true` when it gets
> under 200 characters of text. `example.com` is tiny (112 chars) so it trips
> this flag even though it is fully static — the heuristic is intentionally
> cautious. On real content pages it stays `false`.

### Concepts locked in
- Raw is immutable; content-hash filenames dedupe identical fetches for free.
- Fast path (httpx) vs slow path (Playwright) — only pay the browser cost when
  JavaScript is required.
- trafilatura removes boilerplate so the LLM (Phase 3) sees clean text, not nav
  bars and ads.

---

## Phase 3 — Multi-LLM extraction pipeline

### What was built
- `schemas.py` — the `ExtractedFacts` Pydantic model, with a validator that
  coerces messy fact values into strings.
- `extractor.py` — `extract_structured()` over LiteLLM + Instructor with four
  tiers: `fast` (Claude Haiku), `smart` (Claude Sonnet), `google` (Gemini),
  `local` (Ollama).
- `scrape_and_extract` tool added to `server.py`.

### Commands run
```powershell
.\.venv\Scripts\python.exe -m pip install litellm instructor
ollama pull llama3.2:1b      # first attempt — too small
ollama pull qwen2.5:3b       # the model that actually works
```

This phase had the most errors — four of them — because it crosses three
external boundaries (env vars, paid API, local model quality). Each is a
realistic lesson.

### Errors & Fixes

**Error 3 — API key not loading (`401 Authentication`)**

The first live extraction returned `401` from Anthropic. Investigation:
```powershell
.\.venv\Scripts\python.exe -c "import os;from dotenv import load_dotenv;load_dotenv();print(len(os.getenv('ANTHROPIC_API_KEY','')))"
# -> 0   (key not loaded!)
```
But `dotenv_values('.env')` *did* parse the key (length 108). The bare
`load_dotenv()` call at module import was not reliably resolving the file when
the process was launched from a different working directory.

*Fix:* load from an explicit absolute path anchored to the module, and override
any stale value:
```python
from pathlib import Path
_ENV_PATH = Path(__file__).parent / ".env"
load_dotenv(_ENV_PATH, override=True)
```
After this the error changed to `400` — progress, because the key now
authenticated.

**Error 4 — `400 BadRequest: credit balance is too low`**

A direct LiteLLM call exposed the real message:
> *"Your credit balance is too low to access the Anthropic API."*

This is **not a code bug** — the key is valid and the model ID
(`claude-haiku-4-5-20251001`) is correct (the request reached the billing
check). The Anthropic account simply has no credits. To verify the pipeline
without paying, we proved the wiring with a mocked client (schemas + tier
resolution + return validation all pass) and switched the live test to the free
`local` Ollama tier.

> **To use the paid Claude tiers (`fast`/`smart`):** add credits at
> console.anthropic.com → Plans & Billing, then `tier='fast'` works unchanged.

**Error 5 — Ollama `404` / wrong model + base URL**

The first `local` run got `404 APIConnectionError`. Two causes:
1. `TIER_MODELS["local"]` was `ollama/llama3`, but the pulled model was
   `llama3.2:1b` — name mismatch.
2. `.env` had `OLLAMA_BASE_URL=http://localhost:11434/v1`. LiteLLM's native
   `ollama` provider wants the bare host; the `/v1` (OpenAI-style) suffix 404s.

*Fix:* made the model env-configurable, switched to the `ollama_chat/` provider
(better structured-output support), and normalized the base URL:
```python
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:1b")
TIER_MODELS["local"] = f"ollama_chat/{OLLAMA_MODEL}"
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "...").removesuffix("/v1").rstrip("/")
```

**Error 6 — small model returns schema-shaped junk, then list values**

`llama3.2:1b` was too weak: in tool-calling mode it nested everything under a
`parameters` key; in JSON mode it emitted the JSON *schema* (`additionalProperties`,
`items`, `type: object`) instead of data. Pydantic rejected both.

*Fixes, in order:*
1. Gave the `local` tier a dedicated Instructor client in **JSON mode**
   (`instructor.Mode.JSON`) — more reliable for small models than tool-calling.
2. Upgraded the model to **`qwen2.5:3b`**, which produces clean, correct JSON.
3. `qwen2.5:3b` then returned a *list* for one fact value
   (`"cofounders": ["Sam Altman", "Elon Musk"]`), which violated
   `facts: dict[str, str]`. Rather than fight the model, we made the schema
   tolerant with a `@field_validator` that joins lists and stringifies values.

Final successful local extraction:
```json
{
  "title": "OpenAI", "entity_type": "Organization",
  "facts": {"founded": "2015", "founders": "Sam Altman, Elon Musk", "competitor": "Anthropic"},
  "related_entities": ["ChatGPT", "Anthropic"], "confidence": 0.9
}
```

### Concepts locked in
- `load_dotenv` does not override existing env vars and is cwd-sensitive — anchor
  it to an absolute path.
- A `401` means the key is wrong; a `400 credit balance` means the key is right
  but unfunded; a `404` on Ollama is almost always a wrong model name or base URL.
- Model size matters: 1B models can't do structured output reliably; 3B (qwen2.5)
  can. Design schemas to tolerate reasonable model variation.

---

## Phase 4 — Wiki knowledge layer

### What was built
- `db.py` — SQLite schema (`entities`, `facts`, `links`, `contradictions`) plus
  `upsert_entity`, `insert_facts`, `insert_links`.
- `wiki_writer.py` — writes Markdown pages with YAML frontmatter + `[[WikiLinks]]`,
  mirrors to SQLite, and auto-creates stub pages for linked entities.
- `contradiction.py` — SQL self-join contradiction detector that writes reports.
- Tools added: `save_to_wiki`, `check_contradictions`, `query_wiki`.

### How it was verified
A deterministic test (no LLM) wrote two `Anthropic` pages with a conflicting
`employees` fact:
```
WROTE: Anthropic.md & Anthropic.md
ENTITIES: ['Anthropic']
FACT COUNT: 4
CONTRADICTIONS: [('employees', '500', '1000')]   # conflict detected
```
Stub pages `Claude.md` and `OpenAI.md` were auto-created from the WikiLinks, and
the frontmatter validated.

### Errors & Fixes
**No functional errors.** One cosmetic issue: the em-dash `—` in the Sources line
displayed as `â€"` in the PowerShell console. The file bytes were valid UTF-8
(PowerShell's console codepage mis-renders it), but to avoid confusing readers we
replaced it with a plain ASCII hyphen.

### Concepts locked in
- Markdown for humans/Obsidian, SQLite for queries — kept in sync on every write.
- Contradiction detection is one SQL self-join, not an LLM call.
- Stub pages keep the Obsidian graph connected before everything is scraped.

---

## Phase 5 — Autonomous knowledge operations

### What was built
- `event_log.py` — append-only JSONL audit trail per day.
- `linter.py` — staleness + stub detection.
- `graph.py` — substring `search()` and BFS `traverse_graph()`.
- Tools added: `check_stale_pages`, `search_knowledge`, `explore_entity_graph`.
- `save_to_wiki` now emits an `ENTITY_SAVED` event.

### How it was verified
Full pipeline through the MCP tools, using the free local LLM:
```
SAVE  -> entity "Use in Documentation Examples" (Concept) extracted from example.com
SEARCH-> returns the entity
GRAPH -> 1 node visited
LINT  -> 1 stale entity at 0-day threshold
```
The event log captured both `ENTITY_SAVED` and `STALENESS_DETECTED`. Final tool
count: **12**.

### Errors & Fixes

**Error 7 — `save_to_wiki` returned all nulls on Wikipedia (`403 Forbidden`)**

The integration test against `https://en.wikipedia.org/wiki/Anthropic` produced
null fields and a trafilatura `empty HTML tree` error. Direct fetch revealed why:
```
status: 403
html: 'Please respect our robot policy ... Contact bot-traffic@wikimedia.org ...'
```
Wikipedia rejects generic bot User-Agents and returns a 141-char policy page.
**Our code then fed that error page to the extractor** — the real bug was that we
never checked the HTTP status.

*Fix:* guard on status in `save_to_wiki` (validate at the boundary):
```python
if status >= 400:
    return json.dumps({"error": f"site returned HTTP {status} ...", "status_code": status})
```
After the fix, Wikipedia returns a clear, actionable error and the live demo uses
a scraping-friendly URL (`example.com`).

> **Lesson:** always check the HTTP status before trusting a response body. Many
> sites return a `200`-looking error or a `403` policy page. For Wikipedia
> specifically, use the official API or a descriptive, contactable User-Agent.

### Concepts locked in
- Event-sourced logs record history, not just current state.
- Staleness/stub linting turns the wiki into a self-maintaining dashboard.
- Graph traversal answers cross-entity questions from compiled knowledge.

---

## Summary of all errors

| # | Phase | Symptom | Root cause | Fix |
|---|-------|---------|------------|-----|
| 1 | 1 | `get_tools` AttributeError | fastmcp 3.x API change | use `await mcp.list_tools()` |
| 2 | 1 | red stderr in PowerShell | logs go to stderr (correct) | not an error; ignore |
| 3 | 3 | `401` auth | `load_dotenv()` cwd-sensitive | load explicit abs path + `override` |
| 4 | 3 | `400` bad request | Anthropic account unfunded | add credits, or use local tier |
| 5 | 3 | `404` on Ollama | wrong model name + `/v1` base | configurable model, strip `/v1`, `ollama_chat/` |
| 6 | 3 | schema/list validation errors | 1B model too weak; strict schema | JSON mode + qwen2.5:3b + tolerant validator |
| 7 | 5 | null fields on Wikipedia | `403` body sent to extractor | check `status >= 400` at boundary |
