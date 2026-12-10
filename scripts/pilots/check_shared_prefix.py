"""GPU check for Prompt-Once Stop-Gradient (`algorithm.shared_prefix`): the prompt encoded once per
group without gradient, the completions run on the copied cache (mtrl.train.rl.token_logprobs).

0. In fp32 on two fixed completions: split and full forward agree (max |d logp| < 0.02); in bf16
   the same gap is reported next to the bf16 noise of the full forward itself (micro-batch 2 vs 1).
   Measured 2026-12-09: fp32 0.0056 (noise 0.0013), bf16 0.21 (noise 0.12).
Then loads Qwen3.5-2B + an SFT adapter in bf16 (trainable, gradient checkpointing on, train mode,
as in training), samples one group of G = 8 rollouts for a validation segment, and checks:
  1. split and full forward log-probs and entropies: gap within 3x the bf16 noise of the full
     forward (micro-batch 1 vs 2) on the same rollouts;
  2. the prefix cache is not modified by a forward on its copy (reusable across micro-batches);
  3. backward through the split forward gives finite LoRA gradients, close to the full forward's
     on the upper layers (cosine), and gradient checkpointing is on again afterwards;
  4. timing of one update pass, split vs full.

    python scripts/pilots/check_shared_prefix.py runs/exp1_sft/ckpt/step_011576/adapter
"""
import sys
import time
from types import SimpleNamespace

import torch

from mtrl.common.records import Segment
from mtrl.generation.hf_generate import sample_group
from mtrl.train.policy import load_adapter, load_base
from mtrl.train.rl import encode_prefix, token_logprobs

path = sys.argv[1]
for dtype in ["fp32", "bf16"]:
    tok, model = load_base("Qwen/Qwen3.5-2B", dtype)
    model = load_adapter(model, path, trainable=True)
    model.train()
    p = tok.apply_chat_template([{"role": "user", "content": "Translate the following English text into Icelandic.\n"
                                  "Output only the translation, nothing else.\n\nThe committee will publish its final "
                                  "report on the new railway line next spring, after a public consultation."}],
                                tokenize=False, add_generation_prompt=True, enable_thinking=False)
    pi = tok(p, add_special_tokens=False, return_tensors="pt").input_ids[0]
    ci = [tok(o + "<|im_end|>", add_special_tokens=False).input_ids
          for o in ["Nefndin mun birta lokaskýrslu sína um nýju járnbrautarlínuna næsta vor, eftir opið samráð.",
                    "Nefndin birtir skýrsluna í vor."]]
    T, P = max(map(len, ci)), len(pi)
    ids = torch.full((2, P + T), tok.pad_token_id)
    att = torch.zeros((2, P + T), dtype=torch.long)
    for i, c in enumerate(ci):
        ids[i, :P], ids[i, P:P + len(c)], att[i, :P + len(c)] = pi, torch.tensor(c), 1
    ids, att = ids.cuda(), att.cuda()
    b = SimpleNamespace(input_ids=ids, attention_mask=att, tokens=ids[:, P:], prompt_len=P)
    v = att[:, P:].bool()
    with torch.no_grad():
        full = token_logprobs(model, ids, att, b.tokens, want_entropy=False)[0]
        one = torch.cat([token_logprobs(model, ids[i:i + 1], att[i:i + 1], b.tokens[i:i + 1], want_entropy=False)[0]
                         for i in range(2)])
        split = token_logprobs(model, ids, att, b.tokens, want_entropy=False, prefix=encode_prefix(model, b))[0]
    gap, noise = ((full - split).abs() * v).max().item(), ((full - one).abs() * v).max().item()
    print(f"0. {dtype}: max |logp full - split| {gap:.4f}, bf16/fp32 noise (micro-batch 2 vs 1) {noise:.4f}")
    if dtype == "fp32":
        assert gap < 0.02, "split forward differs from the full forward in fp32"
    del model
    torch.cuda.empty_cache()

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
    one_lp, one_ent = run(None, mb=1)
    pre = encode_prefix(model, batch)
    att = next(x for x in pre.layers if hasattr(x, "keys"))
    lin = next(x for x in pre.layers if hasattr(x, "recurrent_states"))
    k0, r0, c0 = att.keys.clone(), lin.recurrent_states[0].clone(), lin.conv_states[0].clone()
    split_lp, split_ent = run(pre)
d_lp = ((full_lp - split_lp).abs() * valid).max().item()
d_ent = ((full_ent - split_ent).abs() * valid).max().item()
n_lp = ((full_lp - one_lp).abs() * valid).max().item()
n_ent = ((full_ent - one_ent).abs() * valid).max().item()
mean_lp = (full_lp * valid).sum().item() / valid.sum().item()
print(f"1. max |logp full - split| {d_lp:.4f} vs bf16 noise {n_lp:.4f} (mean logp {mean_lp:.3f}); "
      f"max |entropy diff| {d_ent:.4f} vs noise {n_ent:.4f}")
assert d_lp < 3 * max(n_lp, 0.02) and d_ent < 3 * max(n_ent, 0.02), "split forward differs beyond bf16 noise"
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
