"""
extractor.py — the multi-LLM structured extraction layer.

One function, `extract_structured()`, turns clean text into a validated Pydantic
object. It works across providers because we go through LiteLLM (one API for
Claude, Gemini, and local Ollama) wrapped by Instructor (which enforces the
schema and retries on invalid output).

TIERS (pick per task — cheap for bulk, smart for hard pages):
  fast   -> Claude Haiku   (cheap, quick, great for routine extraction)
  smart  -> Claude Sonnet  (best quality, use for messy/important pages)
  google -> Gemini Flash   (backup provider / cross-check)
  local  -> Ollama llama3  (free, offline, no API key needed)

API keys are read from environment variables by LiteLLM automatically:
  ANTHROPIC_API_KEY, GEMINI_API_KEY. Load them from .env via python-dotenv.
"""

import os
from pathlib import Path
from typing import TypeVar

import instructor
import litellm
from dotenv import load_dotenv
from pydantic import BaseModel

# Load .env from THIS file's directory using an absolute path, and override any
# stale/empty value already in the environment. Relying on the bare load_dotenv()
# default proved unreliable when the server is launched from another working
# directory (e.g. by Claude Desktop), so we anchor it explicitly. See BUILD_LOG.
_ENV_PATH = Path(__file__).parent / ".env"
load_dotenv(_ENV_PATH, override=True)

# Silence LiteLLM's chatty startup logging; keep our own logs clean.
litellm.suppress_debug_info = True

# Which local Ollama model to use. Override with OLLAMA_MODEL in .env.
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:1b")

# Map friendly tier names to LiteLLM model strings.
# Note: we use the `ollama_chat/` provider (not `ollama/`) because it has better
# tool / structured-output support, which Instructor relies on.
TIER_MODELS: dict[str, str] = {
    "fast": "anthropic/claude-haiku-4-5-20251001",
    "smart": "anthropic/claude-sonnet-4-6",
    "google": "gemini/gemini-2.0-flash",
    "local": f"ollama_chat/{OLLAMA_MODEL}",
}

# LiteLLM's native ollama provider wants the bare host, NOT the OpenAI-style
# `/v1` path. We accept either form in .env and strip a trailing `/v1`.
_raw_base = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_BASE_URL = _raw_base.removesuffix("/v1").rstrip("/")

# Two Instructor clients wrapping LiteLLM:
#   _client_tools  uses tool-calling mode (great for Claude/Gemini).
#   _client_json   uses JSON mode — more reliable for small local models that
#                  struggle to nest tool-call arguments correctly.
_client_tools = instructor.from_litellm(litellm.completion)
_client_json = instructor.from_litellm(litellm.completion, mode=instructor.Mode.JSON)

T = TypeVar("T", bound=BaseModel)


def extract_structured(
    text: str,
    schema: type[T],
    prompt: str,
    tier: str = "fast",
    max_retries: int = 2,
) -> T:
    """
    Extract a `schema` instance from `text` using the chosen `tier`.

    `prompt` is the extraction instruction (what to pull out). The page text is
    sent as the user message. Instructor guarantees the return value validates
    against `schema`, retrying up to `max_retries` times on a bad response.
    """
    model = TIER_MODELS.get(tier)
    if model is None:
        raise ValueError(
            f"Unknown tier '{tier}'. Choose one of: {', '.join(TIER_MODELS)}"
        )

    kwargs: dict = {
        "model": model,
        "response_model": schema,
        "max_retries": max_retries,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": text[:12000]},  # cap input tokens
        ],
    }
    # Ollama needs its base URL passed explicitly, and JSON mode for reliability.
    if tier == "local":
        kwargs["api_base"] = OLLAMA_BASE_URL
        return _client_json.chat.completions.create(**kwargs)

    return _client_tools.chat.completions.create(**kwargs)
