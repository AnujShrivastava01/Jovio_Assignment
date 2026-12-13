"""Pick the jobs provider set in JOBS_PROVIDER (jsearch or adzuna)."""

from __future__ import annotations

from . import adzuna, jsearch
from .config import settings
from .jobs_common import COUNTRY_CURRENCY, JobsAPIError, normalise_country  # noqa: F401

PROVIDERS = {"jsearch": jsearch, "adzuna": adzuna}


def provider_name() -> str:
    return settings.jobs_provider if settings.jobs_provider in PROVIDERS else "jsearch"


def supported_country(code: str | None) -> str:
    if provider_name() == "adzuna":
        return normalise_country(code, adzuna.SUPPORTED_COUNTRIES)
    return normalise_country(code)


def search(what: str, where: str = "", country: str = "us", max_days_old: int = 30,
           pages: int = 2) -> tuple[int | None, list[dict]]:
    """Search the configured provider. Returns (total matches if known, postings)."""
    return PROVIDERS[provider_name()].search(what, where, country, max_days_old, pages)
