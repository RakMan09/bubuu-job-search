import requests

from jobsearch import verify
from jobsearch.models import Job


class _Resp:
    def __init__(self, status):
        self.status_code = status


def test_verify_marks_dead_and_live(monkeypatch):
    def fake_head(url, **kwargs):
        if "dead" in url:
            return _Resp(404)
        if "blocked" in url:
            return _Resp(403)
        if "boom" in url:
            raise requests.exceptions.ConnectionError()
        return _Resp(200)

    monkeypatch.setattr(verify.requests, "head", fake_head)

    jobs = [
        Job(source="s", title="a", company="c", url="https://x/live"),
        Job(source="s", title="b", company="c", url="https://x/dead"),
        Job(source="s", title="c", company="c", url="https://x/blocked"),
        Job(source="s", title="d", company="c", url="https://x/boom"),
    ]
    checked, dead = verify.verify_links(jobs, max_workers=4, timeout=2)
    by_url = {j.url: j.link_ok for j in jobs}
    assert checked == 4
    assert by_url["https://x/live"] is True
    assert by_url["https://x/dead"] is False        # 404 -> dead
    assert by_url["https://x/blocked"] is None       # 403 -> unverified (kept)
    assert by_url["https://x/boom"] is False          # connection error -> dead
    assert dead == 2
