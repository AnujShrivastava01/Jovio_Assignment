"""Bits shared by every jobs provider: errors, countries, currencies, HTTP retries."""

from __future__ import annotations

import html
import re
import time
from typing import Any

import httpx


class JobsAPIError(RuntimeError):
    """Raised when a jobs API fails after all retries (or is misconfigured)."""


COUNTRY_CURRENCY = {
    "gb": "GBP", "us": "USD", "at": "EUR", "au": "AUD", "be": "EUR", "br": "BRL",
    "ca": "CAD", "ch": "CHF", "de": "EUR", "es": "EUR", "fr": "EUR", "in": "INR",
    "it": "EUR", "mx": "MXN", "nl": "EUR", "nz": "NZD", "pl": "PLN", "sg": "SGD",
    "za": "ZAR", "ie": "EUR", "pt": "EUR", "fi": "EUR", "gr": "EUR", "se": "SEK",
    "no": "NOK", "dk": "DKK", "ae": "AED", "sa": "SAR", "jp": "JPY", "kr": "KRW",
    "hk": "HKD", "my": "MYR", "ph": "PHP", "id": "IDR", "th": "THB", "vn": "VND",
    "cn": "CNY", "tw": "TWD", "il": "ILS", "tr": "TRY", "eg": "EGP", "ng": "NGN",
    "ke": "KES", "ar": "ARS", "cl": "CLP", "co": "COP", "pe": "PEN", "cz": "CZK",
    "hu": "HUF", "ro": "RON", "pk": "PKR", "bd": "BDT", "lk": "LKR",
}
_ALIASES = {"uk": "gb", "usa": "us", "united states": "us", "india": "in", "england": "gb"}


def normalise_country(code: str | None, supported: set[str] | None = None) -> str:
    """Lower-case two-letter country code; falls back to 'us' if unknown/unsupported."""
    c = (code or "").strip().lower()
    c = _ALIASES.get(c, c)
    ok = supported if supported is not None else set(COUNTRY_CURRENCY)
    return c if c in ok else "us"


_TAG = re.compile(r"<[^>]+>")


def clean(text: Any) -> str:
    return html.unescape(_TAG.sub("", str(text or ""))).strip()


def to_float(v: Any) -> float | None:
    try:
        f = float(v)
        return f if f > 0 else None
    except (TypeError, ValueError):
        return None


def http_get(url: str, params: dict, headers: dict | None = None, attempts: int = 4,
             timeout: float = 30.0, name: str = "Jobs API") -> dict:
    """GET with exponential backoff on 429 / 5xx / network errors."""
    delay = 1.0
    last_err = "unknown error"
    for attempt in range(1, attempts + 1):
        try:
            resp = httpx.get(url, params=params, headers=headers, timeout=timeout)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (401, 403):
                raise JobsAPIError(f"{name} rejected the credentials or plan (HTTP {resp.status_code}).")
            if resp.status_code in (400, 404):
                raise JobsAPIError(f"{name} rejected the request (HTTP {resp.status_code}): {resp.text[:200]}")
            last_err = f"HTTP {resp.status_code}"
            if resp.status_code == 429:
                retry_after = resp.headers.get("retry-after")
                if retry_after and retry_after.isdigit():
                    delay = max(delay, float(retry_after))
        except (httpx.TimeoutException, httpx.TransportError) as e:
            last_err = f"{type(e).__name__}: {e}"
        except ValueError as e:  # bad JSON
            last_err = f"invalid JSON: {e}"
        if attempt < attempts:
            time.sleep(min(delay, 10))
            delay *= 2
    raise JobsAPIError(f"{name} request failed after {attempts} attempts ({last_err}).")
