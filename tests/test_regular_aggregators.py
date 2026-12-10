from pathlib import Path

from jobsearch.cli import REGISTRY, _fetch_all
from jobsearch.config import load_config
from jobsearch.hr import evaluate, normalize_feed, preserve_details
from jobsearch.models import Job

CONFIG = Path(__file__).resolve().parents[1] / "config.yaml"


def test_default_refresh_calls_both_aggregators_each_run(monkeypatch):
    config = load_config(CONFIG)
    calls = []

    def fetcher(name):
        def fetch(search, source_config):
            calls.append(name)
            return []
        return fetch

    for name in REGISTRY:
        monkeypatch.setitem(REGISTRY, name, fetcher(name))

    _fetch_all(config)
    _fetch_all(config)
    assert calls.count("jooble") == 2
    assert calls.count("adzuna") == 2
    assert "jsearch" not in calls


def test_adzuna_attribution_survives_merges_and_saved_feeds():
    config = load_config(CONFIG)
    ad = evaluate(Job("adzuna", "HR Recruiter", "Employer", "https://www.adzuna.in/details/111",
                      "Delhi", "Take-home INR 45,000 per month."), config)
    direct = evaluate(Job("lever:test", "HR Recruiter", "Employer", "https://jobs.lever.co/test/abc",
                          "Delhi", "Monday to Friday."), config)
    assert ad["adzuna_attribution"]
    assert not direct["adzuna_attribution"]

    merged = preserve_details(direct, ad, config)
    assert merged["source"] == "lever:test"
    assert merged["adzuna_attribution"]
    assert merged["evidence"]["pay"]["url"] == ad["url"]

    del ad["adzuna_attribution"]
    assert normalize_feed({"jobs": [ad]}, config)["jobs"][0]["adzuna_attribution"]
