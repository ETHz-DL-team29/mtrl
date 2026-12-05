"""Group-relative policy optimisation (GRPO / DAPO) with selective token updates.

Loss (proposal, Section 3), over rollouts i and their generated tokens t:

    L = - sum_{i,t} M_it * min(rho_it * A_i, clip(rho_it, 1-eps_low, 1+eps_high) * A_i) / sum_{i,t} M_it

A_i is the reward standardised within the rollout's group, rho_it the ratio of the
current to the rollout-time token probability, M the loss mask of mtrl.train.masks.
No critic, no KL term. GRPO and DAPO share this code: DAPO uses a wider upper clip
(clip_high) and dynamic sampling (resampling groups without reward variance; done by
the caller in scripts/train.py).

With ppo_epochs = 1 the rollout-time probabilities equal the current ones, so rho = 1
and the extra forward pass for the old log-probs is skipped. With ppo_epochs > 1 they
are computed once without gradient (booked as forward-only compute in B_back). Under
bf16 autocast two passes over the same tokens differ by up to ~0.1 nat per token, so
rho carries that much noise; scripts/checks/check_cached_update.py measures it.

Backward compute. mask regime "translation" splits every sequence: prompt + reasoning
are encoded without gradient into the layer cache, and only the translation tokens are
run with gradient on top of it. Regimes "full" and "subset" run the whole sequence with
gradient. Rollouts of groups without reward variance have A = 0, hence zero gradient;
they are skipped in the update but still counted in the normaliser sum M.

Each rollout is encoded on its own: Qwen3.5's cache cannot be indexed per batch row, so
a prefix shared by several rollouts is not encoded once and reused (the ledger books
what is executed).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

import torch

from mtrl.common.flops_accounting import BudgetLedger
from mtrl.train.masks import loss_masks
from mtrl.train.policy import amp
from mtrl.train.rollout import TrainRollout


def group_advantages(rewards: list[float], eps: float = 1e-6) -> tuple[list[float], float]:
    """(reward - group mean) / (group std + eps); also returns the group std."""
    n = len(rewards)
    mean = sum(rewards) / n
    std = math.sqrt(sum((r - mean) ** 2 for r in rewards) / n)
    return [(r - mean) / (std + eps) for r in rewards], std


def clipped_objective(logp: torch.Tensor, logp_old: torch.Tensor, adv: torch.Tensor,
                      clip_low: float, clip_high: float) -> tuple[torch.Tensor, torch.Tensor]:
    """Per-token PPO-clip surrogate (to be maximised) and whether the clip was active."""
    rho = torch.exp(logp - logp_old)
    clipped = torch.clamp(rho, 1.0 - clip_low, 1.0 + clip_high)
    return torch.minimum(rho * adv, clipped * adv), (rho != clipped)


@dataclass
class Example:
    nograd_ids: list[int]     # encoded without gradient (may be empty)
    grad_ids: list[int]       # encoded with gradient
    target: list[bool]        # per grad token: is it a loss target (predicted from the token before)?
    cand: list[bool]          # per grad token: candidate for entropy selection
    adv: float
    logp_old: torch.Tensor | None = None
    chosen: list[int] | None = None   # entropy-selected candidate positions (fixed after the first pass)

    def n_fixed(self) -> int:
        return sum(self.target)

    def n_pick(self, q: float) -> int:
        return round(q * sum(self.cand))


def build_examples(groups: list[list[TrainRollout]], mask_cfg: dict, rng: random.Random) -> list[Example]:
    exs = []
    for group in groups:
        for r in group:
            target, cand = loss_masks(r.reason_sampled, len(r.trans_ids), regime=mask_cfg["regime"],
                                      q=mask_cfg["q"], select=mask_cfg["select"], rng=rng)
            ctx = r.prompt_ids + r.reason_ids
            if mask_cfg["regime"] == "translation":
                # the last context token is the first input of the gradient segment: its
                # output predicts the first translation token
                exs.append(Example(ctx[:-1], [ctx[-1]] + r.trans_ids, [False] + target[len(r.reason_ids):],
                                   [False] * (1 + len(r.trans_ids)), r.adv))
            else:
                pad = [False] * len(r.prompt_ids)
                exs.append(Example([], ctx + r.trans_ids, pad + target, pad + cand, r.adv))
    return exs


def _make_cache_read_only(cache) -> None:
    """Stop the recurrent layers from writing their new state back into the cache.

    Qwen3.5's linear-attention layers read the cached recurrent state and afterwards
    overwrite it in place. In a pass with gradient the cached tensor is part of the
    autograd graph, so that overwrite makes backward() fail. The cache is only needed as
    the starting state here, so the write-back is dropped.
    """
    for layer in cache.layers:
        if hasattr(layer, "update_recurrent_state"):
            layer.update_recurrent_state = lambda states, *a, **k: states


def _hidden(model, exs: list[Example], pad_id: int) -> torch.Tensor:
    """Last hidden states of the gradient segments, shape [b, S, H] (right-padded)."""
    b = len(exs)
    S = max(len(e.grad_ids) for e in exs)
    seg = torch.full((b, S), pad_id, dtype=torch.long)
    seg_att = torch.zeros((b, S), dtype=torch.long)
    for j, e in enumerate(exs):
        seg[j, :len(e.grad_ids)] = torch.tensor(e.grad_ids)
        seg_att[j, :len(e.grad_ids)] = 1
    C = max(len(e.nograd_ids) for e in exs)
    if C == 0:
        with amp():
            return model.model(input_ids=seg.cuda(), attention_mask=seg_att.cuda()).last_hidden_state
    ctx = torch.full((b, C), pad_id, dtype=torch.long)
    ctx_att = torch.zeros((b, C), dtype=torch.long)
    for j, e in enumerate(exs):                       # left-padded so that the segment follows directly
        n = len(e.nograd_ids)
        ctx[j, C - n:] = torch.tensor(e.nograd_ids)
        ctx_att[j, C - n:] = 1
    with amp():
        with torch.no_grad():
            cache = model.model(input_ids=ctx.cuda(), attention_mask=ctx_att.cuda(),
                                use_cache=True).past_key_values
        _make_cache_read_only(cache)
        return model.model(input_ids=seg.cuda(), attention_mask=torch.cat([ctx_att, seg_att], 1).cuda(),
                           past_key_values=cache).last_hidden_state


def token_logps(model, exs: list[Example], pad_id: int, q: float) -> tuple[torch.Tensor, list[int]]:
    """Log-probs of the loss targets of a micro-batch, concatenated in example order.

    The output layer is applied to the needed positions only (the vocabulary has ~250k
    entries, full logits would not fit). Entropy selection picks, per example, the
    round(q * candidates) reasoning tokens with the highest entropy on first use.
    Returns (log-probs [n], number of targets per example).
    """
    h = _hidden(model, exs, pad_id)
    rows, cols, tgt, counts, cand_slices = [], [], [], [], []
    for j, e in enumerate(exs):
        pos = [t for t in range(1, len(e.grad_ids)) if e.target[t]]
        if e.chosen is None and any(e.cand):
            cpos = [t for t in range(1, len(e.grad_ids)) if e.cand[t]]
            cand_slices.append((j, len(rows) + len(pos), cpos))
            pos = pos + cpos                              # scored now, filtered below
        elif e.chosen:
            pos = pos + e.chosen                          # same order as on first use
        rows += [j] * len(pos)
        cols += [t - 1 for t in pos]                      # position t-1 predicts token t
        tgt += [e.grad_ids[t] for t in pos]
        counts.append(len(pos))
    if not rows:
        return h.new_zeros(0, dtype=torch.float32), counts
    with amp():
        logits = model.lm_head(h[torch.tensor(rows), torch.tensor(cols)])
    logp_all = torch.log_softmax(logits.float(), dim=-1)
    logp = logp_all.gather(1, torch.tensor(tgt, device=logp_all.device)[:, None])[:, 0]
    if not cand_slices:
        return logp, counts
    keep = torch.ones(len(rows), dtype=torch.bool)
    for j, start, cpos in cand_slices:
        e = exs[j]
        ent = -(logp_all[start:start + len(cpos)].exp() * logp_all[start:start + len(cpos)]).sum(-1).detach()
        top = set(ent.topk(e.n_pick(q)).indices.tolist()) if e.n_pick(q) else set()
        e.chosen = [cpos[i] for i in sorted(top)]
        for i in range(len(cpos)):
            if i not in top:
                keep[start + i] = False
        counts[j] -= len(cpos) - len(top)
    return logp[keep.to(logp.device)], counts


def update(model, opt, sched, groups: list[list[TrainRollout]], rl: dict, optim: dict,
           ledger: BudgetLedger, pad_id: int, rng: random.Random) -> dict:
    """One policy update on a batch of scored groups (ppo_epochs optimizer steps)."""
    exs = build_examples(groups, rl["mask"], rng)
    q = rl["mask"]["q"]
    norm = sum(e.n_fixed() + e.n_pick(q) for e in exs)       # sum of M over all rollouts
    live = [e for e in exs if e.adv != 0.0 and (e.n_fixed() or e.n_pick(q))]
    stats = {"n_rollouts": len(exs), "n_updated": len(live), "n_loss_tokens": norm,
             "loss": 0.0, "clip_frac": 0.0, "grad_norm": 0.0}
    if not live or norm == 0:
        return stats
    live.sort(key=lambda e: len(e.nograd_ids) + len(e.grad_ids), reverse=True)
    mbs = [live[i:i + optim["micro_batch"]] for i in range(0, len(live), optim["micro_batch"])]
    n_tok = lambda mb, attr: sum(len(getattr(e, attr)) for e in mb)   # noqa: E731

    epochs = int(rl["ppo_epochs"])
    if epochs > 1:                                           # rollout-time log-probs, once
        for mb in mbs:
            with torch.no_grad():
                logp, counts = token_logps(model, mb, pad_id, q)
            for e, part in zip(mb, logp.split(counts)):
                e.logp_old = part
            ledger.add_back(0, n_tok(mb, "nograd_ids") + n_tok(mb, "grad_ids"))

    for _ in range(epochs):
        opt.zero_grad(set_to_none=True)
        loss_sum, n_clip, n_seen = 0.0, 0, 0
        for mb in mbs:
            logp, counts = token_logps(model, mb, pad_id, q)
            old = torch.cat([e.logp_old for e in mb]) if epochs > 1 else logp.detach()
            adv = torch.cat([torch.full((c,), e.adv) for e, c in zip(mb, counts)]).to(logp.device)
            obj, clipped = clipped_objective(logp, old, adv, rl["clip_low"], rl["clip_high"])
            loss = -obj.sum() / norm
            loss.backward()
            loss_sum += loss.item()
            n_clip += int(clipped.sum())
            n_seen += len(logp)
            ledger.add_back(n_tok(mb, "grad_ids"), n_tok(mb, "nograd_ids"))
        gn = torch.nn.utils.clip_grad_norm_(model.parameters(), optim["grad_clip"])
        opt.step()
        stats.update(loss=loss_sum, clip_frac=n_clip / max(n_seen, 1), grad_norm=float(gn))
    sched.step()
    opt.zero_grad(set_to_none=True)
    return stats
