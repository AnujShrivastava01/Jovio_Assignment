"""API tests for the React frontend's backend (offline fakes, no keys)."""

import time

import pytest
from fastapi.testclient import TestClient

from scout import server


@pytest.fixture
def client(fakes, monkeypatch):
    monkeypatch.setattr(server, "missing_keys", lambda: [])
    return TestClient(server.app)


def wait(client, run_id, until=("paused", "done", "error"), timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] in until:
            return run
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def test_clear_request_runs_to_a_brief(client):
    rid = client.post("/api/runs", json={"request": {"role": "Data Analyst", "location": "Bangalore"}}).json()["id"]
    run = wait(client, rid)
    assert run["status"] == "done"
    assert run["brief"]["role"] == "Data Analyst"
    nodes = [s["node"] for s in run["steps"]]
    assert nodes[0] == "intake" and "tools" in nodes and nodes[-1] == "write_brief"


def test_ambiguous_request_pauses_then_resumes(client):
    rid = client.post("/api/runs", json={"request": {"role": "Engineer", "location": "Texas"}}).json()["id"]
    run = wait(client, rid)
    assert run["status"] == "paused" and run["interrupt"]["type"] == "clarify"
    client.post(f"/api/runs/{rid}/resume", json={"value": ["Software engineer", "Austin"]})
    run = wait(client, rid, until=("done", "error"))
    assert run["status"] == "done" and run["brief"]["location"] == "Austin"
    assert run["transcript"][1]["answer"] == ["Software engineer", "Austin"]


def test_resume_when_not_paused_is_rejected(client):
    rid = client.post("/api/runs", json={"request": {"role": "Data Analyst", "location": "Bangalore"}}).json()["id"]
    wait(client, rid)
    assert client.post(f"/api/runs/{rid}/resume", json={"value": "x"}).status_code == 409


def test_empty_role_is_rejected(client):
    assert client.post("/api/runs", json={"request": {"role": "  "}}).status_code == 400


def test_saved_samples_are_listed(client):
    names = [s["name"] for s in client.get("/api/samples").json()]
    assert "02_ambiguous_engineer_texas" in names
    sample = client.get("/api/samples/02_ambiguous_engineer_texas").json()
    assert sample["brief"]["hiring_outlook"]["rating"]
    assert client.get("/api/samples/..%2F.env").status_code == 404


def test_files_outside_the_ui_folder_are_never_served(client):
    for path in ["/..%2F..%2F.env", "/%2E%2E/%2E%2E/.env", "/../../.env", "/api/samples/..%2F.env"]:
        r = client.get(path)
        assert "ANTHROPIC_API_KEY" not in r.text and "JSEARCH_API_KEY" not in r.text
    assert client.get("/api/nope").status_code == 404


def test_access_code_protects_live_runs(client, monkeypatch):
    monkeypatch.setattr(server, "ACCESS_CODE", "secret-123")
    assert client.get("/api/health").json()["access_required"] is True
    body = {"request": {"role": "Data Analyst", "location": "Bangalore"}}
    assert client.post("/api/runs", json=body).status_code == 401
    assert client.post("/api/runs", json=body, headers={"X-Access-Code": "wrong"}).status_code == 401
    assert client.post("/api/runs", json=body, headers={"X-Access-Code": "secret-123"}).status_code == 200
    assert client.get("/api/samples").status_code == 200  # saved briefs stay open
