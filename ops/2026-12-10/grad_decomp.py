"""How large is the gradient that flows through the prompt positions in a GRPO update, and does it
point the same way as the rest?

For real GRPO groups (sampled and scored as in training, QE reward with the gate) the first-epoch
policy-gradient of the LoRA parameters is computed twice on the same rollouts:
  full     standard update, gradient through prompt and completion positions
  noprompt prompt encoded once without gradient (the "prompt once, no gradient" update)
and g_prompt = full - noprompt is the part that only flows through the prompt positions.

Run from the repo root on the server:
  PYTHONPATH=src python grad_decomp.py <adapter_dir> <tag> [n_groups]
Writes runs/_ops/2026-12-10/grad_decomp_<tag>.jsonl (one row per group) and prints the means.
"""
import json
import sys

import torch

from mtrl.common.train_config import load_train_config
from mtrl.scoring.reward import score_translations
from mtrl.train.common import start
from mtrl.train.losses import pg_loss, step_denominator
from mtrl.train.rl import _sample_until_signal, encode_prefix, token_logprobs

adapter, tag = sys.argv[1], sys.argv[2]
n_groups = int(sys.argv[3]) if len(sys.argv) > 3 else 40

run = load_train_config("configs/train/exp1_v1/grpo_from_sft.yaml", None)
run.train.run_name = f"_graddecomp_{tag}"            # fresh run dir: nothing to resume
run.train.init["from"] = adapter
run.train.seed = 1234                                 # sentences differ from the training runs' steps
s = start(run, need_scorer=True)
t, a = s.cfg, s.cfg.algorithm
G, mb = a["group"], s.micro_batch()
params = [p for p in s.model.parameters() if p.requires_grad]


def score_fn(items):
    return score_translations(items, mode=t.reward["mode"], gate_mode=t.reward["gate"], scorer=s.scorer,
                              lid_model=s.lid, copy_ratio_max=t.reward["copy_ratio_max"])


def grad(batch, A, weights, denom, shared):
    s.model.zero_grad(set_to_none=True)
    pre = encode_prefix(s.model, batch) if shared else None
    for i in range(0, G, mb):
        sl = slice(i, i + mb)
        logp, _ = token_logprobs(s.model, batch.input_ids[sl], batch.attention_mask[sl], batch.tokens[sl],
                                 want_entropy=False, prefix=pre)
        loss, _ = pg_loss(logp, logp.detach(), A[sl], weights[sl], clip_low=a["clip_low"], clip_high=a["clip_high"],
                          agg=a["loss_agg"], denom=denom)
        loss.backward()
    return torch.cat([p.grad.flatten().float() for p in params])


def cos(x, y):
    return float(torch.dot(x, y) / (x.norm() * y.norm()))


rows = []
out = open(f"runs/_ops/2026-12-10/grad_decomp_{tag}.jsonl", "w")
step = 0
while len(rows) < n_groups:
    batches, scores, R, adv, live, cost = _sample_until_signal(s, step, score_fn)
    step += 1
    if not live.any():
        continue
    batch, A = batches[0], adv[0].cuda()
    weights = batch.valid.float()
    denom = step_denominator([weights], a["loss_agg"], n_rollouts=G, max_len=t.rollout["max_new_tokens"])
    s.model.train()
    g_full = grad(batch, A, weights, denom, shared=False)
    g_np = grad(batch, A, weights, denom, shared=True)
    g_p = g_full - g_np
    row = {"step": step, "prompt_len": int(batch.prompt_len), "completion_len": float(batch.valid.sum(1).float().mean()),
           "reward_std": float(R.std(unbiased=False)),
           "norm_ratio_prompt": float(g_p.norm() / g_full.norm()),
           "cos_full_noprompt": cos(g_full, g_np), "cos_prompt_noprompt": cos(g_p, g_np)}
    rows.append(row)
    out.write(json.dumps(row) + "\n")
    out.flush()
    print(tag, row, flush=True)
s.model.zero_grad(set_to_none=True)
s.close()
mean = {k: sum(r[k] for r in rows) / len(rows) for k in rows[0] if k != "step"}
print(f"=== {tag} mean over {len(rows)} groups: {json.dumps(mean)}", flush=True)
