"""Greedy evaluation of a policy on a segment set (in-training validation and
scripts/eval_adapter.py share this, so the numbers are comparable).

Per segment: gate result, MetricX-QE, reference MetricX and sentence chrF++ (when a
reference exists). Every non-empty output is scored with MetricX, also when it fails the
gate, so `qe_all` shows what a QE-only metric would report (a copied source scores well).
An empty output counts as the worst MetricX score (25) in `qe_all`, and in `metricx_ref`
when the segment has a reference, so producing nothing never improves the means.
Per direction: means of those plus corpus chrF++ and `reward` (gate x (1 - QE/25)).

This is the light evaluation used during training. Full evaluation (COMET-22,
COMETKiwi22) runs on the same outputs with scripts/score.py in the scoring env, from the
Rollout records and score.yaml that scripts/eval_adapter.py writes.
"""
from __future__ import annotations

from collections import defaultdict
from statistics import mean

from mtrl.common.records import direction_of

METRICX_WORST = 25.0


def score_outputs(segs, rollouts, lang_cfgs, *, scorer, lid_model, copy_ratio_max: float = 0.8) -> list[dict]:
    from sacrebleu.metrics import CHRF

    from mtrl.scoring.reward import reward
    from mtrl.scoring.rule_gate import gate, ym_gate

    chrf = CHRF(word_order=2)
    rows = []
    for seg, r, lang in zip(segs, rollouts, lang_cfgs):
        ok, why = gate(seg, r.translation, r.parse_ok, lang, lid_model=lid_model, copy_ratio_max=copy_ratio_max)
        rows.append({"seg_id": seg.seg_id, "direction": seg.direction, "src": seg.src, "ref": seg.ref,
                     "hyp": r.translation, "gate_ok": ok, "gate_reason": why,
                     "ym_gate_ok": ym_gate(seg, r.translation, r.parse_ok, lang)[0],
                     "finish_reason": r.finish_reason, "n_tokens": r.n_translation_tokens,
                     "n_reasoning_tokens": r.n_reasoning_tokens, "reasoning_capped": r.reasoning_capped,
                     "qe": METRICX_WORST, "metricx_ref": METRICX_WORST if seg.ref else None,
                     "chrf": chrf.sentence_score(r.translation, [seg.ref]).score if seg.ref else None})
    idx = [i for i, row in enumerate(rows) if row["hyp"].strip()]
    if idx:
        srcs = [rows[i]["src"] for i in idx]
        hyps = [rows[i]["hyp"] for i in idx]
        for i, v in zip(idx, scorer.metricx(srcs, hyps)):
            rows[i]["qe"] = v
        ref_idx = [i for i in idx if rows[i]["ref"]]
        if ref_idx:
            vals = scorer.metricx([rows[i]["src"] for i in ref_idx], [rows[i]["hyp"] for i in ref_idx],
                                  [rows[i]["ref"] for i in ref_idx])
            for i, v in zip(ref_idx, vals):
                rows[i]["metricx_ref"] = v
    for row in rows:
        row["reward"] = reward(row["gate_ok"], row["qe"])
    return rows


def summarize(rows: list[dict]) -> dict:
    """{direction: {...}, "all": {...}}; "all" averages the per-direction values."""
    from sacrebleu.metrics import CHRF

    def m(xs):
        xs = [x for x in xs if x is not None]
        return round(mean(xs), 4) if xs else None

    by = defaultdict(list)
    for r in rows:
        by[r["direction"]].append(r)
    out = {}
    for d, rs in sorted(by.items()):
        reasons = defaultdict(int)
        for r in rs:
            reasons[r["gate_reason"]] += 1
        with_ref = [r for r in rs if r["ref"]]
        out[d] = {"n": len(rs), "gate_pass": m([float(r["gate_ok"]) for r in rs]),
                  "ym_gate_pass": m([float(r["ym_gate_ok"]) for r in rs]),
                  "qe_all": m([r["qe"] for r in rs]), "metricx_ref": m([r["metricx_ref"] for r in rs]),
                  "reward": m([r["reward"] for r in rs]),
                  "chrf": round(CHRF(word_order=2).corpus_score([r["hyp"] for r in with_ref],
                                                                 [[r["ref"] for r in with_ref]]).score, 2)
                  if with_ref else None,
                  "truncated": m([float(r["finish_reason"] == "length") for r in rs]),
                  "reasoning_capped": m([float(r["reasoning_capped"]) for r in rs]),
                  "gate_reasons": dict(reasons)}
    keys = ["gate_pass", "ym_gate_pass", "qe_all", "metricx_ref", "reward", "chrf", "truncated", "reasoning_capped"]
    out["all"] = {k: m([v[k] for v in out.values()]) for k in keys}
    out["all"]["n"] = len(rows)
    return out


def evaluate(model, tok, segs, lang_cfgs, *, template, thinking, max_new_tokens, batch_size,
             model_name, scorer, lid_model, copy_ratio_max, max_reasoning_tokens=None, sampling=None, decode_kwargs=None,
             doc_split=False):
    """Greedy outputs (or one sample each with `sampling`), scored. Returns (rollouts, rows, summary). The model is put back in
    training mode even when generation fails (eval mode would also switch off gradient
    checkpointing for the rest of the run). With `doc_split` each segment (a WMT26 document) is
    translated sentence by sentence and joined back (mtrl.data.doc_split), each batch of sentences capped at
    min(max_new_tokens, TOKENS_PER_SRC_TOKEN x its longest source + TOKEN_SLACK); scoring is per document."""
    from mtrl.data.doc_split import TOKEN_SLACK, TOKENS_PER_SRC_TOKEN, join_rollouts, split_segments
    from mtrl.generation.hf_generate import generate_greedy

    gen_segs, gen_langs = segs, lang_cfgs
    if doc_split:
        gen_segs, plans = split_segments(segs)
        lang_of = {s.seg_id: lang for s, lang in zip(segs, lang_cfgs)}
        gen_langs = [lang_of[u.seg_id.rsplit("#", 1)[0]] for u in gen_segs]
    was_training = model.training
    model.eval()
    kw = dict(template=template, thinking=thinking, batch_size=batch_size, model_name=model_name,
              max_reasoning_tokens=max_reasoning_tokens, sampling=sampling, decode_kwargs=decode_kwargs)
    try:
        if not doc_split:
            rolls = generate_greedy(model, tok, gen_segs, gen_langs, max_new_tokens=max_new_tokens, **kw)
        else:                 # batches of similar source length, each capped by its longest source
            n_src = [len(tok(u.src, add_special_tokens=False).input_ids) for u in gen_segs]
            order = sorted(range(len(gen_segs)), key=lambda i: n_src[i], reverse=True)
            rolls = [None] * len(gen_segs)
            for b in range(0, len(order), batch_size):
                idx = order[b:b + batch_size]
                cap = min(max_new_tokens, TOKENS_PER_SRC_TOKEN * n_src[idx[0]] + TOKEN_SLACK)
                out = generate_greedy(model, tok, [gen_segs[i] for i in idx], [gen_langs[i] for i in idx],
                                      max_new_tokens=cap, **kw)
                for i, r in zip(idx, out):
                    rolls[i] = r
    finally:
        if was_training:
            model.train()
    if doc_split:
        rolls = join_rollouts(segs, plans, rolls)
    rows = score_outputs(segs, rolls, lang_cfgs, scorer=scorer, lid_model=lid_model, copy_ratio_max=copy_ratio_max)
    return rolls, rows, summarize(rows)


def directions_of(rows) -> list[str]:
    return sorted({direction_of(r["seg_id"]) for r in rows})
