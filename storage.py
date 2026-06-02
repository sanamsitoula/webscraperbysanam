"""
storage.py — the immutable raw layer.

Every page we fetch is written to disk *before* any LLM touches it. This is the
"raw is immutable" rule: raw/ is the source of truth, and we never edit it.

Each fetched page becomes TWO files in raw/, named by the first 16 hex chars of
the SHA-256 of the HTML:

    raw/<slug>.html   the raw HTML, byte-for-byte
    raw/<slug>.json   metadata sidecar: url, timestamp, status, hash, length

Naming by content hash gives us free deduplication: if we fetch the exact same
bytes twice, we compute the same slug and skip re-writing.
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

# raw/ lives next to this file, so the path works no matter where you run from.
RAW_DIR = Path(__file__).parent / "raw"
RAW_DIR.mkdir(exist_ok=True)


def content_hash_of(html: str) -> str:
    """Return the full SHA-256 hex digest of the given HTML string."""
    return hashlib.sha256(html.encode("utf-8")).hexdigest()


def save_raw(url: str, html: str, status: int) -> str:
    """
    Save raw HTML plus a JSON metadata sidecar.

    Returns the full content hash. If identical bytes were already saved, this
    is a no-op (deduplication) and returns the existing hash.
    """
    digest = content_hash_of(html)
    slug = digest[:16]
    html_path = RAW_DIR / f"{slug}.html"
    meta_path = RAW_DIR / f"{slug}.json"

    if html_path.exists():
        return digest  # already stored — dedup

    html_path.write_text(html, encoding="utf-8")
    meta = {
        "url": url,
        "scraped_at": datetime.now(timezone.utc).isoformat(),
        "status_code": status,
        "content_hash": digest,
        "html_length": len(html),
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return digest


def load_raw_html(digest_or_slug: str) -> str:
    """Load previously saved raw HTML by full hash or 16-char slug."""
    slug = digest_or_slug[:16]
    return (RAW_DIR / f"{slug}.html").read_text(encoding="utf-8")


def list_raw() -> list[dict]:
    """Return metadata for every saved raw page, newest first."""
    pages = []
    for meta_file in RAW_DIR.glob("*.json"):
        pages.append(json.loads(meta_file.read_text(encoding="utf-8")))
    pages.sort(key=lambda m: m.get("scraped_at", ""), reverse=True)
    return pages
