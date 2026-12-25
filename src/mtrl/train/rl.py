"""Group policy-gradient RL for MT (GRPO / DAPO family).

One step:
  1. rollout    B source sentences x G samples (mtrl.generation.hf_generate.sample_group)
  2. reward     gate x (1 - MetricX/25), MetricX-QE (or reference-based, ablation only)
  3. advantage  standardised within each group. Groups with no reward variance carry no
                signal and are dropped from the update; if no group has variance, the step
                is resampled up to `zero_var_retries` times (DAPO dynamic sampling) and then
                skipped. Dropped groups are not refilled, so a step may update fewer than B.
  4. mask       token weights (mtrl.train.masks); thinking-mode masks get the position of
                the first translation token per rollout
  5. update     clipped surrogate (mtrl.train.losses), `loss_agg` token (DAPO), sequence
                (GRPO), or constant (Dr. GRPO), optional KL to the base model, repeated
                `ppo_epochs` times on the same rollouts (1 = on-policy, as in results/ym)
  6. log        one row per step in runs/{run}/train_log.jsonl (`skipped: true` when no
                group had variance); validation -> val_log.jsonl; checkpoints

Compute (proposal section 2), per step:
  B_test  forward FLOPs of every attempt's rollouts (prompt + completion tokens), plus
          MetricX on its own input tokens (reward.scorer_n_params), skipped steps included
  B_back  6N per executed token of the updated rollouts (prompt + completion) per epoch,
          plus 2N per token for each extra no-grad forward (old log-probs when
          not reused from epoch zero, reference log-probs for the KL term)
The B prompts of a step (`prompts_per_step`) are sampled in one generate call (B x G rows,
left-padded), then split into groups of G with each prompt's padding removed
(hf_generate.split_groups), so every group is forwarded on its own with no left padding and
gradients accumulate across all live groups before one optimizer step.
"""
from __future__ import annotations

import contextlib
import json
import random
import time

from mtrl.common.flops_accounting import forward_flops, train_flops
from mtrl.train.prompt_gradient import PromptGradient
from mtrl.train.common import Session, checkpoint, release_cuda_cache, start, validate


def sampled_mask(valid, reasoning_capped, span):
    """Exclude the forced closing tokens (positions span[0]:span[1] of capped rows, not sampled
    from the policy) so they do not enter token masks (including entropy quantiles), the
    entropy bonus, or logged entropy."""
    out = valid.clone()
    out[reasoning_capped.to(valid.device), span[0]:span[1]] = False
    return out


@contextlib.contextmanager
def no_grad_checkpointing(model):
    """Gradient checkpointing off inside: checkpointed decoder layers drop past_key_values."""
    mods = [m for m in model.modules() if getattr(m, "gradient_checkpointing", False) is True]
    for m in mods:
        m.gradient_checkpointing = False
    try:
        yield
    finally:
        for m in mods:
            m.gradient_checkpointing = True


def encode_prefix(model, batch, *, differentiable=False):
    """Encode the shared prompt once with optional gradient and return the cache (KV of attention layers, conv and recurrent states of
    GatedDeltaNet layers) up to the second-to-last prompt token. The last prompt token is
    recomputed with each completion so the first completion token logits keep their gradient."""
    import torch

    P = batch.prompt_len
    if not torch.equal(batch.input_ids[:, :P], batch.input_ids[:1, :P].expand(len(batch.input_ids), -1)):
        raise ValueError("shared_prefix needs one prompt per group with no left padding")
    if P < 2:
        raise ValueError("Prefix sharing needs at least two prompt tokens")
    with torch.set_grad_enabled(differentiable), no_grad_checkpointing(model):
        cache = model(input_ids=batch.input_ids[:1, :P - 1], use_cache=True, logits_to_keep=1).past_key_values
    return PromptGradient(cache) if differentiable else cache


