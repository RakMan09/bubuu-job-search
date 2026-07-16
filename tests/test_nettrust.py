import jobsearch.nettrust as nt
from jobsearch.sources import base


def test_enable_system_trust_is_noop_without_env(monkeypatch):
    monkeypatch.delenv("JOBSEARCH_SYSTEM_CERTS", raising=False)
    monkeypatch.setattr(nt, "_INJECTED", False)
    monkeypatch.setattr(nt, "_FAILED", False)
    assert nt.enable_system_trust() is False


def test_http_get_recovers_from_ssl_error(monkeypatch):
    # First request raises a TLS cert error; after "enabling" the OS trust store
    # the retry succeeds. We stub _inject so no real ssl patching happens.
    calls = {"n": 0}

    class _Resp:
        status_code = 200

    def fake_get(url, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise base.requests.exceptions.SSLError("CERTIFICATE_VERIFY_FAILED")
        return _Resp()

    monkeypatch.setattr(base.requests, "get", fake_get)
    monkeypatch.setattr(nt, "_INJECTED", False)
    monkeypatch.setattr(nt, "_FAILED", False)
    monkeypatch.delenv("JOBSEARCH_NO_SYSTEM_CERTS", raising=False)
    monkeypatch.setattr(nt, "_inject", lambda: True)  # pretend truststore enabled

    resp = base.http_get("https://example.test/api")
    assert resp is not None
    assert calls["n"] == 2  # failed once, retried once


def test_http_get_gives_up_when_recovery_unavailable(monkeypatch):
    def fake_get(url, **kwargs):
        raise base.requests.exceptions.SSLError("CERTIFICATE_VERIFY_FAILED")

    monkeypatch.setattr(base.requests, "get", fake_get)
    monkeypatch.setattr(nt, "_INJECTED", False)
    monkeypatch.setattr(nt, "_FAILED", False)
    monkeypatch.setenv("JOBSEARCH_NO_SYSTEM_CERTS", "1")  # recovery disabled

    assert base.http_get("https://example.test/api") is None
