from jobsearch.config import SearchConfig
from jobsearch.sources import rss


class _Resp:
    def __init__(self, content):
        self.content = content

    def json(self):
        return {}


RSS_XML = b"""<?xml version="1.0"?>
<rss version="2.0"><channel>
  <item>
    <title>Counsellor - Mental Health NGO</title>
    <link>https://ngo.example/jobs/1</link>
    <description>Provide counselling support.</description>
    <pubDate>Tue, 15 Jul 2026 10:00:00 GMT</pubDate>
    <location>Bengaluru, India</location>
  </item>
</channel></rss>"""


def test_rss_parses_items(monkeypatch):
    monkeypatch.setattr(rss, "http_get", lambda url, headers=None: _Resp(RSS_XML))
    jobs = rss.fetch(SearchConfig(), {"feeds": [{"url": "https://ngo.example/f.rss", "label": "ngo"}]})
    assert len(jobs) == 1
    j = jobs[0]
    assert j.title == "Counsellor - Mental Health NGO"
    assert j.url == "https://ngo.example/jobs/1"
    assert j.location == "Bengaluru, India"
    assert j.source == "rss:ngo"
    assert j.posted_at is not None


def test_rss_empty_feeds():
    assert rss.fetch(SearchConfig(), {"feeds": []}) == []