def token_logprobs(model, input_ids, attention_mask, tokens, *, want_entropy: bool, prefix=None):
    """log p(token) for the T completion tokens, and optionally the entropy per position. With
    `prefix` (encode_prefix of these rows' group) only the last prompt token and the completion
    are run, on a copy of the prefix cache: PromptGradient optionally propagates cache gradients."""
    import copy

    import torch

    T = tokens.shape[1]
    if prefix is None:
        out = model(input_ids=input_ids, attention_mask=attention_mask, logits_to_keep=T + 1, use_cache=False)
    else:
        cache = prefix.fork() if isinstance(prefix, PromptGradient) else copy.deepcopy(prefix)
        cache.reorder_cache(torch.zeros(len(input_ids), dtype=torch.long, device=input_ids.device))
        # The GatedDeltaNet kernel keeps the initial recurrent state for its backward; the cache would
        # overwrite it in place with the final state. The final state is never used, so skip the write.
        cache.update_recurrent_state = lambda states, *args, **kwargs: states
        with no_grad_checkpointing(model):
            out = model(input_ids=input_ids[:, -(T + 1):], attention_mask=attention_mask, past_key_values=cache,
                        use_cache=True)
    logp_all = torch.log_softmax(out.logits[:, :T].float(), dim=-1)
    logp = logp_all.gather(2, tokens[..., None]).squeeze(-1)
    ent = -(logp_all.exp() * logp_all).sum(-1) if want_entropy else None
    return logp, ent


def _sample_until_signal(s: Session, step: int, score_fn):
    """Rollout + reward with DAPO dynamic sampling. Returns the last attempt and the cost of all."""
    import torch

    from mtrl.generation.hf_generate import sample_group, split_groups
    from mtrl.train.advantage import group_advantages

    t = s.cfg
    a, ro = t.algorithm, t.rollout
    B, G = a["prompts_per_step"], a["group"]
    cost = {"attempts": 0, "rollout_tokens": 0, "metricx_tokens": 0, "sec_gen": 0.0, "sec_score": 0.0}
    for attempt in range(a["zero_var_retries"] + 1):
        rng = random.Random(t.seed * 1_000_003 + step * 101 + attempt)
        segs = [s.train_segs[rng.randrange(len(s.train_segs))] for _ in range(B)]
        s.model.eval()
        t0 = time.time()
        batches = split_groups(sample_group(s.model, s.tok, segs, [s.lang_of(seg) for seg in segs],
                                            template=t.prompt_template, thinking=t.thinking, group=G,
                                            temperature=ro["temperature"], top_p=ro["top_p"],
                                            rep_penalty=ro["rep_penalty"], max_new_tokens=ro["max_new_tokens"],
                                            model_name=t.model["name"],
                                            max_reasoning_tokens=ro["max_reasoning_tokens"]), G)
        cost["sec_gen"] += time.time() - t0
        s.model.train()
        t0 = time.time()
        mx0 = s.scorer.n_tokens
        scores = score_fn([(seg, r.translation, r.parse_ok, s.lang_of(seg))
                           for seg, batch in zip(segs, batches) for r in batch.rollouts])
        cost["sec_score"] += time.time() - t0
        cost["attempts"] += 1
        cost["rollout_tokens"] += sum(int(b.attention_mask.sum()) for b in batches)
        cost["metricx_tokens"] += s.scorer.n_tokens - mx0
        R = torch.tensor([x["reward"] for x in scores], dtype=torch.float32).view(B, G)
        adv, live = group_advantages(R, zero_var_eps=a["zero_var_eps"], normalize_std=a["normalize_std"])
        if live.any():
            break
        print(f"[rl] step {step} attempt {attempt}: zero reward variance in every group", flush=True)
    return batches, scores, R, adv, live, cost


