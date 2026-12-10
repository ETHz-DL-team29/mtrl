import pytest

from mtrl.scoring.reward import reward


def test_reward():
    assert reward(False, 0.0) == 0.0
    assert reward(True, 0.0) == 1.0
    assert reward(True, 25.0) == 0.0
    assert reward(True, 30.0) == 0.0 and reward(True, -1.0) == 1.0
    assert reward(True, 5.0) == pytest.approx(0.8)


class _FakeScorer:
    def __init__(self):
        self.calls = []

    def metricx(self, srcs, hyps, refs=None):
        self.calls.append(refs)
        return [5.0] * len(hyps)


def test_score_translations_ref_chrf(monkeypatch):
    pytest.importorskip("sacrebleu")
    from mtrl.common.records import Segment
    from mtrl.scoring import reward as R

    monkeypatch.setattr("mtrl.scoring.rule_gate.gate", lambda seg, hyp, ok, lang, **kw: (bool(hyp), "ok" if hyp else "empty"))
    seg = Segment("en-is/x/0", "en-is", "the cat", "köttur")
    items = [(seg, "köttur", True, {}), (seg, "", True, {})]
    sc = _FakeScorer()
    qe = R.score_translations(items, mode="qe", gate_mode="main", scorer=sc)
    both = R.score_translations(items, mode="ref_chrf", gate_mode="main", scorer=sc)
    assert sc.calls == [None, ["köttur"]]
    assert qe[0]["reward"] == pytest.approx(0.8)
    assert both[0]["reward"] == pytest.approx(0.5 * 0.8 + 0.5 * 1.0)   # MetricX 5 -> 0.8, exact match chrF++ 100
    assert both[1]["reward"] == 0.0 and both[1]["metricx"] is None


def test_score_translations_gate_off(monkeypatch):
    from mtrl.common.records import Segment
    from mtrl.scoring import reward as R

    monkeypatch.setattr("mtrl.scoring.rule_gate.gate", lambda seg, hyp, ok, lang, **kw: (hyp == "köttur", "ok" if hyp == "köttur" else "wrong_lang"))
    seg = Segment("en-is/x/0", "en-is", "the cat", "köttur")
    items = [(seg, "köttur", True, {}), (seg, "the cat", True, {}), (seg, "", False, {})]
    out = R.score_translations(items, mode="qe", gate_mode="off", scorer=_FakeScorer())
    assert [o["gate_ok"] for o in out] == [True, False, False]
    assert out[1]["gate_reason"] == "wrong_lang" and out[1]["reward"] == pytest.approx(0.8)   # scored anyway
    assert out[2]["reward"] == 0.0 and out[2]["metricx"] is None                               # unparsed: no score
