import pytest

sacrebleu = pytest.importorskip("sacrebleu")

from mtrl.analysis.paired import bleu_stats, corpus_bleu, make_system, mean_metric, paired_bootstrap

HYPS = ["the cat sat on the mat", "a quick brown fox", "hello world again", "nothing matches here"]
REFS = ["the cat sat on a mat", "the quick brown fox jumps", "hello world", "completely different"]


def test_corpus_bleu_matches_sacrebleu():
    assert corpus_bleu(bleu_stats(HYPS, REFS)) == pytest.approx(sacrebleu.corpus_bleu(HYPS, [REFS]).score)


def _run(hyps, comet):
    return {f"x/{k}": {"metrics": {"comet22": c, "chrf": 10.0 * c}, "hyp": h} for k, (h, c) in enumerate(zip(hyps, comet))}


def test_seed_means_and_paired_bootstrap():
    refs = {f"x/{k}": r for k, r in enumerate(REFS)}
    a = make_system("a", [_run(HYPS, [0.5, 0.6, 0.7, 0.8]), _run(HYPS, [0.7, 0.6, 0.5, 0.4])], refs)
    b = make_system("b", [_run(REFS, [0.4, 0.5, 0.6, 0.7])], refs)
    ids = sorted(a.values["comet22"])
    assert a.values["comet22"]["x/0"] == pytest.approx(0.6) and mean_metric(a, "comet22", ids) == pytest.approx(0.6)
    assert mean_metric(b, "bleu", ids) == pytest.approx(100.0)
    d, lo, hi = paired_bootstrap(a, b, "comet22")
    assert d == pytest.approx(0.05) and lo <= d <= hi
    d, lo, hi = paired_bootstrap(a, a, "bleu")
    assert d == lo == hi == 0.0
    d, lo, hi = paired_bootstrap(a, b, "bleu")
    assert d == pytest.approx(corpus_bleu(bleu_stats(HYPS, REFS)) - 100.0) and lo <= d <= hi


def test_missing_metric_drops_segment():
    refs = {f"x/{k}": r for k, r in enumerate(REFS)}
    run = _run(HYPS, [0.5, 0.6, 0.7, 0.8])
    del run["x/3"]["metrics"]["comet22"]
    s = make_system("s", [run], refs)
    assert sorted(s.values["comet22"]) == ["x/0", "x/1", "x/2"] and len(s.values["chrf"]) == 4
