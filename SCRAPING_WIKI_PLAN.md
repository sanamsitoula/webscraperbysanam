# Autonomous Web Scraping Knowledge Base — Complete Beginner Guide

## What You Are Building

Imagine having a personal research assistant that never sleeps. You give it a list of URLs, and it reads every page, pulls out the important facts, connects related ideas, spots contradictions between sources, and stores everything in a searchable wiki — automatically. That is what you are building in this guide.

The mental model is a **knowledge compiler**. A regular web scraper collects raw HTML. This project goes further: it feeds that raw HTML through a pipeline that uses large language models to *understand* the content, extract structured facts, and write them into interconnected Markdown pages — like a Wikipedia that builds itself from any source you point it at.

The interface between you and the system is Claude Desktop, acting as the orchestrator. Claude does not do the scraping itself. Instead, it calls tools you write in Python — tools that fetch pages, extract text, run LLM extraction, and write wiki files. You are essentially giving Claude a set of remote controls, and Claude uses them in sequence to accomplish research tasks you describe in plain English. By the end of Phase 5, you can tell Claude "build me a knowledge base on AI safety companies" and watch it fetch, extract, cross-reference, and organize everything on its own.

---

## Before You Start

### Prerequisites

Install everything on this list before writing a single line of Python. Missing any one item will cause confusing errors later.

| Requirement | How to verify | Where to get it |
|---|---|---|
| Python 3.11+ | `python --version` | python.org/downloads |
| Claude Desktop | Open the app | claude.ai/download |
| Node.js 18+ | `node --version` | nodejs.org |
| Anthropic API key | Starts with `sk-ant-` | console.anthropic.com |
| Google AI Studio key | Starts with `AIza` | aistudio.google.com |
| Ollama (optional) | `ollama --version` | ollama.com |
| Obsidian (optional) | Open the app | obsidian.md |
| Git | `git --version` | git-scm.com |
| 5 GB free disk space | Check your drive | — |

> **Windows Note:** When this guide says "run a command," open PowerShell or Command Prompt as a regular user (not Administrator). Paths use backslashes on Windows (`C:\Users\you\project`) but Python accepts forward slashes in most cases. When in doubt, use `os.path.join()` or `pathlib.Path` in code.

### The Mental Model: MCP Tools Are Like TV Remote Buttons

The Model Context Protocol (MCP) is a standard that lets Claude Desktop call functions in external programs. Think of your Python script as a TV with specialized buttons on its remote. Claude is the person holding the remote. Each button (tool) does exactly one job: fetch a page, extract facts, save to wiki. Claude decides which buttons to press and in what order, based on your instructions.

Your Python script is the server. Claude Desktop is the client. They communicate over a pipe (stdin/stdout). You never call Claude's API directly in this project — Claude calls your functions.

> **Warning:** Never use `print()` inside MCP tools. Anything written to stdout by your script gets interpreted as MCP protocol data and will corrupt the connection. All debug output must go to `sys.stderr` via the `logging` module.

### Project Structure Overview

Here is the complete folder layout you will build across all five phases. Do not create everything now — each phase creates its own files.

```
my-web-wiki/
├── .env                        # API keys (never commit to git)
├── .gitignore                  # excludes .env and .venv/
├── requirements.txt            # pinned dependencies
├── server.py                   # FastMCP server — all MCP tools live here
├── scraper.py                  # httpx + BeautifulSoup + Playwright fetch functions
├── storage.py                  # raw HTML save/load with SHA-256 deduplication
├── schemas.py                  # Pydantic v2 models: Person, Organization, ExtractedFacts
├── extractor.py                # LiteLLM + Instructor extraction with provider tiers
├── wiki_writer.py              # writes Markdown wiki pages with YAML frontmatter
├── db.py                       # SQLite init, upsert_entity, insert_facts, insert_links
├── contradiction.py            # SQL self-join contradiction detector
├── linter.py                   # staleness detection and stub finder
├── event_log.py                # append-only JSONL event logger
├── graph.py                    # BFS graph traversal and FTS5 search
├── raw/                        # immutable scraped artifacts
│   ├── abc123def456.html       # raw HTML named by first 16 chars of SHA-256
│   └── abc123def456.json       # metadata sidecar (url, timestamp, hash, status)
├── wiki/                       # one Markdown file per entity
│   ├── Anthropic.md            # YAML frontmatter + WikiLinks in body
│   ├── Sam_Altman.md
│   └── Claude__AI_.md
├── indexes/
│   └── knowledge.db            # SQLite: entities, facts, links, contradictions, FTS5
├── logs/
│   └── 2026-06-01.jsonl        # append-only JSONL event stream per day
└── contradictions/
    └── Anthropic_ceo.md        # auto-generated conflict reports
```

### Full Tech Stack

| Library | Role | Why this one |
|---|---|---|
| `fastmcp` | MCP server framework | One decorator turns any function into a Claude tool — no protocol boilerplate |
| `httpx` | Async HTTP client | Drop-in replacement for `requests` with native async support |
| `beautifulsoup4` + `lxml` | HTML parsing | Industry standard; `lxml` parser is 5x faster than the built-in `html.parser` |
| `playwright` | Browser automation | Runs real Chromium to handle JavaScript-rendered pages that `httpx` cannot see |
| `trafilatura` | Article text extraction | Strips nav/ads/footers automatically; returns title, author, date, body |
| `pydantic v2` | Data validation | Defines the exact shape of LLM output; rejects malformed responses before they enter your database |
| `litellm` | Multi-provider LLM client | One API call works for Claude, Gemini, and Ollama — swap models by changing a string |
| `instructor` | Structured LLM output | Wraps any LLM client to enforce Pydantic schema compliance with automatic retries |
| `anthropic` SDK | Claude API | Official client for Anthropic's models |
| `google-genai` | Gemini API | Backup extraction provider |
| `python-dotenv` | `.env` file loader | Keeps API keys out of source code |
| `python-frontmatter` + `pyyaml` | Markdown metadata | Read/write YAML blocks at the top of Markdown files |
| `sqlite3` (stdlib) | Structured index | Zero-install relational database with FTS5 full-text search built in |
| `hashlib` (stdlib) | SHA-256 deduplication | Detects duplicate pages before storing them |
| Obsidian | Wiki visualization | Free desktop app that renders WikiLinks as a graph — no plugin needed |

---

## Phase 1: Environment and Hello World MCP

### Goal

Set up a working Python environment and connect a minimal MCP server to Claude Desktop so Claude can call your first tool.

### What You Will Build

- A Python virtual environment with `fastmcp` installed
- A single-file MCP server with one tool that returns a greeting
- A working Claude Desktop connection that shows your tool in the tool picker

> **Key Concept — MCP in one sentence:** MCP is a protocol where Claude acts as the client and your Python script acts as the server. Claude calls your functions by name, passes arguments, and reads the return value. Your script never initiates a conversation — it only responds to Claude's requests.

> **Key Concept — stdio transport:** Claude Desktop launches your script as a subprocess and talks to it over stdin/stdout. This is called "stdio transport." It means your script runs as a child process of Claude Desktop — you do not start it yourself, and you do not run it on a port. Claude starts and stops it automatically.

> **Key Concept — Type hints are required:** `fastmcp` reads the type hints on your function parameters to build the tool schema it sends to Claude. If you omit type hints, Claude will not know what arguments the tool accepts, and calls will fail.

### Step-by-Step Instructions

**Step 1 — Create the project folder**

Open a terminal and run:

```
mkdir my-web-wiki
cd my-web-wiki
```

All commands from this point forward assume you are inside the `my-web-wiki` folder.

**Step 2 — Create a virtual environment**

A virtual environment is an isolated Python installation for this project. It prevents your project's packages from conflicting with other Python projects on your computer.

```
python -m venv .venv
```

Now activate the virtual environment. The command differs by operating system:

- **Windows (PowerShell):** `.venv\Scripts\Activate.ps1`
- **Windows (Command Prompt):** `.venv\Scripts\activate.bat`
- **macOS / Linux:** `source .venv/bin/activate`

After activation, your terminal prompt shows `(.venv)` at the start. You must activate the virtual environment every time you open a new terminal window.

> **Windows PowerShell Note:** If you get an error about "execution of scripts is disabled," run this once: `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`. Then try the activation command again.

**Step 3 — Install the first dependency**

With the virtual environment active:

```
pip install fastmcp
pip freeze > requirements.txt
```

`pip freeze > requirements.txt` saves the exact version of every installed package. This lets you or anyone else recreate the same environment later with `pip install -r requirements.txt`.

**Step 4 — Create `.gitignore`**

Create a file named `.gitignore` inside `my-web-wiki/` with exactly this content:

```
.env
.venv/
__pycache__/
*.pyc
raw/
indexes/
logs/
contradictions/
```

This prevents your API keys (`.env`), your virtual environment (`.venv/`), and large generated data folders from being accidentally committed to git.

**Step 5 — Create the `.env` placeholder**

Create an empty file named `.env` inside `my-web-wiki/`. It will hold API keys in later phases. For now it can be completely empty.

**Step 6 — Create `server.py`**

This is the heart of the entire project. Every MCP tool you build in later phases gets added to this file.

Create `my-web-wiki/server.py` with the following complete content:

```python
"""
server.py — FastMCP server for the autonomous web scraping knowledge base.

This file defines all MCP tools that Claude Desktop can call.
Each function decorated with @mcp.tool() becomes a button on Claude's remote control.

IMPORTANT: Never use print() in this file. All output goes to sys.stderr via logging.
           Anything written to stdout is interpreted as MCP protocol data.
"""

import sys
import logging

from fastmcp import FastMCP

# Configure logging to stderr so it does not interfere with the MCP protocol on stdout
logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format='%(asctime)s %(name)s %(levelname)s %(message)s',
)
log = logging.getLogger(__name__)

# Create the MCP server. The string 'web-wiki' is the server name Claude sees.
mcp = FastMCP('web-wiki')


@mcp.tool()
def hello(name: str) -> str:
    """Return a greeting. Use this to verify the MCP server is running.

    Args:
        name: The name to greet.

    Returns:
        A greeting string confirming the server is working.
    """
    log.info('hello called with name=%s', name)
    return f'Hello, {name}! The web-wiki MCP server is working.'


@mcp.tool()
def add(a: int, b: int) -> int:
    """Add two integers together. Used to practice calling tools with multiple arguments.

    Args:
        a: First integer.
        b: Second integer.

    Returns:
        The sum of a and b.
    """
    log.info('add called with a=%d b=%d', a, b)
    return a + b


# This block runs the server when you execute the file directly.
# FastMCP uses stdio transport by default — it reads from stdin and writes to stdout.
if __name__ == '__main__':
    log.info('Starting web-wiki MCP server')
    mcp.run()
```

**Step 7 — Test the server runs without errors**

Run this command (with the virtual environment still active):

```
python server.py
```

You should see the log line about starting the server printed to your terminal (which is stderr). The process will wait silently, because it is listening on stdin for MCP protocol messages. Press `Ctrl+C` to stop it.

If you see any error like `ModuleNotFoundError: No module named 'fastmcp'`, your virtual environment is not activated. Run the activation command from Step 2 again.

**Step 8 — Test tools interactively with MCP Inspector**

The MCP Inspector is a browser-based tool for testing MCP servers without needing Claude Desktop. Run it now:

```
npx @modelcontextprotocol/inspector python server.py
```

Node.js will download the inspector on first run. After a moment it prints a URL like `http://localhost:5173`. Open that URL in a browser. You will see a panel listing your tools. Click on `hello`, enter `World` in the name field, and click Run. You should see the greeting response appear.

> **Tip:** Keep the MCP Inspector in your browser throughout this guide. It is much faster for testing individual tools than restarting Claude Desktop repeatedly.

**Step 9 — Find your Claude Desktop config file**

Claude Desktop reads a JSON configuration file to know which MCP servers to load. The file location depends on your operating system:

