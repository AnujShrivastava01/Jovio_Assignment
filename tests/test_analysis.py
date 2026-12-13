from scout import analysis


def test_annualise_hourly_monthly_daily():
    assert analysis.annualise(40, "USD")[1] == "hourly"
    assert analysis.annualise(40, "USD")[0] == 40 * 2080
    assert analysis.annualise(600, "GBP", "day rate contract")[1] == "daily"
    assert analysis.annualise(60000, "INR")[1] == "monthly"
    assert analysis.annualise(85000, "USD") == (85000, "annual")


def test_predicted_and_missing_salaries_excluded():
    p = {"salary_min": 50000, "salary_max": 70000, "salary_is_predicted": True}
    assert analysis.posting_salary(p, "USD") == (None, "predicted")
    assert analysis.posting_salary({"salary_min": None, "salary_max": None}, "USD") == (None, "missing")
    assert analysis.posting_salary({"salary_min": 50000, "salary_max": None}, "USD") == (50000, "annual")


def test_skill_variants_merged_and_counted_once_per_posting():
    ex = [
        {"posting_id": "a", "skills": ["Postgres", "PostgreSQL", "sql"]},
        {"posting_id": "b", "skills": ["postgresql", "SQL"]},
        {"posting_id": "c", "skills": ["PostgreSQL"]},  # not relevant
    ]
    counts, with_skills = analysis.count_skills(ex, {"a", "b"})
    assert counts["PostgreSQL"] == 2
    assert counts["SQL"] == 2
    assert with_skills == 2


def test_title_matching_and_exclusions():
    assert analysis.title_matches("Senior Data Analyst (SQL)", ["data analyst"], [])
    assert analysis.title_matches("Software Engineers wanted", ["software engineer"], [])
    assert not analysis.title_matches("Civil Engineer", ["engineer"], ["civil"])
    assert not analysis.title_matches("Data Entry Clerk", ["data analyst"], [])


def test_dedupe_by_id_and_repost_key():
    a = {"id": "1", "title": "Data Analyst", "company": "X", "location": "Pune", "description": "SQL role"}
    b = {"id": "2", "title": "Data  Analyst", "company": "x", "location": "pune", "description": "SQL role"}  # repost
    c = {"id": "1", "title": "Other", "company": "Y", "location": "Pune"}                                    # same id
    merged, dropped = analysis.dedupe([a, b, c])
    assert list(merged) == ["1"] and dropped == 2


def test_confidence_thresholds():
    assert analysis.confidence(40) == "High"
    assert analysis.confidence(40, consistent=False) == "Medium"
    assert analysis.confidence(12) == "Medium"
    assert analysis.confidence(5) == "Low"


def test_excerpt_jumps_to_requirements():
    desc = "About us. " * 60 + "Requirements: SQL, Python, Power BI. " + "Benefits. " * 50
    out = analysis.excerpt(desc, 300)
    assert len(out) <= 300 and "Requirements: SQL, Python" in out
    assert analysis.excerpt("short text", 300) == "short text"


def test_percentile():
    assert analysis.percentile([1, 2, 3, 4, 5], 0.5) == 3
    assert analysis.percentile([10, 20], 0.25) == 12.5
