"""Runtime settings, read once from the environment (and a local .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "anthropic"))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "claude-opus-5-5"))
    llm_fallback_model: str = field(default_factory=lambda: os.getenv("LLM_FALLBACK_MODEL", ""))
    adzuna_app_id: str = field(default_factory=lambda: os.getenv("ADZUNA_APP_ID", ""))
    adzuna_app_key: str = field(default_factory=lambda: os.getenv("ADZUNA_APP_KEY", ""))

    # Routing thresholds
    min_postings: int = field(default_factory=lambda: _int("MIN_POSTINGS", 25))
    max_broaden_retries: int = 2  # fixed by the spec: "at most twice"
    max_clarify_rounds: int = 2  # ask, and re-ask once if the answer is still vague
    max_tool_rounds: int = 4  # LLM <-> tool turns per fetch attempt

    # Analysis
    batch_size: int = field(default_factory=lambda: _int("BATCH_SIZE", 40))
    max_postings: int = field(default_factory=lambda: _int("MAX_POSTINGS", 400))
    description_chars: int = 700  # per posting, sent to the LLM

    # Confidence thresholds (justified in docs/WRITEUP.md)
    high_conf_n: int = 30
    medium_conf_n: int = 10


settings = Settings()

_PROVIDER_KEYS = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY", "google_genai": "GOOGLE_API_KEY"}


def missing_keys() -> list[str]:
    """Env vars that must be set before a real run."""
    need = [_PROVIDER_KEYS.get(settings.llm_provider, "")]
    need += ["ADZUNA_APP_ID", "ADZUNA_APP_KEY"]
    return [k for k in need if k and not os.getenv(k)]
