"""Policy-gradient loss on token log-probabilities (pure torch).

Shapes: logp_new / logp_old / logp_ref / weights are [n, T] (n rollouts of one micro-batch,
T completion tokens), adv is [n]. `weights` is the token mask from mtrl.train.masks
(0 = no gradient, fractional = down-weighted); padding must already be 0 there.

The per-token objective is PPO's clipped surrogate with asymmetric bounds (DAPO
clip-higher), minus an optional KL penalty to the reference policy:
    ratio = exp(logp_new - logp_old)
    j     = min(ratio * A, clip(ratio, 1 - clip_low, 1 + clip_high) * A) - kl_coef * kl
    kl    = exp(logp_ref - logp_new) - (logp_ref - logp_new) - 1     (Schulman's k3, >= 0, as in GRPO)
Aggregation (`agg`):
    token     sum_i sum_t w_it j_it / denom,  denom = total weight of the step (DAPO)
    sequence  sum_i (sum_t w_it j_it / sum_t w_it) / denom,  denom = rollouts with any weight (GRPO)
    constant  sum_i sum_t w_it j_it / denom,  denom = B * G * max_new_tokens, all sampled rollouts of
              the step (Dr. GRPO): fixed, so dropped groups or masks do not rescale the gradient
`denom` is computed once for the whole step, so the losses of the micro-batches add up to
the loss of the full batch whatever the micro-batch size.

With a single update per rollout batch (ppo_epochs = 1) logp_old == logp_new.detach(),
the ratio is exactly 1, clipping never triggers and the gradient equals REINFORCE with
group-normalised advantages. That is what results/ym ran under the name "DAPO".
"""
from __future__ import annotations

AGGREGATIONS = ("token", "sequence", "constant")


def step_denominator(weights, agg: str, n_rollouts: int | None = None, max_len: int | None = None) -> float:
    """Global normaliser of one step from its [N, T] weights (or list of per-prompt weights).
    `constant` ignores the weights: n_rollouts (all sampled, B * G) * max_len."""
    if agg == "constant":
        return float(n_rollouts * max_len)
    ws = weights if isinstance(weights, (list, tuple)) else [weights]
    if agg == "token":
        return max(sum(float(w.sum()) for w in ws), 1.0)
    return max(sum(float((w.sum(1) > 0).sum()) for w in ws), 1.0)


def pg_loss(logp_new, logp_old, adv, weights, *, clip_low: float, clip_high: float, agg: str, denom: float,
            logp_ref=None, kl_coef: float = 0.0):
    """Returns (loss, stats) where stats holds detached diagnostics for logging."""
    import torch

    ratio = torch.exp(logp_new - logp_old)
    a = adv[:, None]
    j = torch.minimum(ratio * a, torch.clamp(ratio, 1 - clip_low, 1 + clip_high) * a)
    kl = None
    if kl_coef:
        d = logp_ref - logp_new
        kl = torch.exp(d) - d - 1
        j = j - kl_coef * kl
    wj = j * weights
    if agg in ("token", "constant"):
        loss = -wj.sum() / denom
    else:
        per_seq = wj.sum(1) / weights.sum(1).clamp(min=1e-12)
        loss = -(per_seq * (weights.sum(1) > 0)).sum() / denom
    with torch.no_grad():
        valid = weights > 0
        clipped = ((ratio < 1 - clip_low) | (ratio > 1 + clip_high)) & valid
        stats = {"ratio_sum": float(ratio[valid].sum()), "n_tokens": int(valid.sum()),
                 "n_clipped": int(clipped.sum()), "kl_sum": float(kl[valid].sum()) if kl is not None else 0.0}
    return loss, stats


def token_entropy(logits):
    """Entropy (nats) per position of [N, T, V] logits -> [N, T]."""
    import torch

    logp = torch.log_softmax(logits.float(), dim=-1)
    return -(logp.exp() * logp).sum(-1)
