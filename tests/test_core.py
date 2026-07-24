import os

from jobsearch.config import load_config
from jobsearch.models import Job
from jobsearch.storage import Store


def test_merge_published_unions_and_drops(tmp_path):
    import json as _json
    from datetime import date, timedelta

    from jobsearch.cli import _merge_published

    today = date.today().isoformat()
    old = (date.today() - timedelta(days=30)).isoformat()
    path = tmp_path / "jobs.json"
    path.write_text(_json.dumps([
        {"fingerprint": "A", "score": 80, "posted_at": today},   # keep (refreshed)
        {"fingerprint": "B", "score": 70, "posted_at": old},     # drop: expired
        {"fingerprint": "C", "score": 60, "posted_at": today},   # drop: rejected
    ]))
    new = [
        {"fingerprint": "D", "score": 50, "posted_at": today},   # add
        {"fingerprint": "A", "score": 85, "posted_at": today},   # supersede existing A
    ]
    merged = _merge_published(new, path, max_age_days=7, suppressed={"C"})
    by_fp = {r["fingerprint"]: r["score"] for r in merged}
    assert set(by_fp) == {"A", "D"}
    assert by_fp["A"] == 85  # new copy wins


def test_parse_date_handles_seconds_and_milliseconds():
    from jobsearch.sources.base import parse_date

    secs = parse_date(1751130000)
    millis = parse_date(1751130000000)
    assert secs is not None and millis is not None
    assert secs.year == millis.year == 2025


def test_all_expected_sources_are_registered():
    from jobsearch.sources import REGISTRY

    expected = {
        "remoteok", "remotive", "arbeitnow", "jobicy", "adzuna", "jsearch",
        "jooble", "careerjet", "himalayas", "themuse", "greenhouse", "lever",
        "ashby", "smartrecruiters", "recruitee", "workable", "rss", "jobspy",
    }
    assert expected.issubset(set(REGISTRY))
    for fn in REGISTRY.values():
        assert callable(fn)


def test_source_readiness_reports_missing_keys():
    from jobsearch.cli import _source_readiness

    assert _source_readiness("remoteok", {})[0] is True          # keyless
    assert _source_readiness("himalayas", {})[0] is True         # keyless
    assert _source_readiness("jsearch", {"api_key": ""})[0] is False
    assert _source_readiness("jsearch", {"api_key": "x"})[0] is True
    assert _source_readiness("careerjet", {})[0] is False
    assert _source_readiness("adzuna", {"app_id": "a", "app_key": "b"})[0] is True
    assert _source_readiness("lever", {"companies": ["lyrahealth"]})[0] is True
    assert _source_readiness("ashby", {"orgs": []})[0] is False


def test_fingerprint_dedupes_across_sources():
    a = Job(source="linkedin", title="Counsellor", company="Amaha", url="u1", location="Bangalore")
    b = Job(source="naukri", title="counsellor", company="amaha", url="u2", location="bangalore")
    assert a.fingerprint == b.fingerprint


def test_fingerprint_differs_for_different_roles():
    a = Job(source="s", title="Counsellor", company="Amaha", url="u1", location="Bangalore")
    b = Job(source="s", title="Psychologist", company="Amaha", url="u1", location="Bangalore")
    assert a.fingerprint != b.fingerprint


def test_store_upsert_counts_new_then_seen(tmp_path):
    db = tmp_path / "jobs.db"
    job = Job(source="s", title="Counsellor", company="C", url="u", location="India", score=30)
    with Store(db) as store:
        new1, seen1 = store.upsert([job])
        new2, seen2 = store.upsert([job])
    assert (new1, seen1) == (1, 0)
    assert (new2, seen2) == (0, 1)


def test_decision_reason_persists_and_clear_hidden(tmp_path):
    from jobsearch.storage import Store

    db = tmp_path / "jobs.db"
    with Store(db) as store:
        store.set_decision("j1", {"hidden": True, "reason": "  requires 5+ yrs  "})
        store.set_decision("j2", {"applied": True, "hidden": True, "reason": "wrong city"})
        d = store.get_decisions()
        assert d["j1"]["hidden"] is True
        assert d["j1"]["reason"] == "requires 5+ yrs"  # trimmed

        cleared = store.clear_hidden()
        assert cleared == 2
        d2 = store.get_decisions()
        # j1 was only hidden -> row removed; j2 keeps applied but loses hidden/reason
        assert "j1" not in d2
        assert d2["j2"]["applied"] is True
        assert d2["j2"]["hidden"] is False
        assert d2["j2"]["reason"] == ""
        # Cleared jobs are recorded as feedback so future runs suppress them.
        assert store.get_suppressed_ids() == {"j1", "j2"}


