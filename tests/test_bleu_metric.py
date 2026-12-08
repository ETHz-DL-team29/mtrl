import pytest

pytest.importorskip("sacrebleu")

from mtrl.scoring import metrics as M


def test_bleu_registered_and_needs_ref():
    assert M.METRICS["bleu"] is M.bleu
    assert "bleu" in M.NEEDS_REF
    assert M.count_scorer_tokens("bleu", ["a"], ["b"], ["c"]) == 0


def test_sentence_bleu():
    hyps = ["the cat sat on the mat", "a b", "completely different words here"]
    refs = ["the cat sat on the mat", "a b c d", "the cat sat on the mat"]
    v = M.bleu(None, hyps, refs, batch_size=1, env_cfg=None)
    assert v[0] == pytest.approx(100.0)
    assert 0.0 < v[1] < 100.0            # effective order: a 2-token hyp still scores
    assert v[2] == pytest.approx(0.0, abs=1e-6)
