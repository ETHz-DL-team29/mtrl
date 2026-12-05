"""Reasoning-prefix reuse: fewer reasoning prefixes than rollouts (targets B_test).

For a source x we hold K <= G reasoning prefixes; rollout i uses prefix i mod K and
samples only the translation. K = G is ordinary GRPO (every rollout reasons itself).
Prefixes are either generated now ("fresh") or taken from a replay buffer of prefixes
generated earlier for the same source ("buffer", zero generation cost on a hit).
Because shared prefixes reduce the diversity of a group, stored prefix tokens can be
randomly kept, dropped or replaced by a mask token before use (`perturb`).

A prefix that is retrieved or perturbed was not sampled from the current policy, so its
tokens never receive a policy-gradient loss (see mtrl.train.masks); they are context only.

Not implemented: the proposal's separate variant that applies the masking to the final
response instead of the reasoning.
"""
from __future__ import annotations

import random


class PrefixBuffer:
    """seg_id -> reasoning prefixes (token ids, closing tag included), newest last."""

    def __init__(self, max_per_source: int = 16):
        self.store: dict[str, list[list[int]]] = {}
        self.max_per_source = max_per_source
        self.hits = self.misses = 0

    def get(self, seg_id: str, k: int, rng: random.Random) -> list[list[int]] | None:
        have = self.store.get(seg_id, [])
        if len(have) < k:
            self.misses += 1
            return None
        self.hits += 1
        return rng.sample(have, k)

    def put(self, seg_id: str, prefixes: list[list[int]]) -> None:
        have = self.store.setdefault(seg_id, [])
        have.extend(prefixes)
        del have[:-self.max_per_source]


def assign(G: int, K: int) -> list[int]:
    """Prefix slot of each rollout: balanced, deterministic."""
    return [i % K for i in range(G)]


def perturb(reason_ids: list[int], close_id: int, mask_id: int, *, p_keep: float, p_drop: float,
            rng: random.Random) -> list[int]:
    """Independently keep / drop / mask every prefix token; the closing tag is always kept."""
    out = []
    for t in reason_ids:
        if t == close_id:
            out.append(t)
            continue
        u = rng.random()
        if u < p_keep:
            out.append(t)
        elif u >= p_keep + p_drop:
            out.append(mask_id)
    return out
