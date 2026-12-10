from jobsearch.config import SearchConfig
from jobsearch.sources import jsearch


def test_direct_api_reads_v2_payload_without_legacy_headers(monkeypatch):
    calls = []

    class Response:
        def json(self):
            return {"data": {"jobs": [{
                "job_title": "HR Recruiter",
                "job_apply_link": "https://example.com/opening",
                "job_location": "Delhi, India",
                "job_employment_type": "Full-time",
            }]}}

    def fetch(url, params, headers):
        calls.append((url, params, headers))
        return Response()

    monkeypatch.setattr(jsearch, "http_get", fetch)
    jobs = jsearch.fetch(SearchConfig(), {"direct_api_key": "test", "queries": ["HR Recruiter"], "locations": ["Delhi"]})
    assert jobs[0].employment_type == "Full-time" and jobs[0].location == "Delhi, India"
    assert calls == [(jsearch.DIRECT_API, {"query": "HR Recruiter in Delhi", "num_pages": 1, "country": "in"},
                      {"X-API-Key": "test"})]
