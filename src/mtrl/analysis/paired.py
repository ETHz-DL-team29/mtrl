"""Paired comparison of evaluated systems on the same segments (#9 reporting protocol).

A system is one or more runs (seeds) scored on the same segments. Segment-level metrics
(COMET-22, COMETKiwi22, MetricX-ref, sentence chrF++) are averaged over the seeds per segment,
then over segments. BLEU is corpus BLEU (sacrebleu defaults) from the summed n-gram statistics,
averaged over the seeds. Differences between two systems use a paired bootstrap over segments:
the same resampled segment ids for both systems and every seed.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

SEGMENT_METRICS = ("comet22", "cometkiwi22", "metricx24_ref", "metricx24_qe", "chrf")


@dataclass
class System:
    """values[metric][seg_id]: seed mean of the segment score; bleu_stats[seed][seg_id]: sacrebleu
    sufficient statistics [sys_len, ref_len, correct_1..4, total_1..4] (ints)."""
    name: str
    values: dict
    bleu_stats: list


def bleu_stats(hyps: list[str], refs: list[str]) -> list[list[int]]:
    """Per-segment sufficient statistics, as sacrebleu sums them for corpus BLEU (its own
    extraction, the private `_extract_corpus_statistics`; sacrebleu is pinned at 2.6.0)."""
    from sacrebleu.metrics import BLEU

    return [list(map(int, st)) for st in BLEU()._extract_corpus_statistics(hyps, [refs])]


def corpus_bleu(stats: list[list[int]]) -> float:
    from sacrebleu.metrics import BLEU

    tot = [sum(col) for col in zip(*stats)]
    return BLEU.compute_bleu(tot[2:6], tot[6:10], tot[0], tot[1]).score


def make_system(name: str, seeds: list[dict], refs: dict[str, str]) -> System:
    """seeds: one {seg_id: {"metrics": {...}, "hyp": str}} per run. Only segments every seed has
    are kept; BLEU only where a reference exists."""
    ids = set.intersection(*(set(s) for s in seeds))
    values = {}
    for m in SEGMENT_METRICS:
        vals = {i: [s[i]["metrics"].get(m) for s in seeds] for i in ids}
        values[m] = {i: sum(v) / len(v) for i, v in vals.items() if None not in v}
    with_ref = sorted(i for i in ids if refs.get(i))
    stats = [dict(zip(with_ref, bleu_stats([s[i]["hyp"] for i in with_ref], [refs[i] for i in with_ref])))
             for s in seeds]
    return System(name, values, stats)


def mean_metric(sys: System, metric: str, ids) -> float:
    if metric == "bleu":
        return sum(corpus_bleu([st[i] for i in ids]) for st in sys.bleu_stats) / len(sys.bleu_stats)
    return sum(sys.values[metric][i] for i in ids) / len(ids)


def common_ids(a: System, b: System, metric: str) -> list[str]:
    if metric == "bleu":
        return sorted(set(a.bleu_stats[0]) & set(b.bleu_stats[0]))
    return sorted(set(a.values[metric]) & set(b.values[metric]))


def paired_bootstrap(a: System, b: System, metric: str, n: int = 1000, seed: int = 0) -> tuple[float, float, float]:
    """(mean(a) - mean(b), 2.5 % and 97.5 % bootstrap quantiles) on the segments both have."""
    ids = common_ids(a, b, metric)
    if metric == "bleu":
        def stat(sample):
            return mean_metric(a, "bleu", sample) - mean_metric(b, "bleu", sample)
    else:
        d = {i: a.values[metric][i] - b.values[metric][i] for i in ids}

        def stat(sample):
            return sum(d[i] for i in sample) / len(sample)
    rng = random.Random(seed)
    boot = sorted(stat(rng.choices(ids, k=len(ids))) for _ in range(n))
    return stat(ids), boot[int(0.025 * n)], boot[int(0.975 * n)]
