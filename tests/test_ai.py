import json

from jobsearch import ai
from jobsearch.models import Job


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return {"choices": [{"message": {"content": json.dumps(self._payload)}}]}


def _jobs():
    return [
        Job(source="s", title="Counselling Psychologist", company="Amaha", url="u1",
            location="Bengaluru", description="Provide therapy to clients."),
        Job(source="s", title="Data Engineer", company="TechCo", url="u2",
            location="Bengaluru", description="Build SQL pipelines."),
    ]


def test_ai_rank_annotates_and_caches(tmp_path, monkeypatch):
    payload = {"results": [
        {"i": 0, "relevant": True, "fit": "High", "reason": "Core counselling role"},
        {"i": 1, "relevant": False, "fit": "Low", "reason": "Technical, out of domain"},
    ]}
    calls = {"n": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls["n"] += 1
        assert headers["Authorization"] == "Bearer testkey"
        return _Resp(payload)

    monkeypatch.setattr(ai.requests, "post", fake_post)

    jobs = _jobs()
    cache = tmp_path / "ai_cache.json"
    ran = ai.ai_rank(jobs, {"headline": "Counselling Psychologist"},
                     {"api_key": "testkey", "model": "gpt-4o-mini"}, cache)
    assert ran is True
    assert jobs[0].ai_fit == "High" and jobs[0].ai_relevant is True
    assert jobs[1].ai_relevant is False and jobs[1].ai_fit == "Low"

    # Second run uses the cache — no further API calls.
    ai.ai_rank(_jobs(), {}, {"api_key": "testkey"}, cache)
    assert calls["n"] == 1


def test_ai_rank_skips_without_key():
    assert ai.ai_rank(_jobs(), {}, {"api_key": ""}) is False


def test_ai_rank_fails_open_on_error(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("api down")

    monkeypatch.setattr(ai.requests, "post", boom)
    jobs = _jobs()
    ai.ai_rank(jobs, {}, {"api_key": "testkey"}, None)
    # No annotations, but jobs are untouched (still relevant by default).
    assert all(j.ai_relevant for j in jobs)
