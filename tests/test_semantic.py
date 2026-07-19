from jobsearch import semantic
from jobsearch.models import Job


class _Resp:
    def __init__(self, vectors):
        self._vectors = vectors

    def raise_for_status(self):
        pass

    def json(self):
        return {"data": [{"embedding": v} for v in self._vectors]}


def test_semantic_rerank_sets_score_and_blends(monkeypatch, tmp_path):
    # Query vector [1,0]; job A aligned (high sim), job B orthogonal (0 sim).
    def fake_post(url, headers=None, json=None, timeout=None):
        inputs = json["input"]
        if inputs == [semantic._QUERY] or (len(inputs) == 1 and "Counselling" in inputs[0]):
            return _Resp([[1.0, 0.0]])
        vecs = []
        for text in inputs:
            vecs.append([1.0, 0.0] if "Counsellor" in text else [0.0, 1.0])
        return _Resp(vecs)

    monkeypatch.setattr(semantic.requests, "post", fake_post)

    a = Job(source="s", title="Counsellor", company="c", url="u1", location="Bengaluru", score=50)
    b = Job(source="s", title="Warehouse Picker", company="c", url="u2", location="Bengaluru", score=50)
    ran = semantic.semantic_rerank([a, b], {}, {"api_key": "k", "weight": 0.5}, tmp_path / "sem.json")
    assert ran is True
    assert a.semantic_score == 100 and b.semantic_score == 0
    # Blended: A = 0.5*100 + 0.5*50 = 75 ; B = 0.5*0 + 0.5*50 = 25
    assert a.score == 75 and b.score == 25


def test_semantic_skips_without_key():
    a = Job(source="s", title="Counsellor", company="c", url="u", location="X", score=50)
    assert semantic.semantic_rerank([a], {}, {"api_key": ""}) is False
    assert a.score == 50  # untouched