- **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
  - In File Explorer, paste `%APPDATA%\Claude\` into the address bar and press Enter
- **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Linux:** `~/.config/Claude/claude_desktop_config.json`

If the file does not exist, create it. If the `Claude` folder does not exist, create that too.

**Step 10 — Add your server to the config**

Open `claude_desktop_config.json` and add this content. Replace the path with the actual absolute path to your `server.py` file.

```json
{
  "mcpServers": {
    "web-wiki": {
      "command": "python",
      "args": ["C:\\absolute\\path\\to\\my-web-wiki\\server.py"]
    }
  }
}
```

> **Windows path warning:** Use double backslashes (`\\`) in JSON strings because a single backslash is an escape character in JSON. The path `C:\Users\you\my-web-wiki\server.py` must be written as `C:\\Users\\you\\my-web-wiki\\server.py` in the JSON file.

> **Virtual environment warning:** The `python` command in the config uses whichever Python is on your system PATH — not your virtual environment. To use the virtual environment's Python (which has `fastmcp` installed), change the command to the full path of the venv's Python interpreter:
> - Windows: `C:\\absolute\\path\\to\\my-web-wiki\\.venv\\Scripts\\python.exe`
> - macOS/Linux: `/absolute/path/to/my-web-wiki/.venv/bin/python`
>
> Using the venv's Python directly is the recommended approach. It ensures Claude Desktop uses the exact environment where you installed your packages.

**Step 11 — Restart Claude Desktop**

You must fully restart Claude Desktop after every change to `claude_desktop_config.json`. This is not optional — Claude Desktop reads the config only at startup.

- Windows: Right-click the Claude icon in the system tray and choose Quit. Then reopen Claude Desktop from the Start menu.
- macOS: Quit from the menu bar (not just close the window). Reopen from Applications.

**Step 12 — Verify the connection**

Open a new conversation in Claude Desktop. Type:

```
Use the hello tool with my name
```

Claude should call your `hello` tool and return the greeting. If you see a tool picker icon in the chat interface, you can also click it to browse available tools — your `web-wiki` server should appear there.

### Test Your Work

```
python server.py
```

Expected output (on stderr): a log line saying the server started. The process hangs waiting for input — that is correct. Press `Ctrl+C`.

Also run the inspector test:

```
npx @modelcontextprotocol/inspector python server.py
```

Then in the browser UI, call `hello` with `name=World` and verify you get the greeting back.

### You Are Done When...

Claude Desktop shows your `web-wiki` tools in the tool picker. Calling the `hello` tool returns `Hello, [name]! The web-wiki MCP server is working.` Calling `add` with 7 and 13 returns 20.

### Common Errors and Fixes

**Error: `ModuleNotFoundError: No module named 'fastmcp'`**
Your virtual environment is not active, or Claude Desktop is using the system Python instead of the venv Python. Fix: use the full path to the venv's Python in `claude_desktop_config.json` (see Step 10 note).

**Error: Tools don't appear in Claude Desktop**
You did not restart Claude Desktop after editing the config, or there is a syntax error in your JSON. Fix: validate your JSON at jsonlint.com, then fully quit and reopen Claude Desktop.

**Error: `SyntaxError` or `IndentationError` when running server.py**
Python is strict about indentation. Every block inside a function must be indented by exactly 4 spaces. Fix: open `server.py` in VS Code and enable "Show Whitespace" to spot mixed tabs/spaces.

**Error: Claude Desktop shows the tool but calls fail with a protocol error**
Something in your tool is writing to stdout. Fix: check for any `print()` calls and replace them with `log.info()`.

**Error: Path not found on Windows**
The path in `claude_desktop_config.json` has single backslashes. Fix: double every backslash in the JSON string.

### Concepts Learned in Phase 1

- MCP is a client-server protocol where Claude is the client and your Python script is the server
- `fastmcp` converts regular Python functions into MCP tools with one decorator
- stdio transport means Claude Desktop spawns your script as a subprocess
- Type hints are required for `fastmcp` to generate the tool schema
- `claude_desktop_config.json` is the single file that wires Claude Desktop to your servers
- All logging must go to `sys.stderr`, never `sys.stdout`

---

## Phase 2: Scraping Foundation

### Goal

Add real web scraping tools to the MCP server so Claude can fetch any URL, extract clean article text, and store the raw HTML with metadata in a structured folder.

### What You Will Build

- An async `httpx` + `BeautifulSoup` tool for static HTML pages
- A Playwright tool for JavaScript-rendered pages
- A `trafilatura` tool that extracts clean article text from raw HTML
- A raw HTML storage system that saves every fetched page with a JSON metadata sidecar

> **Key Concept — Two fetching strategies:** Most web pages are static — the server sends HTML and the browser displays it as-is. `httpx` handles these perfectly and is very fast. Some pages (GitHub, React apps, SPAs) render their content using JavaScript after the page loads. `httpx` gets an empty page for these. Playwright runs a real Chromium browser that executes JavaScript, waits for the page to finish loading, and returns the final HTML. Use `httpx` by default; switch to Playwright only when `httpx` returns empty or missing content.

> **Key Concept — Content deduplication:** Every page is stored by its SHA-256 hash. If you fetch the same URL twice and the content has not changed, the hash is identical and the second fetch is a no-op — no duplicate files. This is critical for autonomous systems that may re-fetch pages many times.

> **Key Concept — Raw storage is immutable:** Once a `.html` file is saved, it is never modified. If you re-fetch a URL and the content changed, a new hash is generated and a new file is saved. The old file stays as a historical record. This is the provenance system — every fact in the wiki can be traced back to the exact raw file that produced it.

### Step-by-Step Instructions

**Step 1 — Install new dependencies**

With your virtual environment active:

```
pip install httpx beautifulsoup4 lxml playwright trafilatura
pip freeze > requirements.txt
```

**Step 2 — Install the Playwright browser**

Playwright needs to download the actual Chromium browser binary before it can control a browser. This is a one-time download of about 400 MB.

```
python -m playwright install chromium
```

This may take several minutes. You will see download progress printed to the terminal.

**Step 3 — Create the `raw/` directory**

```
mkdir raw
```

Create an empty placeholder file so git tracks the folder:

- Windows: `type nul > raw\.gitkeep`
- macOS/Linux: `touch raw/.gitkeep`

**Step 4 — Create `storage.py`**

Create `my-web-wiki/storage.py` with the following complete content:

```python
"""
storage.py — Raw HTML storage with SHA-256 content deduplication.

Every page fetched by the scraper is saved as two files in raw/:
  - {hash[:16]}.html  — the raw HTML content (never modified after creation)
  - {hash[:16]}.json  — metadata sidecar: url, timestamp, status code, full hash

The first 16 characters of the SHA-256 hash are used as the filename.
This gives 16^16 possible filenames — effectively collision-proof for this scale.
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

# RAW_DIR points to the raw/ folder next to this script file.
# Using Path(__file__).parent ensures it works regardless of where Python is run from.
RAW_DIR = Path(__file__).parent / 'raw'
RAW_DIR.mkdir(exist_ok=True)


def save_raw(url: str, html: str, status: int) -> str:
    """Save raw HTML and a JSON metadata sidecar to the raw/ folder.

    If a file with the same content hash already exists, this is a no-op.
    This prevents duplicate storage when the same URL is fetched multiple times
    and the content has not changed.

    Args:
        url: The URL that was fetched.
        html: The raw HTML content as a string.
        status: The HTTP status code (e.g. 200).

    Returns:
        The full 64-character SHA-256 hex digest of the content.
        This hash is used as the provenance identifier in later phases.
    """
    # Compute the SHA-256 hash of the HTML content (encoded to bytes)
    content_hash = hashlib.sha256(html.encode('utf-8')).hexdigest()

    # Use the first 16 characters as the filename slug
    slug = content_hash[:16]
    html_path = RAW_DIR / f'{slug}.html'
    meta_path = RAW_DIR / f'{slug}.json'

    # If the HTML file already exists, the content is identical — skip writing
    if html_path.exists():
        return content_hash

    # Write the raw HTML file
    html_path.write_text(html, encoding='utf-8')

    # Write the JSON metadata sidecar
    meta = {
        'url': url,
        'scraped_at': datetime.now(timezone.utc).isoformat(),
        'status_code': status,
        'content_hash': content_hash,
        'html_length': len(html),
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding='utf-8')

    return content_hash


def load_raw_html(content_hash: str) -> str | None:
    """Load previously saved raw HTML by its content hash.

    Args:
        content_hash: The SHA-256 hash (or first 16 chars) of the content.

    Returns:
        The raw HTML string, or None if not found.
    """
    html_path = RAW_DIR / f'{content_hash[:16]}.html'
    if not html_path.exists():
        return None
    return html_path.read_text(encoding='utf-8')


def load_raw_meta(content_hash: str) -> dict | None:
    """Load the JSON metadata sidecar for a previously saved page.

    Args:
        content_hash: The SHA-256 hash (or first 16 chars) of the content.

    Returns:
        The metadata dict, or None if not found.
    """
    meta_path = RAW_DIR / f'{content_hash[:16]}.json'
    if not meta_path.exists():
        return None
    return json.loads(meta_path.read_text(encoding='utf-8'))
```

**Step 5 — Create `scraper.py`**

Create `my-web-wiki/scraper.py` with the following complete content:

```python
"""
scraper.py — Web fetching functions using httpx (static) and Playwright (JavaScript).

These are plain async Python functions — they are not MCP tools.
They get imported into server.py and called from inside MCP tool functions.

