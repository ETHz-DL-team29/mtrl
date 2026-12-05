"""Reward scoring as a long-lived process (runs in the scoring env).

The trainer lives in the generation env (transformers 5.x, needed by Qwen3.5), MetricX
and fastText in the scoring env, so the trainer starts this module with the scoring
interpreter and exchanges one JSON object per line over stdin / stdout:

  request   {"items": [{"src", "hyp", "parse_ok", "direction", "ref"?}, ...],
             "metrics": ["metricx24_qe", "metricx24_ref", "chrf"],
             "all_valid": bool, "copy_ratio_max": float, "batch_size": int}
  response  {"gate_ok": [...], "gate_reason": [...], "reward": [...],
             "metrics": {name: [value or null, ...]}, "scorer_tokens": int}

The gate and the reward are exactly those of the offline pipeline (rule_gate.gate,
reward.reward). MetricX-QE is computed for items that pass the gate (the reward of the
others is 0 regardless); with all_valid it is computed for every parsable, non-empty
output, as scripts/score.py does. Reference-based metrics need "ref".
scorer_tokens counts the MetricX input tokens, for the B_test ledger.
"""
import argparse
import json
import os
import sys


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--env", required=True)
    args = ap.parse_args()
    proto = os.fdopen(os.dup(1), "w", encoding="utf-8")   # protocol channel
    os.dup2(2, 1)                                          # anything printed by libraries -> stderr
    sys.stdout = sys.stderr

    import yaml

    from mtrl.common.config import REPO_ROOT, load_env
    from mtrl.common.env_setup import setup_env

    env = load_env(args.env)
    setup_env(env)
    from mtrl.common.records import Segment
    from mtrl.scoring import metrics as M
    from mtrl.scoring.reward import reward
    from mtrl.scoring.rule_gate import gate, load_lid

    with open(REPO_ROOT / "configs" / "languages.yaml", encoding="utf-8") as f:
        languages = yaml.safe_load(f)
    lid = load_lid(env.path("fasttext_lid"))

    def send(obj):
        proto.write(json.dumps(obj, ensure_ascii=False) + "\n")
        proto.flush()

    send({"ready": True})
    for line in sys.stdin:
        if not line.strip():
            continue
        req = json.loads(line)
        items, want = req["items"], req.get("metrics", ["metricx24_qe"])
        bs = req.get("batch_size") or env.scoring["batch_size"]
        n = len(items)
        gate_ok, gate_reason = [], []
        for it in items:
            tgt = it["direction"].split("-", 1)[1]
            seg = Segment(seg_id="", direction=it["direction"], src=it["src"], ref=it.get("ref"))
            ok, why = gate(seg, it["hyp"], it["parse_ok"], {"code": tgt, **languages[tgt]},
                           lid_model=lid, copy_ratio_max=req.get("copy_ratio_max", 0.8))
            gate_ok.append(ok)
            gate_reason.append(why)
        valid = [it["parse_ok"] and bool(it["hyp"].strip()) for it in items]
        out = {m: [None] * n for m in want}
        tokens = 0
        for m in want:
            if m == "metricx24_qe":
                idx = [i for i in range(n) if (valid[i] if req.get("all_valid") else gate_ok[i])]
            else:
                idx = [i for i in range(n) if valid[i] and items[i].get("ref")]
            if not idx:
                continue
            srcs = [items[i]["src"] for i in idx]
            hyps = [items[i]["hyp"] for i in idx]
            refs = [items[i].get("ref") for i in idx] if m in M.NEEDS_REF else None
            vals = M.METRICS[m](srcs, hyps, refs, batch_size=bs, env_cfg=env)
            tokens += M.count_scorer_tokens(m, srcs, hyps, refs)
            for i, v in zip(idx, vals):
                out[m][i] = float(v)
        qe = out.get("metricx24_qe", [None] * n)
        rew = [reward(True, qe[i]) if gate_ok[i] and qe[i] is not None else 0.0 for i in range(n)]
        send({"gate_ok": gate_ok, "gate_reason": gate_reason, "reward": rew, "metrics": out,
              "scorer_tokens": tokens})


if __name__ == "__main__":
    main()
