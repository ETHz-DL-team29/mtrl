"""Reward: gate x (1 - MetricX / 25). MetricX range is 0 (best) .. 25 (worst).

The zero-shot stage uses MetricX-QE. Training can also use reference-based MetricX
(`reward.mode: ref`); the formula is the same. `reward.mode: ref_chrf` (#28 ablation) averages
it with sentence chrF++: gate x (0.5 (1 - MetricX-ref / 25) + 0.5 chrF++ / 100).
`reward.gate: off` (gate ablation) still runs and logs the main gate but scores every parsed
output, so the reward is the metric term alone.
"""
from __future__ import annotations


def reward(gate_ok: bool, metricx_qe: float) -> float:
    return float(gate_ok) * (1.0 - min(max(metricx_qe, 0.0), 25.0) / 25.0)


def score_translations(items, *, mode: str, gate_mode: str, scorer, lid_model=None,
                       copy_ratio_max: float = 0.8) -> list[dict]:
    """Gate + MetricX + reward for training rollouts / evaluation outputs.

    items: [(segment, translation, parse_ok, lang_cfg)]. MetricX is computed only for
    outputs that pass the gate (failing ones get reward 0 and metricx None), in one
    request; with gate_mode "off" for every parsed output, gate_ok/gate_reason then only
    report what the main gate would have done. Returns [{gate_ok, gate_reason, metricx, reward}] in input order.
    """
    from mtrl.scoring.rule_gate import gate, ym_gate

    out = []
    for seg, hyp, ok, lang in items:
        if gate_mode == "ym_compat":
            g = ym_gate(seg, hyp, ok, lang)
        else:
            g = gate(seg, hyp, ok, lang, lid_model=lid_model, copy_ratio_max=copy_ratio_max)
        out.append({"gate_ok": g[0], "gate_reason": g[1], "metricx": None, "reward": 0.0})
    if gate_mode == "off":
        todo = [i for i, (_, _, ok, _) in enumerate(items) if ok]
    else:
        todo = [i for i, o in enumerate(out) if o["gate_ok"]]
    if todo:
        srcs = [items[i][0].src for i in todo]
        hyps = [items[i][1].strip() for i in todo]
        refs = [items[i][0].ref for i in todo] if mode in ("ref", "ref_chrf") else None
        if refs is not None and not all(refs):
            raise ValueError(f"reward.mode={mode} needs a reference for every training segment")
        if mode == "ref_chrf":
            from sacrebleu.metrics import CHRF

            chrf = CHRF(word_order=2)
        for k, (i, v) in enumerate(zip(todo, scorer.metricx(srcs, hyps, refs))):
            out[i]["metricx"] = v
            out[i]["reward"] = reward(True, v)
            if mode == "ref_chrf":
                out[i]["reward"] = 0.5 * out[i]["reward"] + 0.5 * chrf.sentence_score(hyps[k], [refs[k]]).score / 100.0
    return out