Keeping scraping logic separate from the MCP server makes it easier to test
these functions independently and reuse them across tools.
"""

import asyncio
import logging
from typing import Optional

import httpx
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

# A realistic browser User-Agent header helps avoid being blocked by servers
# that reject requests with no User-Agent or the default 'python-httpx' string.
HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
        'AppleWebKit/537.36 (KHTML, like Gecko) '
        'Chrome/120.0.0.0 Safari/537.36 web-wiki-bot/1.0'
    )
}


async def fetch_static(url: str) -> tuple[str, int]:
    """Fetch a static HTML page using httpx.

    This is the fast, lightweight fetching method. It sends an HTTP GET request
    and returns the response body. It does NOT execute JavaScript.

    Use this for: Wikipedia, news sites, documentation pages, blogs, most websites.
    Switch to fetch_js() when the returned HTML has empty content placeholders.

    Args:
        url: The full URL to fetch (must start with http:// or https://).

    Returns:
        A tuple of (html_string, http_status_code).

    Raises:
        httpx.HTTPStatusError: If the server returns a 4xx or 5xx status code.
        httpx.TimeoutException: If the server does not respond within 30 seconds.
    """
    log.info('fetch_static: GET %s', url)
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        response = await client.get(url, headers=HEADERS)
        response.raise_for_status()
        log.info('fetch_static: status=%d length=%d', response.status_code, len(response.text))
        return response.text, response.status_code


async def fetch_js(url: str) -> tuple[str, int]:
    """Fetch a JavaScript-rendered page using Playwright (real Chromium browser).

    This launches a headless Chromium browser, navigates to the URL, waits for
    all network requests to finish (networkidle state), and captures the final
    rendered HTML — including any content injected by JavaScript.

    Use this for: GitHub, React/Vue/Angular apps, dashboards, anything where
    fetch_static returns empty <div id="root"></div> style placeholders.

    WARNING: This is much slower than fetch_static (5-15 seconds vs 1-2 seconds).
    Only use it when static fetching fails to get the content you need.

    Args:
        url: The full URL to fetch.

    Returns:
        A tuple of (html_string, 200). Status is always 200 if no exception is raised.

    Raises:
        playwright.async_api.Error: If the browser fails to navigate to the page.
    """
    log.info('fetch_js: launching Playwright for %s', url)
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        # Set a realistic User-Agent in the browser context too
        await page.set_extra_http_headers(HEADERS)
        await page.goto(url)
        # Wait for network to go idle — this catches lazy-loaded content
        await page.wait_for_load_state('networkidle')
        html = await page.content()
        await browser.close()
    log.info('fetch_js: captured %d characters', len(html))
    return html, 200


def extract_links(html: str, base_url: str = '') -> list[str]:
    """Extract all absolute HTTP/HTTPS links from an HTML page.

    Parses the HTML with BeautifulSoup and finds all <a href="..."> tags.
    Only returns links that start with 'http' — skips relative paths, mailto:,
    javascript: links, and anchor-only (#fragment) links.

    Args:
        html: Raw HTML string to parse.
        base_url: The base URL (currently unused, reserved for future relative URL resolution).

    Returns:
        A list of absolute URL strings found in the page.
    """
    # Use 'lxml' as the parser — it is 5x faster than the built-in html.parser
    # and more lenient about malformed HTML (common on real websites)
    soup = BeautifulSoup(html, 'lxml')
    links = []
    for tag in soup.select('a[href]'):
        href = tag.get('href', '')
        if href.startswith('http'):
            links.append(href)
    return links
```

**Step 6 — Update `server.py` with Phase 2 tools**

Open `my-web-wiki/server.py` and replace its entire contents with the following. This keeps Phase 1 tools and adds Phase 2 tools:

```python
"""
server.py — FastMCP server for the autonomous web scraping knowledge base.

This file defines all MCP tools that Claude Desktop can call.
Each function decorated with @mcp.tool() becomes a button on Claude's remote control.

IMPORTANT: Never use print() in this file. All output goes to sys.stderr via logging.
           Anything written to stdout is interpreted as MCP protocol data.

Phase 1 tools: hello, add
Phase 2 tools: fetch_page, extract_article, get_links, list_raw_files
"""

import sys
import logging
import asyncio
import json
from pathlib import Path

import trafilatura
from fastmcp import FastMCP

from scraper import fetch_static, fetch_js, extract_links
from storage import save_raw

# Configure logging to stderr — never stdout
logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format='%(asctime)s %(name)s %(levelname)s %(message)s',
)
log = logging.getLogger(__name__)

# Create the MCP server
mcp = FastMCP('web-wiki')


# ============================================================
# Phase 1 Tools
# ============================================================

@mcp.tool()
def hello(name: str) -> str:
    """Return a greeting. Use this to verify the MCP server is running.

    Args:
        name: The name to greet.
    """
    log.info('hello called with name=%s', name)
    return f'Hello, {name}! The web-wiki MCP server is working.'


@mcp.tool()
def add(a: int, b: int) -> int:
    """Add two integers together.

    Args:
        a: First integer.
        b: Second integer.
    """
    return a + b


# ============================================================
# Phase 2 Tools — Web Scraping
# ============================================================

@mcp.tool()
async def fetch_page(url: str, use_browser: bool = False) -> str:
    """Fetch a web page and save the raw HTML to the raw/ folder.

    After fetching, use extract_article(content_hash) to get clean text,
    or get_links(content_hash) to see all links on the page.

    Args:
        url: The full URL to fetch (must start with https://).
        use_browser: Set to True for JavaScript-rendered pages (GitHub, React apps, etc.).
                     False uses fast httpx fetching. Default is False.

    Returns:
        JSON string with content_hash, word_count, and the path of the saved file.
        Use the content_hash value with extract_article and get_links tools.
    """
    try:
        if use_browser:
            html, status = await fetch_js(url)
        else:
            html, status = await fetch_static(url)

        content_hash = save_raw(url, html, status)
        word_count = len(html.split())

        return json.dumps({
            'url': url,
            'status': status,
            'content_hash': content_hash,
            'word_count': word_count,
            'raw_file': f'raw/{content_hash[:16]}.html',
        }, indent=2)

    except Exception as e:
        log.exception('fetch_page failed for %s', url)
        return json.dumps({'error': str(e), 'url': url})


@mcp.tool()
def extract_article(content_hash: str) -> str:
    """Extract clean article text from a previously fetched page.

    Uses trafilatura, which automatically removes navigation menus, ads,
    footers, and other boilerplate — returning just the article text.

    You must call fetch_page first to get a content_hash. Then pass that
    content_hash to this tool.

    Args:
        content_hash: The SHA-256 hash returned by fetch_page.
                      You can use just the first 16 characters.

    Returns:
        JSON string with title, author, date, and the full article text.
        Returns an error JSON if the page was not fetched yet or if trafilatura
        could not find article content (e.g. for a homepage or login page).
    """
    html_path = Path('raw') / f'{content_hash[:16]}.html'
    if not html_path.exists():
        return json.dumps({
            'error': f'No file found for hash {content_hash[:16]}. '
                     f'Fetch the page first using the fetch_page tool.'
        })

    html = html_path.read_text(encoding='utf-8')

    # trafilatura.extract returns a JSON string when output_format='json'
    # include_comments=False removes comment sections
    # with_metadata=True adds title, author, date to the output
    result = trafilatura.extract(
        html,
        output_format='json',
        include_comments=False,
        with_metadata=True,
    )

    if result is None:
        return json.dumps({
            'error': (
                'trafilatura could not extract article content from this page. '
                'This happens with homepages, login pages, or heavily JavaScript-rendered pages. '
                'Try fetching with use_browser=True.'
            )
        })

    return result  # trafilatura already returns a JSON string


@mcp.tool()
def get_links(content_hash: str) -> str:
    """List all HTTP links found on a previously fetched page.

    Useful for discovering related pages to scrape, or for checking what
    a page links to before deciding which URLs to add to the wiki.

    Args:
        content_hash: The SHA-256 hash returned by fetch_page.

    Returns:
        JSON with a 'links' array (capped at 50) and a 'total' count.
        Returns an error JSON if the page has not been fetched yet.
    """
    html_path = Path('raw') / f'{content_hash[:16]}.html'
    if not html_path.exists():
        return json.dumps({'error': f'No file found for hash {content_hash[:16]}.'})

    html = html_path.read_text(encoding='utf-8')
    links = extract_links(html)

    # Cap at 50 links to avoid overwhelming Claude's context window
    return json.dumps({
        'links': links[:50],
        'total': len(links),
        'note': 'Showing first 50 of total links.' if len(links) > 50 else 'All links shown.',
    }, indent=2)


@mcp.tool()
def list_raw_files() -> str:
    """List all pages that have been fetched and saved in the raw/ folder.

    Use this to see what has already been scraped before deciding whether
    to fetch a page again or work with existing data.

    Returns:
        JSON array of objects, each with url, scraped_at, and hash fields.
    """
    raw_dir = Path('raw')
    files = sorted(raw_dir.glob('*.json'))

    pages = []
    for f in files:
        try:
            meta = json.loads(f.read_text(encoding='utf-8'))
            pages.append({
                'url': meta.get('url'),
                'scraped_at': meta.get('scraped_at'),
                'hash': meta.get('content_hash', '')[:16],
                'status_code': meta.get('status_code'),
            })
        except json.JSONDecodeError:
            continue

    return json.dumps(pages, indent=2)


# Entry point
if __name__ == '__main__':
    log.info('Starting web-wiki MCP server')
    mcp.run()
```

### Test Your Work

Run this command to verify `scraper.py` works without Claude Desktop:

```
python -c "import asyncio; from scraper import fetch_static; html, status = asyncio.run(fetch_static('https://example.com')); print(status, len(html))"
```

Expected output: `200 1256` (the number may vary slightly).

Then restart Claude Desktop and ask:

```
Fetch the page at https://en.wikipedia.org/wiki/Python_(programming_language) and save it. Then extract the article text from it.
```

### You Are Done When...

After asking Claude to fetch a Wikipedia page, you can see two files in `my-web-wiki/raw/` — a `.html` file and a `.json` sidecar. The `extract_article` tool returns a JSON object with `title` and `text` fields populated. The raw `.json` sidecar contains a valid ISO timestamp, status code 200, and a 64-character SHA-256 hash.

### Common Errors and Fixes

**Error: `playwright._impl._errors.Error: Executable doesn't exist`**
You skipped Step 2. Fix: run `python -m playwright install chromium` with the venv active.

**Error: `ModuleNotFoundError: No module named 'lxml'`**
`lxml` was not installed. Fix: run `pip install lxml` with the venv active.

**Error: `trafilatura` returns `None` for a page**
The page is a homepage or requires JavaScript. Fix: first try `fetch_page` with `use_browser=True`, then call `extract_article` with the new hash.

**Error: The `.html` file exists but is nearly empty**
You fetched a JavaScript-rendered page with the static fetcher. Fix: ask Claude to fetch again with `use_browser=True`.

**Error: Playwright hangs and never returns**
Some pages have infinite scroll or never reach `networkidle`. Fix: not all pages are suitable for Playwright. Try `page.wait_for_load_state('load')` instead of `'networkidle'` for such pages (edit `scraper.py`).

### Concepts Learned in Phase 2

- `httpx` is the async HTTP client for static pages; `playwright` handles JavaScript-rendered pages
- `trafilatura` removes boilerplate and returns clean article text without any custom CSS selectors
- SHA-256 hashing provides both a filename and a deduplication mechanism
- JSON sidecars are the provenance record linking every stored artifact to its source URL and timestamp
- Capping list outputs (50 links) prevents overwhelming Claude's context window

---

## Phase 3: Multi-LLM Extraction Pipeline

### Goal

Turn raw HTML into structured, validated Python objects by routing extraction tasks to the right LLM — Claude for quality, Gemini as backup, and Ollama for free local extraction.

### What You Will Build

- Pydantic v2 schemas for structured entity data (people, organizations, facts)
- An LLM extraction function using Instructor that works with any provider
- Three provider presets — Claude, Gemini, and Ollama — selectable per call
- An MCP tool that fetches a URL and returns structured JSON in one step

> **Key Concept — Why Pydantic?** When you ask an LLM to "extract the founding year," it might return `"2015"`, `2015`, `"founded in 2015"`, or `"I found that the organization was founded in 2015."` Pydantic defines the exact shape and type you want. Instructor wraps the LLM and automatically retries if the output doesn't match the schema. You get a clean Python object every time, not a string you have to parse.

> **Key Concept — Provider tiers:** Different tasks have different cost-quality tradeoffs. Use Haiku or Ollama (free) for bulk extraction where you need to process hundreds of pages cheaply. Use Sonnet for synthesis tasks where quality matters. Use Gemini as a backup when Claude is unavailable or when you want a second opinion. LiteLLM gives all three providers the same Python API — you swap providers by changing a string.

> **Key Concept — `python-dotenv`:** API keys should never appear in source code. `python-dotenv` loads key-value pairs from a `.env` file into environment variables at runtime. Call `load_dotenv()` once at the top of any file that uses API keys, before any SDK client is created.

### Step-by-Step Instructions

**Step 1 — Install new dependencies**

```
pip install anthropic google-genai litellm instructor python-dotenv
pip freeze > requirements.txt
```

**Step 2 — Install Ollama (optional but recommended)**

Download and install Ollama from https://ollama.com. Then in a new terminal window run:

```
ollama pull llama3
```

This downloads the llama3 model (~4 GB). It runs in the background. Continue with the next steps while it downloads.

> **Note:** Ollama is optional. If you skip it, the `local` tier will fail. All other tiers (fast, smart, google) will still work.

**Step 3 — Add API keys to `.env`**

Open `my-web-wiki/.env` and add your API keys:

```
ANTHROPIC_API_KEY=sk-ant-your-actual-key-here
GOOGLE_API_KEY=AIza-your-actual-key-here
```

Replace the placeholder values with your real keys. Never share this file or commit it to git.

**Step 4 — Create `schemas.py`**

Create `my-web-wiki/schemas.py` with the following complete content:

```python
"""
schemas.py — Pydantic v2 models for structured data extracted from web pages.

These models define the exact shape of data we ask LLMs to return.
Pydantic v2 validates field types and runs validators before the data is used.

Using Optional[str] = None for most fields is intentional:
- Web pages are messy; not every article has every field
- None values are more useful than invented/hallucinated data
- The extractor can return a partial result rather than failing entirely
"""

from __future__ import annotations
from typing import Optional
from pydantic import BaseModel, field_validator


class Person(BaseModel):
    """Represents a person mentioned in a web article."""
    name: str
    role: Optional[str] = None              # e.g. "CEO", "Co-founder"
    organization: Optional[str] = None      # The organization they belong to
    notable_for: Optional[str] = None       # What they are known for


class Organization(BaseModel):
    """Represents an organization (company, institution, non-profit, etc.)."""
    name: str
    founded: Optional[str] = None           # Founding year or date as a string
    headquarters: Optional[str] = None      # City, Country
    description: Optional[str] = None       # One-sentence description
    key_people: list[Person] = []           # Founders, executives, notable members
    products: list[str] = []               # Key products or services

    @field_validator('name')
    @classmethod
    def name_not_empty(cls, v: str) -> str:
        """Ensure the organization name is not blank after stripping whitespace."""
        if not v.strip():
            raise ValueError('name must not be blank')
        return v.strip()


class ExtractedFacts(BaseModel):
    """The primary extraction schema — used for all LLM extraction in this project.

    This is a general-purpose schema that works for people, organizations,
    products, and concepts. The entity_type field tells downstream tools
    which specific sub-schema applies.

    The facts dict is the most important field: it maps predicate strings
    to value strings. For example:
        {"founded": "2021", "headquarters": "San Francisco", "ceo": "Dario Amodei"}
    """
    entity_type: str                        # 'Person', 'Organization', 'Product', or 'Concept'
    title: str                             # The canonical name of the entity
    summary: str                           # 2-3 sentence description of the entity
    facts: dict[str, str]                  # predicate -> value pairs extracted from the text
    related_entities: list[str] = []       # Names that should become WikiLinks
    confidence: float = 0.5               # 0.0 to 1.0, LLM's self-reported confidence

    @field_validator('entity_type')
    @classmethod
    def valid_entity_type(cls, v: str) -> str:
        """Normalize entity_type to one of the four allowed values."""
        allowed = {'Person', 'Organization', 'Product', 'Concept'}
        # Capitalize the first letter to handle lowercase responses
        normalized = v.strip().capitalize()
        if normalized not in allowed:
            # Default to 'Concept' rather than failing for unexpected types
            return 'Concept'
        return normalized

    @field_validator('confidence')
    @classmethod
    def confidence_range(cls, v: float) -> float:
        """Clamp confidence to [0.0, 1.0]."""
        return max(0.0, min(1.0, v))
```

**Step 5 — Create `extractor.py`**

Create `my-web-wiki/extractor.py` with the following complete content:

```python
"""
extractor.py — LLM extraction pipeline using LiteLLM + Instructor.

LiteLLM provides a unified API for multiple LLM providers. You switch providers
by changing the model string — the Python code is identical for all of them.

Instructor wraps the LiteLLM client and adds:
1. Automatic schema enforcement: if the LLM returns output that doesn't match
   the Pydantic schema, Instructor retries the request with the validation error
   as feedback. You always get a validated Python object back.
2. Automatic retries: up to 3 attempts by default before raising an exception.

Provider tier mapping:
  'fast'   -> claude-haiku-4-5      Cheap, fast, good for bulk extraction
  'smart'  -> claude-sonnet-4-6     Higher quality, better reasoning, more expensive
  'google' -> gemini-2.5-flash      Gemini backup, different perspective
  'local'  -> ollama/llama3         Free, runs on your machine, slower
"""

import logging
from typing import Type, TypeVar
from dotenv import load_dotenv
import instructor
from litellm import completion
from pydantic import BaseModel

# Load .env file before any SDK client is created
load_dotenv()

log = logging.getLogger(__name__)

# Generic type variable for any Pydantic BaseModel subclass
T = TypeVar('T', bound=BaseModel)

# Provider tier mapping: tier name -> LiteLLM model string
# LiteLLM model strings follow the pattern: provider/model-name
PROVIDERS: dict[str, str] = {
    'fast':   'anthropic/claude-haiku-4-5',
    'smart':  'anthropic/claude-sonnet-4-6',
    'google': 'gemini/gemini-2.5-flash',
    'local':  'ollama/llama3',
}


def extract_structured(
    text: str,
    schema: Type[T],
    prompt: str,
    tier: str = 'fast',
) -> T:
    """Extract structured data from text using the specified LLM tier.

    This function wraps LiteLLM + Instructor to provide structured extraction
    from any text. The LLM is instructed to fill in the Pydantic schema fields.
    If the LLM response doesn't match the schema, Instructor retries automatically.

    Args:
        text: The text to extract from. Truncated to 8000 characters to stay
              within context limits for smaller models.
        schema: The Pydantic BaseModel class defining the expected output shape.
        prompt: A natural-language instruction telling the LLM what to extract.
        tier: One of 'fast', 'smart', 'google', or 'local'. Determines which
              LLM provider and model is used.

    Returns:
        An instance of the schema class with validated, extracted data.

    Raises:
        instructor.exceptions.InstructorRetryException: If all retry attempts
            fail to produce schema-compliant output.
        litellm.exceptions.AuthenticationError: If the API key is missing or invalid.
    """
    model = PROVIDERS.get(tier, PROVIDERS['fast'])
    log.info('extract_structured: model=%s schema=%s text_length=%d', model, schema.__name__, len(text))

    # instructor.from_litellm wraps the LiteLLM completion function
    # and adds Pydantic schema enforcement with automatic retries
    client = instructor.from_litellm(completion)

    result = client.chat.completions.create(
        model=model,
        response_model=schema,
        messages=[
            {
                'role': 'user',
                'content': (
                    f'{prompt}\n\n'
                    f'---\n'
                    f'{text[:8000]}'  # Truncate to stay within context limits
                ),
            }
        ],
        max_retries=3,  # Instructor will retry up to 3 times on schema validation failure
    )

    log.info('extract_structured: successfully extracted %s', schema.__name__)
    return result
```

**Step 6 — Update `server.py` with Phase 3 tools**

Open `my-web-wiki/server.py`. Add these imports below the existing imports section (after `from storage import save_raw`):

```python
from dotenv import load_dotenv
from schemas import ExtractedFacts
from extractor import extract_structured

# Load environment variables (API keys) from .env file
# This must be called before any SDK client is created
load_dotenv()
```

Then add these three tools at the end of the file, before the `if __name__ == '__main__':` block:

```python
# ============================================================
# Phase 3 Tools — Multi-LLM Extraction
# ============================================================

@mcp.tool()
def extract_facts(content_hash: str, tier: str = 'fast') -> str:
    """Extract structured facts from a previously fetched page using an LLM.

    This tool reads the raw HTML from raw/{content_hash}.html, strips it to
    plain text using trafilatura, then asks an LLM to extract structured facts
    in the ExtractedFacts schema format.

    You must call fetch_page first to get a content_hash.

    Args:
        content_hash: The SHA-256 hash returned by fetch_page.
        tier: Which LLM to use for extraction:
              'fast'   — Claude Haiku (cheap, good quality, recommended default)
              'smart'  — Claude Sonnet (higher quality, more expensive)
              'google' — Gemini Flash (Google's model, useful as a backup)
              'local'  — Ollama llama3 (free, runs locally, requires Ollama installed)

    Returns:
        JSON with entity_type, title, summary, facts dict, related_entities, and confidence.
    """
    html_path = Path('raw') / f'{content_hash[:16]}.html'
    if not html_path.exists():
        return json.dumps({
            'error': f'No file for hash {content_hash[:16]}. Fetch the URL first with fetch_page.'
        })

    html = html_path.read_text(encoding='utf-8')
    article_text = trafilatura.extract(html, include_comments=False)

    if not article_text:
        return json.dumps({
            'error': 'Could not extract text from this page. Try fetching with use_browser=True first.'
        })

    try:
        result = extract_structured(
            text=article_text,
            schema=ExtractedFacts,
            prompt=(
                'Extract the main entity described in this article. '
                'Identify all factual claims as predicate-value pairs in the facts field. '
                'List all named people, organizations, and products as related_entities. '
                'Set entity_type to one of: Person, Organization, Product, or Concept.'
            ),
            tier=tier,
        )
        return result.model_dump_json(indent=2)
    except Exception as e:
        log.exception('extract_facts failed')
        return json.dumps({'error': str(e)})


@mcp.tool()
async def scrape_and_extract(
    url: str,
    tier: str = 'fast',
    use_browser: bool = False,
) -> str:
    """Fetch a URL and immediately extract structured facts in one step.

    This combines fetch_page and extract_facts into a single operation.
    Use this when you want to go from URL to structured JSON without
    calling two separate tools.

    Args:
        url: The full URL to fetch and extract from.
        tier: LLM tier for extraction — 'fast', 'smart', 'google', or 'local'.
        use_browser: Set to True for JavaScript-rendered pages.

    Returns:
        ExtractedFacts JSON with entity_type, title, summary, facts, and related_entities.
    """
    # Step 1: Fetch the page
    try:
        if use_browser:
            html, status = await fetch_js(url)
        else:
            html, status = await fetch_static(url)
    except Exception as e:
        log.exception('scrape_and_extract: fetch failed for %s', url)
        return json.dumps({'error': f'Fetch failed: {e}', 'url': url})

    content_hash = save_raw(url, html, status)

    # Step 2: Extract article text
    article_text = trafilatura.extract(html, include_comments=False)
    if not article_text:
        return json.dumps({
            'error': 'Could not extract article text. Try use_browser=True.',
            'content_hash': content_hash,
        })

    # Step 3: Run LLM extraction
    try:
        result = extract_structured(
            text=article_text,
            schema=ExtractedFacts,
            prompt=(
                'Extract the main entity described in this article. '
                'List all facts as predicate-value pairs. '
                'List all named entities as related_entities.'
            ),
            tier=tier,
        )
        return result.model_dump_json(indent=2)
    except Exception as e:
        log.exception('scrape_and_extract: extraction failed')
        return json.dumps({'error': str(e), 'content_hash': content_hash})
```

### Test Your Work

Run this command to test the extraction pipeline directly:

```
python -c "
from dotenv import load_dotenv
load_dotenv()
from extractor import extract_structured
from schemas import ExtractedFacts
r = extract_structured(
    'OpenAI was founded in 2015 by Sam Altman and Elon Musk in San Francisco.',
    ExtractedFacts,
    'Extract entity facts.',
    tier='fast'
)
print(r.model_dump_json(indent=2))
"
```

Expected output: a JSON object with `entity_type: "Organization"`, `title: "OpenAI"`, and a `facts` dict containing at least `founded` and `headquarters` entries.

### You Are Done When...

The `scrape_and_extract` tool returns a valid JSON object where `entity_type` is one of `Person/Organization/Product/Concept`, `facts` contains at least 3 predicate-value pairs, and `related_entities` is a non-empty list. The same tool works with `tier='google'` when called with a different tier string.

### Common Errors and Fixes

**Error: `AuthenticationError: Invalid API key`**
Your `.env` file has the wrong key, or `load_dotenv()` was not called before the client was created. Fix: verify the key in `.env`, and ensure `load_dotenv()` is the first thing in `extractor.py` after imports.

**Error: `instructor.exceptions.InstructorRetryException`**
The LLM returned output that didn't match the schema after 3 retries. Fix: this can happen with `tier='local'` if the model is too small. Try `tier='fast'` or `tier='smart'` instead.

**Error: `litellm.exceptions.ServiceUnavailableError` for the google tier**
Your Google API key is missing or your account doesn't have Gemini API access. Fix: get a free key from aistudio.google.com and add it to `.env`.

**Error: The `local` tier hangs indefinitely**
Ollama is not running. Fix: start Ollama (look for it in your system tray, or run `ollama serve` in a terminal).

**Error: `facts` dict is mostly empty**
The article text was too short or was mostly navigation text. Fix: check that `extract_article` returns meaningful text before calling `extract_facts`.

### Concepts Learned in Phase 3

- Pydantic v2 schemas define the contract between your code and the LLM
- Instructor adds automatic retries when LLM output doesn't match the schema
- LiteLLM provides a unified API for all LLM providers via a single model string
- `python-dotenv` keeps API keys out of source code by loading from `.env`
- Provider tiers let you trade cost for quality per extraction task

---

## Phase 4: Wiki Knowledge Layer

### Goal

Build the persistent Markdown wiki that turns extracted JSON facts into interconnected wiki pages with YAML frontmatter, WikiLinks, a SQLite index, and automatic contradiction detection.

### What You Will Build

- A `wiki/` directory with one Markdown file per scraped entity
- YAML frontmatter on every wiki page with provenance tracking fields
- A SQLite database at `indexes/knowledge.db` with entities, facts, links, and contradictions tables
- Automatic WikiLink creation that generates stub pages for unresolved entity names
- A contradiction detector that finds conflicting fact values across sources

> **Key Concept — YAML frontmatter:** A Markdown file can have a block of structured metadata at the very top, enclosed by `---` delimiters. Tools can read this metadata without parsing the prose. Every wiki page you create will have fields like `entity_type`, `confidence`, and `source_url` in its frontmatter — making the pages both human-readable in Obsidian and machine-readable by your tools.

> **Key Concept — WikiLinks as graph edges:** The `[[Entity Name]]` syntax creates a hyperlink between wiki pages. When `extract_facts` finds that the Anthropic article mentions "Dario Amodei," you write `[[Dario Amodei]]` in the Anthropic.md page. This creates an edge in the knowledge graph. Obsidian renders these as a visual graph. Your graph traversal tool (Phase 5) follows these edges programmatically.

> **Key Concept — SQLite for structured queries:** Markdown files are great for human reading and Obsidian visualization. SQLite is great for structured queries like "find all entities where entity_type = Organization" or "find all facts where predicate = founded_year." Both representations are kept in sync — the wiki page is the source of truth, and SQLite is the query index.

> **Key Concept — Contradiction detection via SQL self-join:** A self-join compares a table to itself. `SELECT a.value, b.value FROM facts a JOIN facts b ON a.entity_id = b.entity_id AND a.predicate = b.predicate AND a.value != b.value` finds every case where two different sources give different values for the same (entity, predicate) pair. This is a contradiction.

### Step-by-Step Instructions

**Step 1 — Create directory structure**

From inside `my-web-wiki/`:

```
mkdir wiki indexes logs contradictions
```

Create `.gitkeep` files in each:

- Windows: `type nul > wiki\.gitkeep && type nul > indexes\.gitkeep && type nul > logs\.gitkeep && type nul > contradictions\.gitkeep`
- macOS/Linux: `touch wiki/.gitkeep indexes/.gitkeep logs/.gitkeep contradictions/.gitkeep`

**Step 2 — Install additional dependencies**

```
pip install python-frontmatter pyyaml
pip freeze > requirements.txt
```

**Step 3 — Create `db.py`**

Create `my-web-wiki/db.py` with the following complete content:

```python
"""
db.py — SQLite database management for the knowledge base index.

This module manages the SQLite database at indexes/knowledge.db.
The database has four tables:
  - entities: One row per wiki entity (title, type, confidence, file path)
  - facts: One row per predicate-value pair per entity, with provenance
  - links: One row per WikiLink relationship (source entity -> target title)
  - contradictions: Logged conflicts between fact values from different sources

We also create an FTS5 virtual table on entities for full-text search (Phase 5).

SQLite is used via the stdlib sqlite3 module — no extra install required.
WAL journal mode is enabled for better concurrent read performance.
"""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

# Database file location — next to this script in the indexes/ subdirectory
DB_PATH = Path(__file__).parent / 'indexes' / 'knowledge.db'


def get_conn() -> sqlite3.Connection:
    """Get a SQLite connection with Row factory and WAL mode enabled.

    Row factory makes rows accessible by column name (row['title'])
    instead of only by index (row[0]).

    WAL (Write-Ahead Logging) mode allows concurrent readers while
    a writer is active — important when tools run in parallel.
    """
    conn = sqlite3.connect(str(DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA journal_mode=WAL')
    return conn


def init_db() -> None:
    """Create all tables and indexes if they do not already exist.

    This function is safe to call multiple times — CREATE TABLE IF NOT EXISTS
    means it only creates tables that are missing.

    Call this once at server startup (in server.py) to ensure the schema exists
    before any tool tries to use it.
    """
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = get_conn()
    conn.executescript('''
        -- Main entities table: one row per wiki page
        CREATE TABLE IF NOT EXISTS entities (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            title        TEXT    UNIQUE NOT NULL,
            entity_type  TEXT,
            confidence   REAL    DEFAULT 0.5,
            last_updated TEXT,
            file_path    TEXT
        );

        -- Facts table: predicate-value pairs extracted from pages
        -- Each row links back to an entity and records which raw file produced it
        CREATE TABLE IF NOT EXISTS facts (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            entity_id        INTEGER NOT NULL REFERENCES entities(id),
            predicate        TEXT    NOT NULL,
            value            TEXT    NOT NULL,
            provenance_file  TEXT,   -- path like raw/abc123def456.json
            scraped_at       TEXT
        );

        -- Links table: WikiLink graph edges
        -- source_id is the entity that contains the [[target_title]] link
        CREATE TABLE IF NOT EXISTS links (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            source_id    INTEGER NOT NULL REFERENCES entities(id),
            target_title TEXT    NOT NULL,
            UNIQUE(source_id, target_title)
        );

        -- Contradictions table: logged conflicts between fact values
        CREATE TABLE IF NOT EXISTS contradictions (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            entity_id   INTEGER,
            predicate   TEXT,
            value_a     TEXT,
            source_a    TEXT,
            value_b     TEXT,
            source_b    TEXT,
            detected_at TEXT,
            resolved    INTEGER DEFAULT 0
        );

        -- FTS5 virtual table for full-text search on entity titles
        -- Used in Phase 5 by the search_knowledge tool
        CREATE VIRTUAL TABLE IF NOT EXISTS entities_fts
            USING fts5(title, content=entities, content_rowid=id);

        -- Index for faster fact lookups by entity_id
        CREATE INDEX IF NOT EXISTS idx_facts_entity ON facts(entity_id);

        -- Index for faster link lookups by source
        CREATE INDEX IF NOT EXISTS idx_links_source ON links(source_id);
    ''')
    conn.commit()
    conn.close()


def upsert_entity(
    title: str,
    entity_type: str,
    confidence: float,
    file_path: str,
) -> int:
    """Insert a new entity or update it if a row with the same title already exists.

    Returns the row ID of the inserted or updated entity.

    SQLite's INSERT OR REPLACE would delete and re-insert (losing the original id).
    ON CONFLICT DO UPDATE preserves the id while updating other fields.
    """
    conn = get_conn()
    now = datetime.now(timezone.utc).isoformat()

    conn.execute(
        '''
        INSERT INTO entities(title, entity_type, confidence, last_updated, file_path)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(title) DO UPDATE SET
            entity_type  = excluded.entity_type,
            confidence   = excluded.confidence,
            last_updated = excluded.last_updated,
            file_path    = excluded.file_path
        ''',
        (title, entity_type, confidence, now, file_path),
    )

    row = conn.execute('SELECT id FROM entities WHERE title = ?', (title,)).fetchone()
    conn.commit()
    entity_id = row['id']
    conn.close()
    return entity_id


def insert_facts(entity_id: int, facts: dict, provenance_file: str) -> None:
    """Insert predicate-value fact pairs for an entity.

    Each call to this function adds NEW rows — it does not replace existing facts.
    This means multiple scrapes of the same entity accumulate facts over time,
    which enables contradiction detection across sources.

    Args:
        entity_id: The SQLite row ID of the entity.
        facts: Dict mapping predicate strings to value strings.
        provenance_file: Path to the raw/ JSON sidecar that produced these facts.
    """
    conn = get_conn()
    now = datetime.now(timezone.utc).isoformat()
    for predicate, value in facts.items():
        conn.execute(
            '''
            INSERT INTO facts(entity_id, predicate, value, provenance_file, scraped_at)
            VALUES (?, ?, ?, ?, ?)
            ''',
            (entity_id, predicate, str(value), provenance_file, now),
        )
    conn.commit()
    conn.close()


def insert_links(source_id: int, target_titles: list[str]) -> None:
    """Insert WikiLink edges from source_id to each target title.

    Uses INSERT OR IGNORE to avoid duplicate edges if the same link appears
    in multiple scrapes of the same page.
    """
    conn = get_conn()
    for title in target_titles:
        conn.execute(
            'INSERT OR IGNORE INTO links(source_id, target_title) VALUES (?, ?)',
            (source_id, title),
        )
    conn.commit()
    conn.close()
```

**Step 4 — Create `wiki_writer.py`**

Create `my-web-wiki/wiki_writer.py` with the following complete content:

```python
"""
wiki_writer.py — Writes Markdown wiki pages from ExtractedFacts objects.

Each call to write_wiki_page() does three things:
1. Writes (or overwrites) a Markdown file in wiki/ with YAML frontmatter and body
2. Updates the SQLite index via db.py
3. Creates stub wiki pages for any related_entities that don't have a page yet

The Markdown format is compatible with Obsidian — double-bracket WikiLinks
[[Like This]] render as clickable links in Obsidian's graph view.
"""

import re
import yaml
from datetime import datetime, timezone
from pathlib import Path

from schemas import ExtractedFacts
from db import upsert_entity, insert_facts, insert_links, init_db

WIKI_DIR = Path(__file__).parent / 'wiki'
WIKI_DIR.mkdir(exist_ok=True)

# Ensure the database is initialized when this module is imported
init_db()


def safe_filename(title: str) -> str:
    """Convert an entity title to a safe filename by replacing non-word characters.

    Examples:
        'Anthropic'           -> 'Anthropic.md'
        'Sam Altman'          -> 'Sam_Altman.md'
        'Claude (AI)'         -> 'Claude__AI_.md'
        'GPT-4'               -> 'GPT-4.md'  (hyphens are kept)
    """
    return re.sub(r'[^\w\-]', '_', title) + '.md'


def write_wiki_page(
    extracted: ExtractedFacts,
    source_url: str,
    provenance_hash: str,
) -> str:
    """Write or update a Markdown wiki page from an ExtractedFacts object.

    The wiki page has two sections:
    1. YAML frontmatter (between --- delimiters) with metadata
    2. Markdown body with Summary, Facts, Related Entities, and Sources sections

    This function also updates the SQLite index and creates stub pages for
    any related entities that do not yet have a wiki page.

    Args:
        extracted: The ExtractedFacts object returned by the extraction pipeline.
        source_url: The original URL that was scraped (stored in frontmatter).
        provenance_hash: The SHA-256 hash of the raw HTML (for traceability).

    Returns:
        The absolute path of the written wiki file as a string.
    """
    now = datetime.now(timezone.utc).isoformat()
    filename = safe_filename(extracted.title)
    file_path = WIKI_DIR / filename

    # Build YAML frontmatter — these fields are readable by tools without parsing the prose
    frontmatter = {
        'title': extracted.title,
        'entity_type': extracted.entity_type,
        'source_url': [source_url],          # List to support multiple sources later
        'scraped_at': now,
        'last_updated': now,
        'provenance_hash': provenance_hash,
        'confidence': extracted.confidence,
        'aliases': [],                        # Reserved for alternative names
        'tags': [],                           # Reserved for manual categorization
    }

    # If a wiki page already exists, merge source URLs from the old frontmatter
    if file_path.exists():
        try:
            import frontmatter as fm
            existing = fm.load(str(file_path))
            old_urls = existing.get('source_url', [])
            if source_url not in old_urls:
                frontmatter['source_url'] = old_urls + [source_url]
        except Exception:
            pass  # If parsing fails, use the new frontmatter as-is

    # Build the Markdown body
    lines = [f'## Summary\n\n{extracted.summary}\n']

    if extracted.facts:
        lines.append('## Facts\n')
        for pred, val in extracted.facts.items():
            lines.append(f'- **{pred}**: {val}')
        lines.append('')

    if extracted.related_entities:
        lines.append('## Related Entities\n')
        for name in extracted.related_entities:
            # [[Double brackets]] create WikiLinks in Obsidian
            lines.append(f'- [[{name}]]')
        lines.append('')

    lines.append('## Sources\n')
    lines.append(f'- [{source_url}]({source_url})')
    lines.append(f'  - Provenance: `{provenance_hash[:16]}`')

    body = '\n'.join(lines)

    # Combine frontmatter + body into the final file content
    # yaml.dump generates the YAML block; allow_unicode=True handles non-ASCII names
    fm_yaml = yaml.dump(frontmatter, default_flow_style=False, allow_unicode=True)
    content = f'---\n{fm_yaml}---\n\n{body}\n'

    file_path.write_text(content, encoding='utf-8')

    # Update SQLite index
    entity_id = upsert_entity(
        title=extracted.title,
        entity_type=extracted.entity_type,
        confidence=extracted.confidence,
        file_path=str(file_path),
    )
    insert_facts(
        entity_id=entity_id,
        facts=extracted.facts,
        provenance_file=f'raw/{provenance_hash[:16]}.json',
    )
    insert_links(
        source_id=entity_id,
        target_titles=extracted.related_entities,
    )

    # Create stub pages for related entities that don't have a page yet
    _create_stubs(extracted.related_entities, now)

    return str(file_path)


def _create_stubs(entity_names: list[str], now: str) -> None:
    """Create minimal stub wiki pages for entities that haven't been scraped yet.

    Stub pages are placeholders that appear as nodes in the Obsidian graph
    even before the entity has been scraped. They have entity_type: stub
    and a confidence of 0.0.

    When the entity is eventually scraped, write_wiki_page() will overwrite
    the stub with full content.
    """
    for name in entity_names:
        stub_path = WIKI_DIR / safe_filename(name)
        if stub_path.exists():
            continue  # Don't overwrite an existing real page

        stub_frontmatter = {
            'title': name,
            'entity_type': 'stub',
            'confidence': 0.0,
            'scraped_at': now,
            'last_updated': now,
        }
        stub_yaml = yaml.dump(stub_frontmatter, default_flow_style=False, allow_unicode=True)
        stub_content = f'---\n{stub_yaml}---\n\n_Stub page — not yet scraped._\n'
        stub_path.write_text(stub_content, encoding='utf-8')
```

**Step 5 — Create `contradiction.py`**

Create `my-web-wiki/contradiction.py` with the following complete content:

```python
"""
contradiction.py — Detects conflicting fact values across sources.

A contradiction occurs when two different source files claim different values
for the same predicate of the same entity.

Example:
  Source A says: Anthropic, founded = 2020
  Source B says: Anthropic, founded = 2021
  -> Contradiction detected for entity='Anthropic', predicate='founded'

Detection uses a SQL self-join on the facts table.
Each detected contradiction is:
1. Written to contradictions/{entity}_{predicate}.md as a human-readable report
2. Inserted into the contradictions table in SQLite
"""

from datetime import datetime, timezone
from pathlib import Path

from db import get_conn

CONTRADICTIONS_DIR = Path(__file__).parent / 'contradictions'
CONTRADICTIONS_DIR.mkdir(exist_ok=True)


def detect_contradictions() -> list[dict]:
    """Find all (entity, predicate) pairs with conflicting values in the facts table.

    The SQL self-join works like this:
    - Join facts to itself (aliased as a and b)
    - Match rows with the same entity_id and predicate
    - Filter for rows where the values differ
    - Use a.id < b.id to avoid reporting the same pair twice

    Returns:
        List of dicts, each describing one contradiction with keys:
        title, predicate, value_a, src_a, value_b, src_b
    """
    conn = get_conn()
    rows = conn.execute('''
        SELECT
            e.title,
            a.predicate,
            a.value       AS value_a,
            a.provenance_file AS src_a,
            b.value       AS value_b,
            b.provenance_file AS src_b
        FROM facts a
        JOIN facts b
            ON  a.entity_id = b.entity_id
            AND a.predicate = b.predicate
            AND a.value    != b.value
            AND a.id        < b.id      -- avoid reporting each pair twice
        JOIN entities e ON e.id = a.entity_id
        ORDER BY e.title, a.predicate
    ''').fetchall()

    now = datetime.now(timezone.utc).isoformat()
    found = []

    for row in rows:
        d = dict(row)
        found.append(d)

        # Write a human-readable Markdown report for each contradiction
        fname = CONTRADICTIONS_DIR / f"{d['title'].replace(' ', '_')}_{d['predicate']}.md"
        fname.write_text(
            f"# Contradiction: {d['title']} — {d['predicate']}\n\n"
            f"Two sources give different values for this fact.\n\n"
            f"| | Value | Source |\n"
            f"|---|---|---|\n"
            f"| Source A | {d['value_a']} | `{d['src_a']}` |\n"
            f"| Source B | {d['value_b']} | `{d['src_b']}` |\n\n"
            f"**Resolution status**: PENDING\n\n"
            f"Detected at: {now}\n",
            encoding='utf-8',
        )

        # Record in SQLite (INSERT OR IGNORE to avoid duplicate rows)
        conn.execute(
            '''
            INSERT OR IGNORE INTO contradictions
                (entity_id, predicate, value_a, source_a, value_b, source_b, detected_at)
            SELECT e.id, ?, ?, ?, ?, ?, ?
            FROM entities e WHERE e.title = ?
            ''',
            (
                d['predicate'], d['value_a'], d['src_a'],
                d['value_b'], d['src_b'], now, d['title'],
            ),
        )

    conn.commit()
    conn.close()
    return found
```

**Step 6 — Update `server.py` with Phase 4 tools**

Add these imports to `server.py` after the Phase 3 imports:

```python
from wiki_writer import write_wiki_page
from contradiction import detect_contradictions
from db import init_db

# Initialize the database tables on server startup
init_db()
```

Then add these tools before the `if __name__ == '__main__':` block:

```python
# ============================================================
# Phase 4 Tools — Wiki Knowledge Layer
# ============================================================

@mcp.tool()
async def save_to_wiki(
    url: str,
    tier: str = 'fast',
    use_browser: bool = False,
) -> str:
    """Full pipeline: fetch a URL, extract facts with an LLM, and save to the wiki.

    This is the primary tool for building the knowledge base. It chains:
    1. fetch_page — fetches the URL and saves raw HTML
    2. extract_facts — uses an LLM to extract structured facts
    3. write_wiki_page — creates/updates a Markdown file and SQLite index

    After calling this, the entity appears in wiki/ as a Markdown file,
    in indexes/knowledge.db, and as a node in the Obsidian graph.

    Args:
        url: The URL to fetch and process.
        tier: LLM tier for extraction — 'fast', 'smart', 'google', or 'local'.
        use_browser: True for JavaScript-rendered pages.

    Returns:
        JSON with saved_to, entity, entity_type, facts_count, related_entities,
        and provenance_hash.
    """
    # Step 1: Fetch
    try:
        if use_browser:
            html, status = await fetch_js(url)
        else:
            html, status = await fetch_static(url)
    except Exception as e:
        log.exception('save_to_wiki: fetch failed for %s', url)
        return json.dumps({'error': f'Fetch failed: {e}'})

    provenance_hash = save_raw(url, html, status)

    # Step 2: Extract article text
    article_text = trafilatura.extract(html, include_comments=False)
    if not article_text:
        return json.dumps({
            'error': 'Could not extract article text.',
            'provenance_hash': provenance_hash,
        })

    # Step 3: LLM extraction
    try:
        extracted = extract_structured(
            text=article_text,
            schema=ExtractedFacts,
            prompt=(
                'Extract the main entity described in this article. '
                'List all facts as predicate-value pairs in the facts field. '
                'List all named people, organizations, and products as related_entities.'
            ),
            tier=tier,
        )
    except Exception as e:
        log.exception('save_to_wiki: extraction failed')
        return json.dumps({'error': f'Extraction failed: {e}'})

    # Step 4: Write wiki page
    file_path = write_wiki_page(extracted, url, provenance_hash)

    return json.dumps({
        'saved_to': file_path,
        'entity': extracted.title,
        'entity_type': extracted.entity_type,
        'facts_count': len(extracted.facts),
        'related_entities': extracted.related_entities,
        'provenance_hash': provenance_hash,
    }, indent=2)


@mcp.tool()
def check_contradictions() -> str:
    """Scan the facts table for conflicting values on the same entity and predicate.

    Run this after saving multiple pages about the same entities to find
    cases where different sources disagree on a fact value.

    Each contradiction is also written to a Markdown file in contradictions/.

    Returns:
        JSON with a 'contradictions' list and a 'count'. Each item has:
        title, predicate, value_a, src_a, value_b, src_b.
    """
    found = detect_contradictions()
    if not found:
        return json.dumps({'message': 'No contradictions found.', 'count': 0})
    return json.dumps({'contradictions': found, 'count': len(found)}, indent=2)


@mcp.tool()
def query_wiki(search_term: str) -> str:
    """Search the wiki SQLite index for entities matching a term.

    Uses SQL LIKE matching on entity titles and types.
    Returns matching entities with their complete fact sets.

    Args:
        search_term: Text to search for in entity titles.

    Returns:
        JSON array of matching entities, each with title, entity_type,
        confidence, file_path, and a facts dict.
    """
    from db import get_conn
    conn = get_conn()
    rows = conn.execute(
        '''
        SELECT e.title, e.entity_type, e.confidence, e.file_path
        FROM entities e
        WHERE e.title LIKE ? OR e.entity_type LIKE ?
        ORDER BY e.confidence DESC
        LIMIT 20
        ''',
        (f'%{search_term}%', f'%{search_term}%'),
    ).fetchall()

    results = []
    for row in rows:
        entity = dict(row)
        facts_rows = conn.execute(
            'SELECT predicate, value FROM facts WHERE entity_id = (SELECT id FROM entities WHERE title = ?)',
            (entity['title'],),
        ).fetchall()
        entity['facts'] = {r['predicate']: r['value'] for r in facts_rows}
        results.append(entity)

    conn.close()
    return json.dumps(results, indent=2)
```

### Test Your Work

Run this command to verify the database initializes correctly:

```
python -c "from db import init_db, get_conn; init_db(); conn = get_conn(); print([r[0] for r in conn.execute('SELECT name FROM sqlite_master WHERE type=\"table\"').fetchall()])"
```

Expected output: a list including `entities`, `facts`, `links`, `contradictions`, and `entities_fts`.

Then restart Claude Desktop and ask:

```
Save the Wikipedia page for Anthropic to the wiki: https://en.wikipedia.org/wiki/Anthropic
```

### You Are Done When...

After running `save_to_wiki` on one URL, you can see a `.md` file in `wiki/` with valid YAML frontmatter containing `title`, `entity_type`, `provenance_hash`, and `confidence`. The SQLite database at `indexes/knowledge.db` has at least one row in `entities` and several rows in `facts`. Opening `wiki/` as an Obsidian vault shows at least one node with outgoing WikiLink edges to stub nodes.

**To open as an Obsidian vault:** Open Obsidian, click "Open folder as vault," and select the `my-web-wiki/wiki/` folder. Then open the Graph View (Ctrl+G on Windows) to see your entity nodes and WikiLink edges.

### Common Errors and Fixes

**Error: `ModuleNotFoundError: No module named 'frontmatter'`**
`python-frontmatter` was not installed. Fix: `pip install python-frontmatter pyyaml` with venv active.

**Error: The wiki file has garbled YAML**
Non-ASCII characters in an entity name broke the YAML output. Fix: `allow_unicode=True` is already set in `yaml.dump` — check that you are using this parameter.

**Error: `sqlite3.OperationalError: no such table: entities`**
`init_db()` was not called before using the database. Fix: ensure `init_db()` is called at the top of `server.py` (not inside a tool function).

**Error: Stub pages are overwriting real pages**
The `if file_path.exists(): continue` check in `_create_stubs` is missing or broken. Fix: check the `wiki_writer.py` `_create_stubs` function against the code above.

**Error: Obsidian shows no graph edges**
The `[[WikiLink]]` syntax must use double brackets with the exact entity title. Fix: check that `related_entities` from extraction contains proper names, not full sentences.

### Concepts Learned in Phase 4

- YAML frontmatter stores structured metadata in Markdown files without breaking human readability
- WikiLinks `[[Name]]` create graph edges that Obsidian renders visually and that your code can traverse
- SQLite provides structured querying on top of the Markdown file system
- Contradiction detection is a SQL self-join on the facts table — no custom algorithm needed
- Stub pages create placeholder nodes in the graph for entities that haven't been scraped yet

---

## Phase 5: Autonomous Knowledge Operations

### Goal

Add autonomous workflows — staleness detection, auto-re-scrape scheduling, semantic search across the wiki, and multi-hop graph traversal — so Claude can maintain and query the knowledge base without step-by-step instructions.

### What You Will Build

- A staleness linter that finds wiki pages not updated within a configurable threshold
- A stub finder that lists entities waiting to be scraped
- A semantic full-text search using SQLite FTS5
- A multi-hop graph traversal tool that follows WikiLinks to explore entity neighborhoods
- A JSONL event log that records every wiki operation for full auditability

> **Key Concept — Staleness detection:** Every entity in SQLite has a `last_updated` timestamp. Staleness detection compares this timestamp to the current time. Any entity updated more than N days ago is flagged for re-scraping. This is the foundation of autonomous maintenance — Claude can call `check_stale_pages`, see what needs refreshing, and call `save_to_wiki` for each stale entity without human input.

> **Key Concept — SQLite FTS5 full-text search:** FTS5 is a SQLite extension that creates an inverted index over text columns, enabling fast ranked full-text search. Instead of `WHERE title LIKE '%AI safety%'` (which scans every row), FTS5 queries like `WHERE entities_fts MATCH 'AI safety'` return ranked results in milliseconds. No extra install is needed — FTS5 ships with Python's built-in `sqlite3`.

> **Key Concept — Multi-hop graph traversal:** Starting from one entity, you can follow its WikiLink edges to neighboring entities, then follow those entities' edges to their neighbors. This is a breadth-first search (BFS) over the knowledge graph. At depth=2, you discover not just "who does Anthropic link to" but "who do those linked entities link to" — revealing indirect relationships.

> **Key Concept — JSONL audit log:** A JSONL file has one JSON object per line, with a newline after each. It is append-only. Every write operation (fetch, extract, update, contradiction found) appends a timestamped event. This creates a complete audit trail — you can replay the history of the entire knowledge base by reading the log file sequentially.

### Step-by-Step Instructions

**Step 1 — Create `event_log.py`**

Create `my-web-wiki/event_log.py` with the following complete content:

```python
"""
event_log.py — Append-only JSONL event logger for wiki operations.

Every significant operation in the knowledge base appends a JSON line to a
daily log file in the logs/ directory. This creates a complete audit trail.

The log file format is JSONL (JSON Lines): one JSON object per line.
This format is:
- Easy to append to (no need to parse the whole file)
- Easy to stream (read line by line without loading everything into memory)
- Supported by tools like jq, pandas, and most log aggregators

Each event has at minimum: event_type, entity_title, timestamp.
Additional keyword arguments are included as extra fields.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

LOGS_DIR = Path(__file__).parent / 'logs'
LOGS_DIR.mkdir(exist_ok=True)


def log_event(event_type: str, entity_title: str, **kwargs) -> None:
    """Append one event to the daily JSONL log file.

    Args:
        event_type: A string describing the event category.
                    Examples: 'ENTITY_SAVED', 'STALENESS_DETECTED',
                              'ENTITY_UPDATED', 'CONTRADICTION_FOUND'
        entity_title: The title of the entity this event relates to.
        **kwargs: Any additional fields to include in the log entry.
                  Example: log_event('ENTITY_SAVED', 'Anthropic', source_url='https://...', tier='fast')
    """
    now = datetime.now(timezone.utc)

    # One log file per day, named YYYY-MM-DD.jsonl
    daily_log = LOGS_DIR / f'{now.strftime("%Y-%m-%d")}.jsonl'

    event = {
        'event_type': event_type,
        'entity_title': entity_title,
        'timestamp': now.isoformat(),
        **kwargs,  # Merge any additional keyword arguments into the event dict
    }

    # Append mode ('a') adds to the end of the file without reading the whole thing
    with daily_log.open('a', encoding='utf-8') as f:
        f.write(json.dumps(event, ensure_ascii=False) + '\n')
```

**Step 2 — Create `linter.py`**

Create `my-web-wiki/linter.py` with the following complete content:

```python
"""
linter.py — Staleness detection and stub finder for the wiki.

The linter runs two checks:
1. Stale entities: entities whose last_updated timestamp is older than a threshold.
   These should be re-scraped to pick up changes on the source website.
2. Stub entities: entities created as placeholders (entity_type = 'stub') that
   have never actually been scraped. These are waiting for a source URL.

Stubs are created automatically by wiki_writer.py when an extracted entity
lists related_entities that don't have their own wiki pages yet.
"""

from datetime import datetime, timezone, timedelta
from db import get_conn
from event_log import log_event

# Default staleness threshold: pages older than this many days are flagged
DEFAULT_STALENESS_DAYS = 7


def lint_wiki(staleness_days: int = DEFAULT_STALENESS_DAYS) -> list[dict]:
    """Find all non-stub entities that have not been updated recently.

    Args:
        staleness_days: Number of days after which an entity is considered stale.
                        Default is 7. Set to 0 to flag all entities.

    Returns:
        List of dicts for stale entities, sorted oldest-first.
        Each dict has: title, entity_type, confidence, last_updated, file_path.
    """
    # Calculate the cutoff timestamp: anything older than this is stale
    cutoff = (datetime.now(timezone.utc) - timedelta(days=staleness_days)).isoformat()

    conn = get_conn()
    rows = conn.execute(
        '''
        SELECT title, entity_type, confidence, last_updated, file_path
        FROM entities
        WHERE last_updated < ?
          AND entity_type != 'stub'  -- Stubs have no source URL, can't be re-scraped here
        ORDER BY last_updated ASC    -- Oldest first, so the most stale are at the top
        ''',
        (cutoff,),
    ).fetchall()
    conn.close()

    stale = [dict(r) for r in rows]

    # Log each detected stale entity for the audit trail
    for s in stale:
        log_event(
            'STALENESS_DETECTED',
            s['title'],
            last_updated=s['last_updated'],
            staleness_threshold_days=staleness_days,
        )

    return stale


def lint_stubs() -> list[dict]:
    """Find all stub entities — pages created as placeholders but never scraped.

    Returns:
        List of dicts for stub entities. Each has: title, entity_type, last_updated.
        These entities need a source URL before they can be scraped.
    """
    conn = get_conn()
    rows = conn.execute(
        '''
        SELECT title, entity_type, last_updated
        FROM entities
        WHERE entity_type = 'stub'
        ORDER BY title
        '''
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
```

**Step 3 — Create `graph.py`**

Create `my-web-wiki/graph.py` with the following complete content:

```python
"""
graph.py — Entity graph traversal and full-text search.

The knowledge base is a graph where:
- Nodes are entities (rows in the entities table)
- Edges are WikiLinks (rows in the links table)

This module provides two operations:
1. BFS traversal: starting from one entity, follow links up to N hops
2. FTS5 full-text search: find entities by keyword across titles

Graph traversal is useful for answering multi-hop questions:
"What organizations are connected to Anthropic within 2 hops?"
-> Anthropic -> Claude (product) -> Dario Amodei (person) -> ...
"""

from db import get_conn


def traverse_graph(start_title: str, max_depth: int = 2) -> dict:
    """BFS graph traversal starting from start_title, following WikiLink edges.

    Visits entities level by level (breadth-first), stopping when max_depth is reached
    or when all reachable entities have been visited.

    Args:
        start_title: The title of the entity to start from.
                     Must match exactly the title in the entities table.
        max_depth: Maximum number of hops to follow. 1 = direct links only.
                   Capped at 3 to prevent extremely large responses.

    Returns:
        Dict mapping entity title -> {entity_type, confidence, facts, links_to}.
        Includes all visited entities, not just those at max_depth.
    """
    conn = get_conn()
    visited: dict[str, dict] = {}
    # Queue entries are (title, current_depth) tuples
    queue: list[tuple[str, int]] = [(start_title, 0)]
    seen: set[str] = set()

    while queue:
        title, depth = queue.pop(0)

        # Skip if already visited or depth limit exceeded
        if title in seen or depth > max_depth:
            continue
        seen.add(title)

        # Look up this entity in the database
        row = conn.execute(
            'SELECT id, entity_type, confidence FROM entities WHERE title = ?',
            (title,),
        ).fetchone()

        if row is None:
            # Entity is referenced in a WikiLink but not yet scraped
            visited[title] = {
                'entity_type': 'unknown',
                'confidence': 0.0,
                'facts': {},
                'links_to': [],
                'note': 'Referenced but not yet scraped',
            }
            continue

        entity_id = row['id']

        # Fetch all facts for this entity
        facts_rows = conn.execute(
            'SELECT predicate, value FROM facts WHERE entity_id = ?',
            (entity_id,),
        ).fetchall()

        # Fetch all outgoing WikiLinks
        links_rows = conn.execute(
            'SELECT target_title FROM links WHERE source_id = ?',
            (entity_id,),
        ).fetchall()

        targets = [r['target_title'] for r in links_rows]

        visited[title] = {
            'entity_type': row['entity_type'],
            'confidence': row['confidence'],
            'facts': {r['predicate']: r['value'] for r in facts_rows},
            'links_to': targets,
        }

        # Add neighbors to the queue for the next depth level
        for target in targets:
            if target not in seen:
                queue.append((target, depth + 1))

    conn.close()
    return visited


def search_fts(query: str, limit: int = 10) -> list[dict]:
    """Full-text search across entity titles using SQLite FTS5.

    FTS5 provides ranked, tokenized search that is much faster and more
    accurate than LIKE-based substring matching for text queries.

    Args:
        query: The search query string. Supports FTS5 syntax:
               - Simple terms: 'AI safety'
               - Phrase search: '"artificial intelligence"'
               - Prefix search: 'anthropic*'
        limit: Maximum number of results to return. Default 10.

    Returns:
        List of dicts with title, entity_type, and confidence.
        Results are ordered by relevance (FTS5 rank).
    """
    conn = get_conn()
    try:
        # FTS5 query — rank is a built-in FTS5 function for relevance ordering
        rows = conn.execute(
            '''
            SELECT e.title, e.entity_type, e.confidence
            FROM entities_fts fts
            JOIN entities e ON e.id = fts.rowid
            WHERE entities_fts MATCH ?
            ORDER BY rank
            LIMIT ?
            ''',
            (query, limit),
        ).fetchall()
    except Exception:
        # FTS5 table may be empty if no entities have been indexed yet
        # Fall back to simple LIKE matching
        rows = conn.execute(
            'SELECT title, entity_type, confidence FROM entities WHERE title LIKE ? LIMIT ?',
            (f'%{query}%', limit),
        ).fetchall()

    conn.close()
    return [dict(r) for r in rows]
```

**Step 4 — Update `server.py` with Phase 5 tools**

Add these imports to `server.py` after the Phase 4 imports:

```python
from linter import lint_wiki, lint_stubs
from graph import traverse_graph, search_fts
from event_log import log_event
```

Then add these tools before the `if __name__ == '__main__':` block:

```python
# ============================================================
# Phase 5 Tools — Autonomous Knowledge Operations
# ============================================================

@mcp.tool()
def check_stale_pages(staleness_days: int = 7) -> str:
    """Find wiki pages that have not been updated within a time threshold.

    Use this as the first step in an autonomous update workflow:
    1. Call check_stale_pages to see what needs refreshing
    2. For each stale entity, call update_stale_page or save_to_wiki with its source URL

    Also returns stub entities — pages created as placeholders but never scraped.
    Look up stub entities on Wikipedia or their official website, then use
    save_to_wiki to populate them.

    Args:
        staleness_days: Pages older than this many days are considered stale.
                        Default is 7 (one week). Use 0 to see all pages.

    Returns:
        JSON with stale_entities list, stub_entities list (capped at 20),
        stale_count, and stub_count.
    """
    stale = lint_wiki(staleness_days)
    stubs = lint_stubs()
    return json.dumps({
        'stale_entities': stale,
        'stub_entities': stubs[:20],
        'stale_count': len(stale),
        'stub_count': len(stubs),
    }, indent=2)


@mcp.tool()
def search_knowledge(query: str) -> str:
    """Full-text search the knowledge base for entities matching a query string.

    Uses SQLite FTS5 for ranked full-text search across entity titles.
    This is faster and more accurate than SQL LIKE for multi-word queries.

    Examples:
        search_knowledge('AI safety')  -> finds entities related to AI safety
        search_knowledge('Sam Altman') -> finds person entities named Sam Altman
        search_knowledge('2021')       -> finds entities with '2021' in their title

    Args:
        query: Search query. Supports FTS5 operators: AND, OR, NOT, "phrase".

    Returns:
        JSON with query, results array (title, entity_type, confidence), and count.
    """
    results = search_fts(query)
    if not results:
        return json.dumps({
            'message': f'No entities found matching "{query}".',
            'results': [],
            'count': 0,
        })
    return json.dumps({
        'query': query,
        'results': results,
        'count': len(results),
    }, indent=2)


@mcp.tool()
def explore_entity_graph(entity_title: str, depth: int = 2) -> str:
    """Traverse the entity knowledge graph starting from one entity.

    Follows WikiLink edges from the starting entity to its neighbors,
    then to their neighbors, up to the specified depth.

    Use this to answer questions that require combining information from
    multiple related entities. For example:
    "What do we know about the organizations connected to Anthropic?"
    -> explore_entity_graph('Anthropic', depth=2)

    Args:
        entity_title: The title of the starting entity (must match exactly).
        depth: Number of hops to follow. 1 = direct links only.
               2 = links and their links. Capped at 3.

    Returns:
        JSON with start, depth, entities_visited count, and a 'graph' dict
        mapping each visited entity title to its facts and outgoing links.
    """
    # Cap depth to avoid extremely large responses
    depth = min(depth, 3)

    graph = traverse_graph(entity_title, max_depth=depth)

    return json.dumps({
        'start': entity_title,
        'depth': depth,
        'entities_visited': len(graph),
        'graph': graph,
    }, indent=2)


@mcp.tool()
async def update_stale_page(entity_title: str, tier: str = 'fast') -> str:
    """Re-scrape and update a single wiki page by re-fetching its source URL.

    Reads the source URL from the entity's wiki page YAML frontmatter,
    then runs the full save_to_wiki pipeline on that URL.

    Use this after check_stale_pages to refresh individual entries:
    1. check_stale_pages() -> get a list of stale entities
    2. update_stale_page('Anthropic') -> re-scrape and update

    Args:
        entity_title: The exact title of the entity to update.
        tier: LLM tier for re-extraction — 'fast', 'smart', 'google', or 'local'.

    Returns:
        The result JSON from save_to_wiki, or an error if the entity
        cannot be found or has no source URL in its frontmatter.
    """
    import frontmatter as fm

    from db import get_conn

    # Look up the entity's file path in SQLite
    conn = get_conn()
    row = conn.execute(
        'SELECT file_path FROM entities WHERE title = ?', (entity_title,)
    ).fetchone()
    conn.close()

    if row is None:
        return json.dumps({'error': f'Entity "{entity_title}" not found in the index.'})

    file_path = Path(row['file_path'])
    if not file_path.exists():
        return json.dumps({'error': f'Wiki file not found at {row["file_path"]}'})

    # Parse the frontmatter to get the source URL
    post = fm.load(str(file_path))
    source_urls = post.get('source_url', [])

    if not source_urls:
        return json.dumps({
            'error': (
                f'No source_url found in frontmatter of "{entity_title}". '
                f'Use save_to_wiki with a URL to update this page manually.'
            )
        })

    url = source_urls[0]

    # Run the full pipeline on the source URL
    try:
        html, status = await fetch_static(url)
    except Exception:
        try:
            html, status = await fetch_js(url)
        except Exception as e:
            return json.dumps({'error': f'Could not fetch {url}: {e}'})

    provenance_hash = save_raw(url, html, status)
    article_text = trafilatura.extract(html, include_comments=False)

    if not article_text:
        return json.dumps({'error': 'Could not extract article text from the re-fetched page.'})

    try:
        extracted = extract_structured(
            text=article_text,
            schema=ExtractedFacts,
            prompt=(
                'Extract the main entity. '
                'List all facts as predicate-value pairs. '
                'List all named entities as related_entities.'
            ),
            tier=tier,
        )
    except Exception as e:
        return json.dumps({'error': f'Extraction failed: {e}'})

    written_path = write_wiki_page(extracted, url, provenance_hash)
    log_event('ENTITY_UPDATED', entity_title, source_url=url, tier=tier)

    return json.dumps({
        'updated': entity_title,
        'source_url': url,
        'new_provenance_hash': provenance_hash,
        'saved_to': written_path,
        'facts_count': len(extracted.facts),
    }, indent=2)
```

### Test Your Work

Run this command to verify the linter and graph functions work:

```
python -c "
from linter import lint_wiki, lint_stubs
from graph import search_fts, traverse_graph
stale = lint_wiki(0)  # threshold=0 flags everything
stubs = lint_stubs()
print('Stale:', len(stale))
print('Stubs:', len(stubs))
results = search_fts('AI')
print('Search results:', len(results))
"
```

Then restart Claude Desktop and try this multi-step autonomous prompt:

```
Check for stale pages and stub pages in my wiki. For any stubs that look like
well-known organizations or people, find their Wikipedia page and save it to the wiki.
Then search the knowledge base for 'AI' and explore the graph 2 hops from the most
relevant result.
```

### You Are Done When...

`check_stale_pages` returns a JSON object with `stale_entities` and `stub_entities` lists. `search_knowledge` returns ranked results for a query like `AI safety`. `explore_entity_graph` on a well-connected entity returns a graph dict with at least 3 visited nodes at depth=2. The `logs/` directory contains at least one `.jsonl` file with timestamped event records.

### Common Errors and Fixes

**Error: `entities_fts MATCH` returns no results even though entities exist**
The FTS5 virtual table is not populated with existing data. Fix: the `search_fts` function includes a fallback to `LIKE` matching. For proper FTS5 indexing, add a trigger or call `INSERT INTO entities_fts SELECT id, title FROM entities` once after inserting initial data.

**Error: `traverse_graph` visits hundreds of nodes and the response is too large**
The `depth` parameter is too high, or the graph has many highly connected nodes. Fix: the tool caps depth at 3. For large wikis, reduce to `depth=1` for the first exploration.

**Error: `update_stale_page` says "No source_url in frontmatter"**
The entity's wiki page was created with an older version of `wiki_writer.py` that didn't write `source_url`. Fix: delete the wiki page and re-run `save_to_wiki` with the URL.

**Error: JSONL log file is not created**
The `logs/` directory does not exist. Fix: run `mkdir logs` in the project folder, or check that `LOGS_DIR.mkdir(exist_ok=True)` is at the top of `event_log.py`.

**Error: `update_stale_page` always gets "Extraction failed"**
The re-fetched page has less text than the original (the site may have changed). Fix: try `tier='smart'` for better extraction on shorter text, or re-check the source URL is still valid.

### Concepts Learned in Phase 5

- Staleness detection combines timestamp comparison and SQL to find outdated records automatically
- SQLite FTS5 provides ranked full-text search without any additional installation
- Breadth-first search over the WikiLink graph reveals indirect entity relationships
- JSONL event logs are append-only audit trails that can be streamed and analyzed later
- Autonomous operation means Claude chains tools together — lint, discover, re-scrape, verify — without step-by-step human instructions

---

## Connecting the Pieces

Here is how all five phases form a single pipeline:

```
URL input
    |
    v
[fetch_page] -----> raw/{hash}.html + raw/{hash}.json
                              |
                              v
                    [extract_article] (trafilatura)
                              |
                              v
                    [extract_facts] (LiteLLM + Instructor)
                              |
                              v
                    ExtractedFacts (Pydantic object)
                              |
                              v
                    [write_wiki_page]
                        /           \
                       v             v
              wiki/{title}.md    indexes/knowledge.db
              (YAML + WikiLinks)  (entities, facts, links)
                                       |
                                       v
                            [detect_contradictions]
                                       |
                                       v
                            contradictions/{title}.md
```

The autonomous loop in Phase 5 runs this pipeline on its own schedule:

```
[check_stale_pages]
        |
        v
[update_stale_page] for each stale entity
        |
        v
[check_contradictions]
        |
        v
[search_knowledge] + [explore_entity_graph] for queries
```

Claude Desktop sits above all of this, deciding which tools to call and in what order based on your instructions. Your Python server provides the tools — Claude provides the reasoning about when and how to use them.

---

## Next Steps

### Immediate Improvements

**Add rate limiting:** Production scrapers need delays between requests to avoid being blocked. Add `asyncio.sleep(1)` between `fetch_static` calls, or use `httpx`'s built-in rate limiting features.

**Add a vector similarity search:** SQLite FTS5 is fast for keyword search but misses semantic similarity. Install `sentence-transformers` and store embedding vectors in a separate table. Tools like `chromadb` or `qdrant` provide vector search at no extra cost for small datasets.

**Add Obsidian plugin integration:** The Obsidian Local REST API plugin exposes an HTTP API for creating and reading notes programmatically. You can make your MCP tools write directly to an open Obsidian vault via HTTP instead of through the filesystem.

### Professional-Grade Features

**BrightData MCP:** BrightData provides a managed MCP server with residential proxy rotation, CAPTCHA solving, and structured data extraction for hundreds of specific websites (Amazon, LinkedIn, Twitter). It replaces the Playwright tier for sites that actively block scrapers. See their MCP documentation at brightdata.com/mcp.

**Scheduled autonomous runs:** Use the `schedule` library or a system cron job to run `lint_wiki` + `update_stale_page` on a timer — for example, every Sunday morning. The event log gives you a full record of what was updated.

**Multi-agent expansion:** Instead of one `server.py`, split into specialized MCP servers: one for scraping, one for extraction, one for wiki management. Claude can coordinate multiple servers in the same conversation.

**Export to other formats:** Add tools to export the SQLite knowledge base to Neo4j (graph database), CSV (for spreadsheet analysis), or a REST API endpoint that other applications can query.

### Resources

- FastMCP documentation: https://github.com/jlowin/fastmcp
- MCP specification: https://modelcontextprotocol.io
- Instructor documentation: https://python.useinstructor.com
- LiteLLM provider list: https://docs.litellm.ai/docs/providers
- Trafilatura documentation: https://trafilatura.readthedocs.io
- Obsidian graph view guide: https://help.obsidian.md/Plugins/Graph+view
- BrightData MCP: https://brightdata.com/products/scraping-browser/mcp

---

*This guide was designed to be the only resource you need to go from zero to a working autonomous knowledge base. If you get stuck on any step, re-read the "Common Errors and Fixes" section for that phase first, then check the linked documentation for the specific library that is giving you trouble.*
