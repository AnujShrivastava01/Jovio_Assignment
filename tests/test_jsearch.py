"""JSearch client tests with a fake HTTP layer (no network)."""

from dataclasses import replace

import pytest

from scout import jsearch
from scout.jobs_common import JobsAPIError


def use_key(monkeypatch, key):
    monkeypatch.setattr(jsearch, "settings", replace(jsearch.settings, jsearch_api_key=key))

RAW = {
    "job_id": "abc123",
    "job_title": "Data Analyst",
    "employer_name": "Acme Analytics",
    "job_city": "Bengaluru",
    "job_state": "Karnataka",
    "job_country": "IN",
    "job_is_remote": False,
    "job_posted_at_datetime_utc": "2026-12-10T08:00:00.000Z",
    "job_description": "We are hiring. Salary: 8 - 12 LPA. Must know SQL and Power BI.",
    "job_highlights": {"Qualifications": ["3+ years SQL", "Power BI dashboards"]},
    "job_min_salary": None,
    "job_max_salary": None,
    "job_salary_period": None,
    "job_apply_link": "https://example.com/apply",
}


def test_normalise_posting_maps_fields_and_reads_salary_from_text():
    p = jsearch.normalise_posting(RAW, "q")
    assert p["id"] == "js-abc123"
    assert p["company"] == "Acme Analytics"
    assert p["location"] == "Bengaluru, Karnataka"
    assert p["created"].startswith("2026-12-10")
    assert p["description"].startswith("Qualifications: 3+ years SQL | Power BI dashboards")
    assert (p["salary_min"], p["salary_max"]) == (800000, 1200000)
    assert p["salary_currency"] == "INR" and p["salary_from_text"]


def test_structured_salary_is_annualised_by_period():
    raw = {**RAW, "job_min_salary": 40, "job_max_salary": 50, "job_salary_period": "HOUR",
           "job_salary_currency": "USD", "job_is_remote": True}
    p = jsearch.normalise_posting(raw, "q")
    assert (p["salary_min"], p["salary_max"]) == (40 * 2080, 50 * 2080)
    assert p["salary_period"] == "HOUR" and not p["salary_from_text"]
    assert p["location"].endswith("(remote)")


def test_salary_string_field_is_used():
    raw = {**RAW, "job_description": "No pay info here.", "job_salary_string": "$45K–$60K a year"}
    p = jsearch.normalise_posting(raw, "q")
    assert (p["salary_min"], p["salary_max"], p["salary_currency"]) == (45000, 60000, "USD")


@pytest.mark.parametrize("text,expected", [
    ("Pay: $45 - $55 per hour", (45, 55, "USD", "HOUR")),
    ("£40k – £50k a year", (40000, 50000, "GBP", "YEAR")),
    ("CTC ₹6,00,000 to ₹9,00,000", (600000, 900000, "INR", None)),
    ("Offering 10-14 lakhs per annum", (1000000, 1400000, "INR", "YEAR")),
    ("Competitive salary", None),
])
def test_salary_from_text(text, expected):
    assert jsearch.salary_from_text(text) == expected


def test_date_window():
    assert jsearch.date_window(1) == "today"
    assert jsearch.date_window(7) == "week"
    assert jsearch.date_window(30) == "month"
    assert jsearch.date_window(90) == "all"


def test_search_sends_query_and_caps_pages(monkeypatch):
    use_key(monkeypatch, "test-key")
    seen = {}

    def fake_get(url, params, headers=None, **kw):
        seen.update(url=url, params=params, headers=headers)
        return {"status": "OK", "data": [RAW]}

    monkeypatch.setattr(jsearch, "http_get", fake_get)
    total, posts = jsearch.search("data analyst", "Bangalore", "in", 30, pages=9)
    assert total is None and len(posts) == 1
    assert seen["params"]["query"] == "data analyst in Bangalore"
    assert seen["params"]["country"] == "in"
    assert seen["params"]["date_posted"] == "month"
    assert seen["params"]["num_pages"] == jsearch.settings.jsearch_max_pages  # capped to save quota
    assert seen["headers"]["X-RapidAPI-Host"] == "jsearch.p.rapidapi.com"


def test_search_without_key_raises(monkeypatch):
    use_key(monkeypatch, "")
    with pytest.raises(JobsAPIError):
        jsearch.search("data analyst")


def test_error_status_raises(monkeypatch):
    use_key(monkeypatch, "test-key")
    monkeypatch.setattr(jsearch, "http_get", lambda *a, **k: {"status": "ERROR", "error": "quota"})
    with pytest.raises(JobsAPIError):
        jsearch.search("data analyst")


def test_v5_shape_with_cursor_is_followed(monkeypatch):
    use_key(monkeypatch, "test-key")
    calls = []

    def fake_get(url, params, headers=None, **kw):
        calls.append(dict(params))
        if "cursor" not in params:
            return {"status": "OK", "data": {"jobs": [RAW], "cursor": "next-1"}}
        return {"status": "OK", "data": {"jobs": [{**RAW, "job_id": "xyz"}], "cursor": None}}

    monkeypatch.setattr(jsearch, "http_get", fake_get)
    _, posts = jsearch.search("data analyst", "Bangalore", "in", 30, pages=2)
    assert [p["id"] for p in posts] == ["js-abc123", "js-xyz"]
    assert len(calls) == 2 and calls[1]["cursor"] == "next-1"