def train(run) -> None:
    import torch

    from mtrl.generation.hf_generate import select_rows
    from mtrl.scoring.reward import score_translations
    from mtrl.train.advantage import group_advantages, max_variance_subset, random_subset
    from mtrl.train.losses import pg_loss, step_denominator
    from mtrl.train.masks import NEEDS_ENTROPY, MaskContext, build_mask, content_vocab_mask

    s = start(run, need_scorer=True)
    t = s.cfg
    a, sched = t.algorithm, t.schedule
    G = a["group"]
    U = a["update_rollouts"] or G             # rollouts per group that enter the update
    differentiable = a.get("differentiable_prefix", False)
    shared = a["shared_prefix"]               # Both prompt-sharing variants
    reuse_old = a.get("reuse_first_epoch_logprobs", False)
    translation_base = None
    if a.get("translation_prefix", False):
        from mtrl.train.translation_prefix import check_model, translation_logprobs
        translation_base = check_model(s.model)
    mask_cfg = dict(t.mask)
    mask_name = mask_cfg.pop("name")
    vocab_file = mask_cfg.pop("vocab_file", None)
    ctx_extra = {}
    if mask_name == "content":
        ctx_extra["content_mask"] = content_vocab_mask(s.tok).cuda()
        print(f"[rl] content mask: {int(ctx_extra['content_mask'].sum())} / {len(s.tok)} vocabulary entries", flush=True)
    if mask_name == "vocab":
        ids = [x["id"] for x in json.load(open(vocab_file))["tokens"]]
        vm = torch.zeros(len(s.tok), dtype=torch.bool)
        vm[torch.tensor(ids)] = True
        ctx_extra["vocab_mask"] = vm.cuda()
    if t.reward["mode"] != "qe":
        print(f"[rl] reward.mode={t.reward['mode']}: reference-based reward, results/ym reproduction / ablation only "
              "(the proposal never trains on it)", flush=True)
    n_params = t.model["n_params"]
    n_params_scorer = float(t.reward["scorer_n_params"])
    gen = torch.Generator().manual_seed(t.seed)
    if "mask_rng" in s.extra:                      # resume the random masks where they stopped
        gen.set_state(s.extra["mask_rng"])

    def score_fn(items):
        return score_translations(items, mode=t.reward["mode"], gate_mode=t.reward["gate"], scorer=s.scorer,
                                  lid_model=s.lid, copy_ratio_max=t.reward["copy_ratio_max"])

    def save(step):
        s.extra["mask_rng"] = gen.get_state()
        checkpoint(s, step)

    step = s.start_step - 1
    try:
        if (reuse_old or differentiable) and any((isinstance(m, torch.nn.Dropout) and m.p > 0)
                             or getattr(m, "attention_dropout", 0) for m in s.model.modules()):
            raise ValueError("Probability reuse and differentiable prefix sharing require a dropout-free policy")
        for step in range(s.start_step, sched["steps"]):
            if s.out_of_time():
                print(f"[rl] max_hours reached at step {step}", flush=True)
                step -= 1
                break
            t_step = time.time()
            batches, scores, R, adv, live, cost = _sample_until_signal(s, step, score_fn)
            if U < G:            # Rollout down-sampling: generate and score G, update on U, advantages on those
                if a["update_selection"] == "random":
                    keep = random_subset(R.shape[0], G, U, generator=gen).to(R.device)
                else:
                    keep = max_variance_subset(R, U)
                batches = [select_rows(b, keep[i].tolist()) for i, b in enumerate(batches)]
                adv, live = group_advantages(R.gather(1, keep), zero_var_eps=a["zero_var_eps"],
                                             normalize_std=a["normalize_std"])
            b_test = forward_flops(cost["rollout_tokens"], n_params) + forward_flops(cost["metricx_tokens"], n_params_scorer)
            s.extra["gen_tokens"] = s.extra.get("gen_tokens", 0) + cost["rollout_tokens"]
            rec = {"step": step, "reward": float(R.mean()), "reward_std": float(R.std(1, unbiased=False).mean()),
                   "attempts": cost["attempts"], "live_groups": int(live.sum()), "B_test_flops": b_test,
                   "B_back_flops": 0.0, "metricx_tokens": cost["metricx_tokens"],
                   "sec_gen": round(cost["sec_gen"], 2), "sec_score": round(cost["sec_score"], 2)}
            if batches[0].reasoning_capped is not None:
                rec["reasoning_capped"] = float(torch.cat([b.reasoning_capped for b in batches]).float().mean())
            if not live.any():
                rec.update(skipped=True, sec=round(time.time() - t_step, 2))
                print(f"[rl] step {step}: no reward variance after {cost['attempts']} attempts, no update", flush=True)
            else:
                policy_start = time.perf_counter()
                live_idx = torch.nonzero(live).flatten().tolist()
                max_width = max(batches[b].input_ids.shape[1] for b in live_idx)
                mb = min(U, s.micro_batch(max_width))
                rec.update(update_micro_batch=mb, max_tokens_per_row=max_width)
                need_old = not reuse_old and (mask_name in NEEDS_ENTROPY or a["ppo_epochs"] > 1)
                n_extra_fwd = int(need_old) + int(bool(a["kl_coef"]))
                groups = []
                for b in live_idx:
                    batch = batches[b]
                    old = ent_ctx = ref = None
                    if reuse_old:
                        old = torch.empty_like(batch.tokens, dtype=torch.float32)
                    if need_old or a["kl_coef"]:
                        with torch.no_grad():
                            if need_old:
                                pre = encode_prefix(s.model, batch) if shared else None
                                parts = [token_logprobs(s.model, batch.input_ids[i:i + mb], batch.attention_mask[i:i + mb],
                                                        batch.tokens[i:i + mb], want_entropy=mask_name in NEEDS_ENTROPY,
                                                        prefix=pre)
                                         for i in range(0, U, mb)]
                                old = torch.cat([p[0] for p in parts])
                                ent_ctx = torch.cat([p[1] for p in parts]) if mask_name in NEEDS_ENTROPY else None
                            if a["kl_coef"]:
                                # reference = the init policy: the frozen init adapter, or the base model
                                if s.ref_adapter:
                                    s.model.set_adapter(s.ref_adapter, inference_mode=True)
                                    ctx = contextlib.nullcontext()
                                else:
                                    ctx = s.model.disable_adapter()
                                with ctx:
                                    pre = encode_prefix(s.model, batch) if shared else None
                                    ref = torch.cat([token_logprobs(s.model, batch.input_ids[i:i + mb],
                                                                    batch.attention_mask[i:i + mb],
                                                                    batch.tokens[i:i + mb], want_entropy=False,
                                                                    prefix=pre)[0]
                                                     for i in range(0, U, mb)])
                                if s.ref_adapter:
                                    s.model.set_adapter("default")         # trainable again
                    tstart = batch.translation_start
                    sampled = (sampled_mask(batch.valid, batch.reasoning_capped, batch.forced_span)
                               if batch.reasoning_capped is not None else batch.valid)
                    weights = build_mask(mask_name, MaskContext(tokens=batch.tokens, valid=sampled, generator=gen,
                                                                entropy=ent_ctx, translation_start=tstart, **ctx_extra),
                                         **mask_cfg)
                    groups.append((batch, adv[b].cuda(), old, ref, sampled, weights))
                N = len(groups) * U
                denom = step_denominator([g[5] for g in groups], a["loss_agg"], n_rollouts=a["prompts_per_step"] * U,
                                         max_len=t.rollout["max_new_tokens"])
                n_sampled = max(1, sum(int(g[4].sum()) for g in groups))

                t0 = time.time()
                loss_sum = ent_sum = ratio_sum = kl_sum = 0.0
                n_tok = n_clip = 0
                gn = 0.0
                packed_positions = 0
                for epoch in range(a["ppo_epochs"]):
                    # Only the final epoch logs entropy. The bonus, if enabled, needs it every epoch.
                    want_entropy = not reuse_old or bool(a["ent_coef"]) or epoch == a["ppo_epochs"] - 1
                    s.optimizer.zero_grad(set_to_none=True)
                    for batch, A, old, ref, sampled, weights in groups:
                        if differentiable:
                            pre = encode_prefix(s.model, batch, differentiable=True)
                        else:
                            pre = encode_prefix(s.model, batch) if shared else None
                        for i in range(0, U, mb):
                            sl = slice(i, i + mb)
                            if translation_base is None:
                                logp, ent = token_logprobs(s.model, batch.input_ids[sl], batch.attention_mask[sl],
                                                           batch.tokens[sl], want_entropy=want_entropy, prefix=pre)
                            else:
                                logp, ent, positions = translation_logprobs(
                                    translation_base, batch.input_ids[sl], batch.attention_mask[sl], batch.tokens[sl])
                                packed_positions += positions
                            # The optimizer steps only after all groups. Every epoch-zero slice
                            # therefore comes from the same old policy, even with accumulation.
                            if reuse_old and epoch == 0:
                                old[sl].copy_(logp.detach())
                            loss, st = pg_loss(logp, old[sl] if old is not None else logp.detach(), A[sl], weights[sl],
                                               clip_low=a["clip_low"], clip_high=a["clip_high"], agg=a["loss_agg"],
                                               denom=denom, logp_ref=ref[sl] if ref is not None else None,
                                               kl_coef=a["kl_coef"])
                            if a["ent_coef"]:                 # entropy mean over all policy-sampled tokens of the step
                                loss = loss - a["ent_coef"] * (ent * sampled[sl]).sum() / n_sampled
                            s.backward(loss)
                            if epoch == a["ppo_epochs"] - 1:
                                loss_sum += float(loss)
                                ent_sum += float((ent * sampled[sl]).sum())
                                ratio_sum += st["ratio_sum"]
                                kl_sum += st["kl_sum"]
                                n_tok += st["n_tokens"]
                                n_clip += st["n_clipped"]
                            del logp, ent, loss
                        if differentiable:
                            pre.backward()
                            del pre
                    gn = s.optimizer_step()
                n_exec = sum(int(g[0].attention_mask.sum()) for g in groups)   # prompt + completion tokens, no padding
                # Per group and pass, shared P - 1 prompt tokens count once.
                n_prefix = sum(g[0].prompt_len - 1 for g in groups) if shared else 0
                n_rows = n_exec - U * n_prefix
                prefix_cost = train_flops if differentiable else forward_flops
                b_back = ((train_flops(n_rows, n_params) + prefix_cost(n_prefix, n_params)) * a["ppo_epochs"]
                          + forward_flops(n_rows + n_prefix, n_params) * n_extra_fwd)
                n_update = sum(int((g[5] > 0).sum()) for g in groups)
                if translation_base is not None:
                    # B_back uses the ordinary unpacked 6N/2N proxy. Recurrent
                    # mixers still execute separate paths; node counts are not FLOPs.
                    epochs = a["ppo_epochs"]
                    chunks = (U + mb - 1) // mb
                    prompt_savings = sum((U - chunks) * g[0].prompt_len for g in groups) * epochs
                    # Each rollout's last token is a target only in the packed forward.
                    ordinary_positions = (n_exec - N) * epochs
                    rec.update(B_back_flops_basis="unpacked_reference_proxy",
                               tree_positions_all_epochs=packed_positions,
                               tree_prompt_positions_saved=prompt_savings,
                               tree_translation_positions_saved=ordinary_positions - packed_positions - prompt_savings)
                s.extra["update_tokens"] = s.extra.get("update_tokens", 0) + n_update * a["ppo_epochs"]
                n_gen = sum(int(g[0].valid.sum()) for g in groups)
                reasons = {}
                for x in scores:
                    reasons[x["gate_reason"]] = reasons.get(x["gate_reason"], 0) + 1
                mx = [x["metricx"] for x in scores if x["metricx"] is not None]
                rec.update({
                    "loss": loss_sum, "metricx": sum(mx) / len(mx) if mx else None,
                    "gate_pass": sum(x["gate_ok"] for x in scores) / len(scores), "gate_reasons": reasons,
                    "entropy": ent_sum / n_sampled, "ratio": ratio_sum / max(1, n_tok), "clip_frac": n_clip / max(1, n_tok),
                    "kl": kl_sum / max(1, n_tok), "grad_norm": gn, "loss_scale": float(s.scaler.get_scale()),
                    "n_rollouts_updated": N, "n_gen_tokens": n_gen, "n_update_tokens": n_update,
                    "n_exec_tokens": n_exec, "n_prefix_tokens": n_prefix, "update_weight": denom, "len_mean": n_gen / N,
                    "truncated": sum(r.finish_reason == "length" for g in groups for r in g[0].rollouts) / N,
                    "sec_policy": round(time.perf_counter() - policy_start, 4),  # includes old/reference passes
                    "B_back_flops": b_back, "sec_update": round(time.time() - t0, 2),
                    "sec": round(time.time() - t_step, 2), "vram_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2),
                    "sample": groups[0][0].rollouts[0].translation[:200]})
                del groups
            s.log("train_log.jsonl", rec)
            if step % sched.get("log_every", 1) == 0:
                print("[rl]", json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in rec.items()
                                          if k not in ("gate_reasons", "sample")}), flush=True)
            del batches
            release_cuda_cache()   # the next step's rewards are scored by the service on this GPU
            if (step + 1) % sched["ckpt_every"] == 0:
                save(step)
            if sched.get("val_every") and (step + 1) % sched["val_every"] == 0:
                validate(s, step)
        if step >= s.start_step and (step + 1) % sched["ckpt_every"] != 0:   # not saved in the loop
            save(step)
        print(f"[rl] done: {t.run_name} at step {step} ({(time.time() - s.t0) / 3600:.2f} h)", flush=True)
    finally:
        s.close()
