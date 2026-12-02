"""Token masks for selective updates: which completion tokens get gradient, and how much.

Every mask is a function  fn(ctx: MaskContext, **params) -> weights [N, T] float  with
0 on padding. Register new ones with @register("name"); configs select them with
`mask: {name: <name>, <params>}`. The schemes from results/ym are ported one-to-one:

  full       every valid token, weight 1
  randpos    each token independently with probability q
  semi       weight 1 with probability q, else lam (soft version of randpos)
  block      one contiguous span covering a fraction q of each rollout
  vocab      tokens whose id is in a given vocabulary subset (ctx.vocab_mask)
  content    tokens that decode to an alphabetic word of >= 2 letters (ctx.content_mask)
  highent    the top-q fraction of each rollout by policy entropy   (ym: "entpos")
  lowent     the bottom-q fraction by policy entropy
Proposal regimes for thinking mode (need ctx.translation_start; configs with thinking off
are rejected in mtrl.common.train_config):
  translation    regime (ii): only the translation tokens after </think>
  translation_q  regime (iii): all translation tokens, plus each reasoning token kept
                 independently with probability q
Both are loss masks: the reasoning prefix is still part of the backward pass, so they do
not cut B_back yet (encoding the prefix without gradient is a separate step, prefixes.py).
A rollout cut off inside its reasoning has translation_start = T: no translation tokens.
All masks are drawn independently of the rewards, so they subsample the full objective.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

MASKS: dict[str, Callable] = {}
NEEDS_ENTROPY = {"highent", "lowent"}


def register(name: str):
    def deco(fn):
        MASKS[name] = fn
        return fn
    return deco


@dataclass
class MaskContext:
    tokens: object                  # [N, T] long, completion token ids
    valid: object                   # [N, T] bool, False on padding
    generator: object = None        # torch.Generator for reproducible random masks
    entropy: object = None          # [N, T] float, for entropy masks
    vocab_mask: object = None       # [V] bool, for `vocab`
    content_mask: object = None     # [V] bool, for `content`
    translation_start: object = None  # [N] long, first translation token per rollout


def build_mask(name: str, ctx: MaskContext, **params):
    if name not in MASKS:
        raise KeyError(f"unknown mask {name!r}; known: {sorted(MASKS)}")
    w = MASKS[name](ctx, **params).float()
    return w * ctx.valid.float()


def _rand(ctx):
    import torch

    return torch.rand(ctx.valid.shape, generator=ctx.generator, device="cpu").to(ctx.valid.device)


@register("full")
def full(ctx, **_):
    return ctx.valid


@register("randpos")
def randpos(ctx, q: float, **_):
    return _rand(ctx) < q


@register("semi")
def semi(ctx, q: float, lam: float, **_):
    import torch

    sel = _rand(ctx) < q
    return torch.where(sel, torch.ones_like(sel, dtype=torch.float), torch.full_like(sel, lam, dtype=torch.float))


@register("block")
def block(ctx, q: float, **_):
    import torch

    out = torch.zeros_like(ctx.valid)
    for i in range(ctx.valid.shape[0]):
        idx = ctx.valid[i].nonzero().flatten()
        n = len(idx)
        if n == 0:
            continue
        length = max(1, int(n * q))
        start = int(torch.randint(0, max(1, n - length + 1), (1,), generator=ctx.generator))
        out[i, idx[start:start + length]] = True
    return out


@register("vocab")
def vocab(ctx, **_):
    if ctx.vocab_mask is None:
        raise ValueError("mask `vocab` needs ctx.vocab_mask (mask.vocab_file in the config)")
    return ctx.vocab_mask[ctx.tokens]


@register("content")
def content(ctx, **_):
    if ctx.content_mask is None:
        raise ValueError("mask `content` needs ctx.content_mask")
    return ctx.content_mask[ctx.tokens]


def _entropy_quantile(ctx, q: float, top: bool):
    import torch

    if ctx.entropy is None:
        raise ValueError("entropy masks need ctx.entropy")
    out = torch.zeros_like(ctx.valid)
    for i in range(ctx.valid.shape[0]):
        v = ctx.valid[i]
        if not v.any():
            continue
        e = ctx.entropy[i]
        thr = torch.quantile(e[v].float(), 1 - q if top else q)
        out[i] = v & ((e >= thr) if top else (e <= thr))
    return out


@register("highent")
def highent(ctx, q: float, **_):
    return _entropy_quantile(ctx, q, top=True)


@register("lowent")
def lowent(ctx, q: float, **_):
    return _entropy_quantile(ctx, q, top=False)


def _translation_part(ctx):
    import torch

    if ctx.translation_start is None:
        raise ValueError("translation masks need ctx.translation_start (thinking on)")
    pos = torch.arange(ctx.valid.shape[1], device=ctx.valid.device)[None, :]
    return pos >= ctx.translation_start.to(ctx.valid.device)[:, None]


@register("translation")
def translation(ctx, **_):
    return _translation_part(ctx)


@register("translation_q")
def translation_q(ctx, q: float, **_):
    return _translation_part(ctx) | (_rand(ctx) < q)


def content_vocab_mask(tokenizer):
    """[V] bool: the token decodes to an alphabetic word piece of >= 2 letters (ym's
    `alpha_mask`, on decoded text: byte-level BPE pieces of non-Latin scripts are byte
    symbols, not letters). Scripts that are split into single bytes (e.g. Armenian) decode
    to U+FFFD per token and are barely covered; log the coverage per language with it."""
    import re

    import torch

    n = len(tokenizer)
    m = torch.zeros(n, dtype=torch.bool)
    for i in range(n):
        if re.fullmatch(r"[^\W\d_]{2,}", tokenizer.decode([i]).strip()):
            m[i] = True
    return m
