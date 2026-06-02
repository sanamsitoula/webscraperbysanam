"""
scraper.py — the acquisition layer.

Two ways to fetch a page:

  fetch_static(url)  -> fast path. httpx downloads the HTML, BeautifulSoup just
                        confirms it parsed. Use for normal server-rendered pages.

  fetch_js(url)      -> slow path. Playwright drives a real headless Chromium so
                        JavaScript runs before we read the DOM. Use only when the
                        static fetch comes back empty or missing content.

And one cleaner:

  extract_main_text(html) -> uses trafilatura to strip nav/ads/footers and return
                             just the readable article text.

All network functions are async because httpx and Playwright are async-native and
fastmcp tools can be async too.
"""

import asyncio

import httpx
import trafilatura
from bs4 import BeautifulSoup

# A real-ish User-Agent avoids the laziest bot blocks. Be a polite citizen.
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36 web-wiki-bot/0.1"
    )
}

REQUEST_TIMEOUT = 30.0  # seconds


async def fetch_static(url: str) -> tuple[str, int]:
    """
    Fetch a URL with httpx (no JavaScript). Returns (html, status_code).

    Raises httpx.HTTPError on network failure. We still parse with BeautifulSoup
    so a malformed page fails loudly here rather than deep in extraction.
    """
    async with httpx.AsyncClient(
        headers=DEFAULT_HEADERS,
        timeout=REQUEST_TIMEOUT,
        follow_redirects=True,
    ) as client:
        resp = await client.get(url)
        html = resp.text
        # Parse to validate it is real HTML; the soup itself is discarded here.
        BeautifulSoup(html, "lxml")
        return html, resp.status_code


async def fetch_js(url: str) -> tuple[str, int]:
    """
    Fetch a URL with a real headless browser (Playwright + Chromium).

    Use this when fetch_static returns near-empty HTML — i.e. the page builds its
    content with JavaScript after load. Returns (rendered_html, status_code).
    """
    # Imported lazily so the module still imports if the browser isn't installed.
    from playwright.async_api import async_playwright

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page(extra_http_headers=DEFAULT_HEADERS)
            response = await page.goto(url, wait_until="networkidle", timeout=60000)
            html = await page.content()
            status = response.status if response else 0
            return html, status
        finally:
            await browser.close()


def extract_main_text(html: str) -> str | None:
    """
    Strip boilerplate and return clean article text, or None if nothing readable.

    trafilatura handles nav bars, ads, sidebars and footers for us — no manual
    CSS selectors needed.
    """
    return trafilatura.extract(html, include_comments=False, include_tables=True)


# Allow quick manual testing: `python scraper.py https://example.com`
if __name__ == "__main__":
    import sys

    target = sys.argv[1] if len(sys.argv) > 1 else "https://example.com"

    async def _demo() -> None:
        html, status = await fetch_static(target)
        text = extract_main_text(html)
        print(f"status={status} html_len={len(html)} text_len={len(text or '')}")
        print((text or "")[:300])

    asyncio.run(_demo())
