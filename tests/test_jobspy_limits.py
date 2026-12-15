from jobsearch.config import SearchConfig
from jobsearch.sources import jobspy_source


def test_naukri_uses_fewer_calls_and_pauses_when_limited(monkeypatch):
    calls = []

    class Results:
        def __init__(self, boards):
            self.attrs = {"warnings": {"naukri": ["status code 406: rate limited"]}} if "naukri" in boards else {}

        def iterrows(self):
            return iter(())

    def scraper(**kwargs):
        call = (tuple(kwargs["site_name"]), kwargs["search_term"], kwargs["fetch_description"])
        calls.append(call)
        return Results(kwargs["site_name"])

    monkeypatch.setattr(jobspy_source, "_import_jobspy", lambda: scraper)
    monkeypatch.delenv("JOBSEARCH_NO_JOBSPY", raising=False)
    jobs = jobspy_source.fetch(SearchConfig(), {
        "sites": ["indeed", "naukri"],
        "locations": ["Delhi"],
        "queries": ["HR Executive", "Recruiter", "EAP Counsellor"],
        "site_queries": {"naukri": ["Recruiter", "EAP Counsellor"]},
        "summary_only_sites": ["naukri"],
        "stop_on_rate_limit_sites": ["naukri"],
    })
    assert not jobs
    assert calls == [
        (("indeed",), "HR Executive", True),
        (("indeed",), "Recruiter", True),
        (("naukri",), "Recruiter", False),
        (("indeed",), "EAP Counsellor", True),
    ]


def test_linkedin_gets_more_results_and_its_native_remote_filter(monkeypatch):
    calls = []

    class Results:
        def __init__(self, limited):
            self.attrs = {"warnings": {"linkedin": ["HTTP 429"]}} if limited else {}

        def iterrows(self):
            return iter(())

    def scraper(**kwargs):
        boards = tuple(kwargs["site_name"])
        calls.append((boards, kwargs["location"], kwargs["results_wanted"], kwargs["is_remote"]))
        return Results(boards == ("linkedin",) and kwargs["location"] == "Delhi")

    monkeypatch.setattr(jobspy_source, "_import_jobspy", lambda: scraper)
    monkeypatch.delenv("JOBSEARCH_NO_JOBSPY", raising=False)
    jobspy_source.fetch(SearchConfig(), {
        "sites": ["linkedin", "indeed", "naukri"],
        "locations": ["Delhi", "Noida"],
        "queries": ["HR Executive"],
        "remote_queries": ["remote HR"],
        "results_wanted": 12,
        "site_results_wanted": {"linkedin": 20, "naukri": 6},
        "linkedin_remote_filter": True,
        "stop_on_rate_limit_sites": ["linkedin", "naukri"],
        "summary_only_sites": ["naukri"],
    })

    assert calls == [
        (("linkedin",), "India", 20, True),
        (("indeed",), "India", 12, False),
        (("naukri",), "India", 6, False),
        (("linkedin",), "Delhi", 20, False),
        (("indeed",), "Delhi", 12, False),
        (("naukri",), "Delhi", 6, False),
        (("indeed",), "Noida", 12, False),
        (("naukri",), "Noida", 6, False),
    ]
