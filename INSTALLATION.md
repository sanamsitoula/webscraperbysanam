# Installation Guide — webscraperbysanam

Setup-only instructions to get the **web-wiki MCP server** running on your
machine. For the *why* behind each piece, read
[SCRAPING_WIKI_PLAN.md](SCRAPING_WIKI_PLAN.md); for the build story and every
error we hit, read [BUILD_LOG.md](BUILD_LOG.md).

This guide is written for **Windows (PowerShell)**, the environment it was built
and tested on. macOS/Linux notes are included where commands differ.

---

## 1. Prerequisites

Install these first. Versions in brackets are what this project was tested with.

| Tool | Why | Check it's installed |
|------|-----|----------------------|
| **Python 3.11+** [3.12.3] | runs everything | `python --version` |
| **Node.js** [24.x] | only for the MCP Inspector test tool | `node --version` |
| **Git** [2.47] | clone + version control | `git --version` |
| **Claude Desktop** | the MCP client that calls your tools | from claude.ai/download |
| **Ollama** (optional) | free local LLM for the `local` tier | `ollama --version` |

> **Tip (Windows):** install Python from python.org and tick *"Add python.exe to
> PATH"* during setup, or the commands below won't be found.

---

## 2. Get the code

```powershell
git clone https://github.com/sanamsitoula/webscraperbysanam.git
cd webscraperbysanam
```

---

## 3. Create the virtual environment

A virtual environment keeps this project's packages isolated from the rest of
your system.

```powershell
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
```

> **Windows gotcha:** if activation is blocked with a script-execution error,
> run once:
> `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`
>
> You do **not** have to activate to run the project — you can always call the
> interpreter directly with `.\.venv\Scripts\python.exe ...`.

---

## 4. Install dependencies

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Then install the Playwright browser (needed for JavaScript-heavy pages):

```powershell
.\.venv\Scripts\python.exe -m playwright install chromium
```

**Top-level packages** (the rest are their dependencies):
`fastmcp`, `httpx`, `beautifulsoup4`, `lxml`, `trafilatura`, `playwright`,
`pydantic`, `litellm`, `instructor`, `python-dotenv`, `pyyaml`.

---

## 5. Configure secrets (`.env`)

```powershell
Copy-Item .env.example .env
```

Open `.env` and fill in what you have. **You do not need all of them** — pick at
least one extraction backend:

```ini
# Paid cloud models (optional). Needs credits at console.anthropic.com.
ANTHROPIC_API_KEY=sk-ant-...

# Gemini backup (optional). Free tier at aistudio.google.com.
GEMINI_API_KEY=...

# Local model (free, offline). See step 6.
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:3b

DEFAULT_TIER=fast
```

> **Security — read this:** `.env` is listed in `.gitignore` and must **never**
> be committed. Real keys go in `.env`; the committed `.env.example` stays empty.
> If a key ever lands in a tracked file or a shared chat, treat it as exposed and
> rotate it (revoke + regenerate) immediately.

---

## 6. (Recommended) Set up the free local LLM

The cloud tiers cost money. Ollama runs a capable model on your own machine for
free — and the project was verified end-to-end with it.

```powershell
# After installing Ollama from ollama.com:
ollama pull qwen2.5:3b
```

> **Why qwen2.5:3b?** During the build, `llama3.2:1b` was too small to produce
> valid structured JSON (see BUILD_LOG Error 6). `qwen2.5:3b` (~2 GB) reliably
> returns clean data. Any larger instruct model works too — set `OLLAMA_MODEL`.

Confirm the Ollama server is running and the model is present:

```powershell
ollama list
```

---

## 7. Verify the install

**a) The server imports and registers all tools:**

```powershell
.\.venv\Scripts\python.exe -c "import asyncio, server; print([t.name for t in asyncio.run(server.mcp.list_tools())])"
```
Expect 12 tools: `hello, add, scrape_static, scrape_js, list_raw_files,
scrape_and_extract, save_to_wiki, check_contradictions, query_wiki,
check_stale_pages, search_knowledge, explore_entity_graph`.

**b) Scraping works (no LLM needed):**

```powershell
.\.venv\Scripts\python.exe scraper.py https://example.com
# -> status=200 html_len=528 text_len=112  + a snippet of clean text
```

**c) Full pipeline with the local LLM:**

```powershell
.\.venv\Scripts\python.exe -c "import asyncio, server; print(asyncio.run(server.save_to_wiki('https://example.com', tier='local')))"
```
You should get JSON with an `entity` and a `saved_to` path, and a new file under
`wiki/`.

> **Interactive option:** explore tools in a browser with the MCP Inspector:
> `npx @modelcontextprotocol/inspector .\.venv\Scripts\python.exe server.py`

---

## 8. Connect to Claude Desktop

Open (create if missing) the config file:

- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`

Add this server block, using the **absolute path** to your venv Python and
`server.py`:

```json
{
  "mcpServers": {
    "web-wiki": {
      "command": "C:\\path\\to\\webscraperbysanam\\.venv\\Scripts\\python.exe",
      "args": ["C:\\path\\to\\webscraperbysanam\\server.py"]
    }
  }
}
```

> **Windows path gotcha:** use double backslashes (`\\`) in JSON. Using the venv
> Python directly (not bare `python`) guarantees the right packages load.

Fully **quit and reopen** Claude Desktop. In a new chat, the `web-wiki` tools
appear in the tool menu. Try:

> *"Use save_to_wiki on https://example.com with tier local, then search the
> knowledge base for it."*

---

## 9. Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| `python` not found | not on PATH | reinstall Python with "Add to PATH", or use full path |
| `Activate.ps1 cannot be loaded` | PS execution policy | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `401` from Claude | bad/empty `ANTHROPIC_API_KEY` | check `.env`; ensure no stale shell var overrides it |
| `400 credit balance too low` | Anthropic account unfunded | add credits, or use `tier='local'` |
| `404` / connection error on local tier | wrong model or base URL | `ollama list`; set `OLLAMA_MODEL`; drop `/v1` from base URL |
| local extraction returns junk | model too small | use `qwen2.5:3b` or larger |
| `403` / empty text when scraping | site blocks bots (e.g. Wikipedia) | use a different source or `use_browser=true` |
| Playwright errors | browser not installed | `python -m playwright install chromium` |
| Tools don't show in Claude | config path/JSON wrong | check absolute paths + `\\`; fully restart Claude |

See [BUILD_LOG.md](BUILD_LOG.md) for the full diagnosis of each of these.
