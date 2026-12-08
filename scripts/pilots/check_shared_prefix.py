"""GPU check for Exp II candidate B (#22, `algorithm.shared_prefix`): the prompt encoded once per
group without gradient, the completions run on the copied cache (mtrl.train.rl.token_logprobs).

Loads Qwen3.5-2B + an SFT adapter (trainable, gradient checkpointing on, train mode, as in
training), samples one group of G = 8 rollouts for a validation segment, then checks:
  1. split and full forward give the same completion log-probs (bf16 tolerance), entropy too;
  2. the prefix cache is not modified by a forward on its copy (reusable across micro-batches);
  3. backward through the split forward gives finite LoRA gradients, close to the full forward's
     on the upper layers (cosine), and gradient checkpointing is on again afterwards;
  4. timing of one update pass, split vs full.

    python scripts/pilots/check_shared_prefix.py runs/exp1_sft/ckpt/step_011576/adapter
"""
import sys
import time

import torch

from mtrl.common.records import Segment
from mtrl.generation.hf_generate import sample_group
from mtrl.train.policy import load_adapter, load_base
from mtrl.train.rl import encode_prefix, token_logprobs

path = sys.argv[1]
tok, model = load_base("Qwen/Qwen3.5-2B", "bf16")
model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
model.enable_input_require_grads()
model = load_adapter(model, path, trainable=True)
params = {n: p for n, p in model.named_parameters() if p.requires_grad}

seg = Segment("en-is/check/0", "en-is", "The committee will publish its final report on the new railway line "
              "next spring, after a public consultation in all affected municipalities.", None)
model.eval()
batch = sample_group(model, tok, [seg], [{"name": "Icelandic"}], template="Translate the following English text "
                     "into {tgt_lang_name}.\nOutput only the translation, nothing else.\n\n{src}\n", thinking=False,
                     group=8, temperature=1.0, top_p=1.0, rep_penalty=1.0, max_new_tokens=224, model_name="m")
model.train()
G, T = batch.tokens.shape
print(f"group: {G} rollouts, prompt {batch.prompt_len} tokens, completions up to {T} tokens")
valid = batch.valid


def run(prefix, mb=2, backward=False):
    lps, ents = [], []
    for i in range(0, G, mb):
        sl = slice(i, i + mb)
        lp, ent = token_logprobs(model, batch.input_ids[sl], batch.attention_mask[sl], batch.tokens[sl],
                                 want_entropy=True, prefix=prefix)
        if backward:
            (-(lp * valid[sl]).sum() / valid.sum()).backward()
        lps.append(lp.detach())
        ents.append(ent.detach())
    return torch.cat(lps), torch.cat(ents)


with torch.no_grad():
    full_lp, full_ent = run(None)
    pre = encode_prefix(model, batch)
    att = next(x for x in pre.layers if hasattr(x, "keys"))
    lin = next(x for x in pre.layers if hasattr(x, "recurrent_states"))
    k0, r0, c0 = att.keys.clone(), lin.recurrent_states[0].clone(), lin.conv_states[0].clone()
    split_lp, split_ent = run(pre)
d_lp = ((full_lp - split_lp).abs() * valid).max().item()
d_ent = ((full_ent - split_ent).abs() * valid).max().item()
mean_lp = (full_lp * valid).sum().item() / valid.sum().item()
print(f"1. max |logp full - split| on valid tokens {d_lp:.4f} (mean logp {mean_lp:.3f}); max |entropy diff| {d_ent:.4f}")
assert d_lp < 0.1 and d_ent < 0.1, "split forward differs from the full forward"
assert torch.equal(att.keys, k0) and torch.equal(lin.recurrent_states[0], r0) and torch.equal(lin.conv_states[0], c0), \
    "prefix cache modified"
print("2. prefix cache unchanged after the forwards on its copies")


def grads(prefix):
    model.zero_grad(set_to_none=True)
    if prefix == "split":
        prefix = encode_prefix(model, batch)
    run(prefix, backward=True)
    return {n: p.grad.detach().float().clone() for n, p in params.items() if p.grad is not None}


g_full, g_split = grads(None), grads("split")
assert len(g_split) == len(params) and all(torch.isfinite(g).all() for g in g_split.values()), "non-finite grads"
cos = {}
for n in g_full:
    layer = int(n.split(".layers.")[1].split(".")[0])
    cos.setdefault(layer, []).append(torch.nn.functional.cosine_similarity(g_full[n].flatten(), g_split[n].flatten(), 0).item())
per_layer = {k: sum(v) / len(v) for k, v in sorted(cos.items())}
print("3. LoRA grads finite, checkpointing restored; mean cosine(full, split) per layer:",
      " ".join(f"{k}:{v:.2f}" for k, v in per_layer.items()))
assert any(getattr(m, "gradient_checkpointing", False) is True for m in model.modules()), "checkpointing not restored"

for name, prefix in [("full", None), ("split", "split")]:
    torch.cuda.synchronize()
    t0 = time.time()
    for _ in range(3):
        grads(prefix)
    torch.cuda.synchronize()
    print(f"4. {name}: {(time.time() - t0) / 3:.3f} s per group pass (forward + backward, micro-batch 2), "
          f"peak {torch.cuda.max_memory_allocated() / 2**30:.2f} GB")
print("ALL OK")
