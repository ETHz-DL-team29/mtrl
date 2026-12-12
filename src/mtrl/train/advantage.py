"""Group-relative advantages (GRPO / DAPO).

Rewards come as a [B, G] tensor: B source sentences, G sampled translations each. A
sample's advantage is its reward standardised within its own group, so the policy is
pushed towards translations that beat their siblings. A group whose rewards are all
equal carries no signal ("zero-variance"); its advantages are 0 and DAPO's dynamic
sampling resamples when no group in the step has signal.
"""
from __future__ import annotations

ZERO_VAR_EPS = 0.02


def group_advantages(rewards, *, zero_var_eps: float = ZERO_VAR_EPS, normalize_std: bool = True, eps: float = 1e-8):
    """rewards [B, G] -> (advantages [B, G], live [B] bool).

    Standard GRPO / DAPO (normalize_std=True): A = (r - mean_g) / (std_g + eps) with population
    std (unbiased=False), as in results/ym. Dr. GRPO (normalize_std=False): A = r - mean_g,
    removing per-group std scaling. Groups with std <= zero_var_eps get A = 0 and live = False.
    """
    import torch

    r = rewards.float()
    mean = r.mean(dim=1, keepdim=True)
    std = r.std(dim=1, unbiased=False, keepdim=True)
    live = std.squeeze(1) > zero_var_eps
    centered = r - mean
    raw = centered / (std + eps) if normalize_std else centered
    adv = torch.where(live[:, None], raw, torch.zeros_like(r))
    return adv, live


def max_variance_subset(rewards, k: int):
    """rewards [B, G] -> indices [B, k] of the k rollouts per group to update on: the k // 2
    lowest and k // 2 highest rewards (PODS max-variance down-sampling, k even). The
    advantages are then recomputed on the subset."""
    import torch

    order = torch.argsort(rewards.float(), dim=1, stable=True)
    return torch.cat([order[:, :k // 2], order[:, -(k // 2):]], dim=1)


def random_subset(batch_size: int, group_size: int, k: int, *, generator=None):
    """Sample k distinct rollout indices per group uniformly without replacement -> [B, k].
    Control ablation for PODS max-variance down-sampling at identical update compute."""
    import torch

    return torch.stack([torch.randperm(group_size, generator=generator)[:k] for _ in range(batch_size)])
