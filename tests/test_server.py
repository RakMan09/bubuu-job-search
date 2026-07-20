import json

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402


def _make_client(tmp_path, monkeypatch):
    jobs = [
        {"fingerprint": "abc", "title": "EAP Counsellor", "company": "Lyra",
         "location": "Bengaluru", "url": "https://x/1", "source": "lever",
         "salary": "", "remote": False, "posted_at": "2026-07-14",
         "score": 84, "match_level": "High", "rationale": "Good fit",
         "link_ok": True, "matched_clusters": "clinical, corporate_wellness",
         "matched_keywords": "eap counsellor"},
    ]
    jobs_path = tmp_path / "jobs.json"
    jobs_path.write_text(json.dumps(jobs))
    monkeypatch.setenv("JOBSEARCH_CONFIG", str(tmp_path / "nonexistent.yaml"))
    monkeypatch.setenv("JOBSEARCH_JOBS", str(jobs_path))
    monkeypatch.setenv("JOBSEARCH_DB", str(tmp_path / "jobs.db"))
    from jobsearch.server import create_app

    return TestClient(create_app())


def test_index_serves_api_backed_dashboard(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    r = client.get("/")
    assert r.status_code == 200
    assert "window.JOBSEARCH_API" in r.text
    assert "EAP Counsellor" in r.text


def test_jobs_and_decision_roundtrip(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    assert len(client.get("/api/jobs").json()) == 1
    assert client.get("/api/decisions").json() == {}

    r = client.post("/api/decisions/abc", json={"applied": True})
    assert r.json()["applied"] is True
    assert r.json()["appliedAt"]

    decisions = client.get("/api/decisions").json()
    assert decisions["abc"]["applied"] is True

    # Toggle save on, applied stays.
    client.post("/api/decisions/abc", json={"saved": True})
    d = client.get("/api/decisions").json()["abc"]
    assert d["saved"] is True and d["applied"] is True

    # Reset clears everything.
    client.post("/api/decisions/reset")
    assert client.get("/api/decisions").json() == {}


def test_reason_and_clear_hidden(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    r = client.post("/api/decisions/abc", json={"hidden": True, "reason": "requires 5+ yrs"})
    assert r.json()["hidden"] is True
    assert r.json()["reason"] == "requires 5+ yrs"
    assert client.get("/api/decisions").json()["abc"]["reason"] == "requires 5+ yrs"

    r2 = client.post("/api/decisions/clear-hidden")
    assert r2.json()["cleared"] == 1
    assert client.get("/api/decisions").json() == {}


def test_healthz(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json()["jobs"] == 1
    assert r.json()["decision_store_ok"] is True


def test_index_survives_malformed_jobs_file(tmp_path, monkeypatch):
    # A corrupt/oddly-shaped jobs file must not break the page.
    jobs_path = tmp_path / "jobs.json"
    jobs_path.write_text('{"not": "a list"}')   # wrong shape
    monkeypatch.setenv("JOBSEARCH_CONFIG", str(tmp_path / "none.yaml"))
    monkeypatch.setenv("JOBSEARCH_JOBS", str(jobs_path))
    monkeypatch.setenv("JOBSEARCH_DB", str(tmp_path / "jobs.db"))
    from jobsearch.server import create_app

    client = TestClient(create_app())
    assert client.get("/").status_code == 200
    assert client.get("/api/jobs").json() == []


def test_site_stays_up_when_decision_store_fails(tmp_path, monkeypatch):
    # Simulate a Turso outage: the store raises. The page and jobs API must
    # still work; decisions just come back empty and POSTs return 503.
    client = _make_client(tmp_path, monkeypatch)
    import jobsearch.server as server

    def boom(*a, **k):
        raise RuntimeError("turso down")

    monkeypatch.setattr(server, "open_decision_store", boom)

    assert client.get("/").status_code == 200          # dashboard still renders
    assert client.get("/api/jobs").status_code == 200   # listings still work
    assert client.get("/api/decisions").json() == {}    # degrades to empty
    assert client.post("/api/decisions/abc", json={"applied": True}).status_code == 503
    assert client.get("/healthz").json()["decision_store_ok"] is False


def test_jobs_loaded_from_url(tmp_path, monkeypatch):
    import jobsearch.server as server

    remote = [{"fingerprint": "r1", "title": "Remote Counsellor", "company": "X",
               "location": "India", "score": 70, "match_level": "High",
               "region": "Other", "matched_clusters": "clinical"}]

    class _Resp:
        status_code = 200

        def json(self):
            return remote

    monkeypatch.setenv("JOBSEARCH_JOBS_URL", "http://example.test/jobs.json")
    monkeypatch.setenv("JOBSEARCH_CONFIG", str(tmp_path / "none.yaml"))
    monkeypatch.setenv("JOBSEARCH_DB", str(tmp_path / "jobs.db"))
    monkeypatch.setenv("JOBSEARCH_JOBS", str(tmp_path / "local.json"))  # absent

    import requests
    monkeypatch.setattr(requests, "get", lambda *a, **k: _Resp())

    client = TestClient(server.create_app())
    jobs = client.get("/api/jobs").json()
    assert len(jobs) == 1 and jobs[0]["title"] == "Remote Counsellor"
