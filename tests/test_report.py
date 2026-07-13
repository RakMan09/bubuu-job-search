import json
import re
from datetime import datetime, timedelta, timezone

from jobsearch import report
from jobsearch.models import Job


def _jobs():
    now = datetime.now(timezone.utc)
    return [
        Job(source="lever:lyrahealth", title="EAP Counsellor", company="Lyra",
            url="https://x/1", location="Bengaluru", score=84,
            matched_clusters=["clinical", "corporate_wellness"],
            posted_at=now - timedelta(days=2), remote=False),
        Job(source="jobspy:indeed", title="Clinical Psychologist", company="Cadabams",
            url="https://x/2", location="KA, IN", score=50,
            matched_clusters=["clinical"], posted_at=now - timedelta(days=20)),
    ]


def test_write_html_embeds_data_and_ui(tmp_path):
    out = tmp_path / "jobs.html"
    report.write_html(_jobs(), out, {"name": "Test User"})
    html = out.read_text()
    # Core UI hooks present.
    for token in ('id="list"', 'id="minScore"', 'id="freshOnly"', 'Not interested', 'const JOBS ='):
        assert token in html
    # Placeholders fully replaced.
    assert "__DATA__" not in html and "__TITLE__" not in html and "__GENERATED__" not in html
    # Job data embedded as valid JSON.
    start = html.index("const JOBS = ") + len("const JOBS = ")
    end = html.index(";\n", start)
    data = json.loads(html[start:end])
    assert len(data) == 2
    assert {d["id"] for d in data} and all("score" in d and "posted" in d for d in data)
    assert data[0]["clusters"] == ["clinical", "corporate_wellness"]


def test_apply_button_does_not_inline_url_into_attribute(tmp_path):
    # Regression: passing the URL inline broke the onclick="" attribute quoting.
    out = tmp_path / "jobs.html"
    report.write_html(_jobs(), out, {"name": "T"})
    html = out.read_text()
    assert "_act.apply('" in html  # apply handler wired
    # It must take only the id — never a second (URL) argument.
    assert re.search(r"_act\.apply\('[^']+'\)", html)
    assert not re.search(r"_act\.apply\('[^']*',", html)
    assert "BY_ID" in html  # url is resolved via lookup, not inlined


def test_write_html_handles_empty(tmp_path):
    out = tmp_path / "empty.html"
    report.write_html([], out, {"name": "X"})
    assert "const JOBS = []" in out.read_text()
