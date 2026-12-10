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
