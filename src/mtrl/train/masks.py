"""Loss masks for selective token updates (targets B_back).

A rollout's generated tokens are reasoning tokens followed by translation tokens. The
mask M decides which of them enter the GRPO loss:

  full         every sampled token (standard GRPO);
  translation  translation tokens only. The update then encodes prompt + reasoning
               without gradient and backpropagates through the translation tokens only,
               which is what actually reduces backward compute (see mtrl.train.grpo);
  subset       all translation tokens plus a fraction q of the reasoning tokens. A loss
               mask alone does not shorten the backward pass, so this regime changes the
               learning signal but not B_back.

`subset` selection is reward-independent in both variants: "random" keeps each reasoning
token with probability q; "entropy" keeps the q fraction with the highest policy entropy
(chosen inside the update, where the entropies are available).

Tokens that the policy did not sample are never selected: a closing tag forced by the
reasoning budget, and prefixes that were retrieved from the buffer or perturbed.
"""
from __future__ import annotations

import random


def loss_masks(reason_sampled: list[bool], n_translation: int, *, regime: str, q: float,
               select: str, rng: random.Random) -> tuple[list[bool], list[bool]]:
    """Returns (target, candidate) flags over reasoning + translation tokens.

    target: tokens that are in the loss for certain. candidate: reasoning tokens among
    which the update picks the top-q by entropy (only for regime=subset, select=entropy).
    """
    n_r = len(reason_sampled)
    cand = [False] * (n_r + n_translation)
    if regime == "translation":
        r = [False] * n_r
    elif regime == "full":
        r = list(reason_sampled)
    elif select == "random":
        r = [s and rng.random() < q for s in reason_sampled]
    else:
        r = [False] * n_r
        cand[:n_r] = reason_sampled
    return r + [True] * n_translation, cand