def test_open_decision_store_defaults_to_sqlite(tmp_path, monkeypatch):
    from jobsearch.decisions import open_decision_store
    from jobsearch.storage import Store

    monkeypatch.delenv("TURSO_DATABASE_URL", raising=False)
    monkeypatch.delenv("TURSO_AUTH_TOKEN", raising=False)
    with open_decision_store(tmp_path / "jobs.db") as ds:
        assert isinstance(ds, Store)


def test_turso_store_builds_and_parses_requests(monkeypatch):
    import jobsearch.decisions as d

    calls = []

    class _Resp:
        def raise_for_status(self):
            pass

        def json(self):
            # Return a row for the SELECT in set_decision's read-back; empty otherwise.
            return {"results": [{"type": "ok", "response": {"result": {"cols": [], "rows": []}}},
                                 {"type": "ok", "response": {}}]}

    def fake_post(endpoint, headers=None, json=None, timeout=None):
        calls.append((endpoint, headers, json))
        return _Resp()

    import requests
    monkeypatch.setattr(requests, "post", fake_post)

    store = d.TursoStore("libsql://mydb-org.turso.io", "tok")
    assert store.endpoint == "https://mydb-org.turso.io/v2/pipeline"
    store.set_decision("abc", {"applied": True})
    # Auth header + pipeline structure used.
    assert calls[-1][1]["Authorization"] == "Bearer tok"
    assert calls[-1][2]["requests"][0]["type"] == "execute"


def test_store_query_filters_by_score(tmp_path):
    db = tmp_path / "jobs.db"
    jobs = [
        Job(source="s", title="A", company="C", url="u1", location="India", score=50),
        Job(source="s", title="B", company="C", url="u2", location="India", score=10),
    ]
    with Store(db) as store:
        store.upsert(jobs)
        rows = store.query(min_score=20)
    assert len(rows) == 1
    assert rows[0]["title"] == "A"


def test_env_default_syntax(tmp_path, monkeypatch):
    monkeypatch.delenv("SOME_KEY", raising=False)
    cfg_file = tmp_path / "c.yaml"
    cfg_file.write_text(
        "profile: {}\n"
        "search: {keyword_clusters: {c: [x]}, locations: [India]}\n"
        "sources:\n"
        "  adzuna: {enabled: true, app_id: '${SOME_KEY:-committed_default}'}\n"
    )
    # Falls back to committed default when env var is unset.
    assert load_config(cfg_file).source_config("adzuna")["app_id"] == "committed_default"
    # Env var overrides the default.
    monkeypatch.setenv("SOME_KEY", "override")
    assert load_config(cfg_file).source_config("adzuna")["app_id"] == "override"


def test_jooble_bails_out_after_first_auth_failure(monkeypatch):
    import requests

    import jobsearch.sources.jooble as jooble
    from jobsearch.config import SearchConfig

    calls = []

    class _Resp:
        status_code = 403

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append(url)
        return _Resp()

    monkeypatch.setattr(requests, "post", fake_post)

    search = SearchConfig(keyword_clusters={"c": ["counsellor"]}, locations=["India"])
    jobs = jooble.fetch(search, {
        "api_key": "bad-key",
        "locations": ["Bangalore, India", "Delhi, India"],
        "queries": ["counsellor", "psychologist"],
    })
    assert jobs == []
    assert len(calls) == 1  # stopped instead of repeating the failure for every combo


def test_load_config_expands_env(tmp_path, monkeypatch):
    monkeypatch.setenv("MY_KEY", "secret123")
    cfg_file = tmp_path / "c.yaml"
    cfg_file.write_text(
        "profile: {name: Test}\n"
        "search:\n"
        "  keyword_clusters: {clinical: [counsellor]}\n"
        "  locations: [India]\n"
        "sources:\n"
        "  adzuna: {enabled: true, app_key: '${MY_KEY}'}\n"
    )
    cfg = load_config(cfg_file)
    assert cfg.source_config("adzuna")["app_key"] == "secret123"
    assert cfg.source_enabled("adzuna")
