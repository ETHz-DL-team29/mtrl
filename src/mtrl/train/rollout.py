"""Rollout generation for training and evaluation (two phases: reasoning, then translation).

Phase 1 produces a reasoning prefix that ends with the closing think tag. The reasoning
budget kappa caps its length: a prefix that has not closed after kappa tokens gets the
closing tag appended (that forced token is not a policy sample). Phase 2 continues every
rollout from prompt + prefix and generates the translation. With kappa = 0 thinking is
switched off in the chat template and only phase 2 runs.

Compute is booked on the ledger as 2N per token, following the convention of
mtrl.common.flops_accounting (context tokens are counted once per sequence that has to
be encoded; no credit for prefix caching between different rollouts):
  - thinking off:            G * prompt + translations
  - fresh, unmodified prefix: (prompt + reasoning) once per prefix, + translations
  - retrieved / perturbed:    (prompt + prefix) once per prefix as context, + translations
Phase 2 re-encodes the prefix as context in this implementation (a parallel prefill);
for a fresh unmodified prefix that would be a cache hit in a single-pass decoder, so it
is not booked. Wall-clock time, logged separately, includes it.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from mtrl.common.flops_accounting import BudgetLedger
from mtrl.common.records import Segment
from mtrl.train import prefixes as PX
from mtrl.train.policy import decode_translation, encode_prompt, generate, think_close_id


@dataclass
class TrainRollout:
    seg: Segment
    sample_idx: int
    prompt_ids: list[int]
    reason_ids: list[int]            # as fed to the model, closing tag included ([] if thinking off)
    reason_sampled: list[bool]       # per reasoning token: sampled from the current policy?
    trans_ids: list[int]
    reasoning: str
    translation: str
    parse_ok: bool
    finished: bool
    prefix_id: str | None = None
    reward: float = 0.0
    gate_reason: str = ""
    qe: float | None = None
    adv: float = 0.0
    extra: dict = field(default_factory=dict)


def gen_reasoning(model, tok, prompts: list[list[int]], *, budget: int, sample: bool,
                  temperature: float, top_p: float, batch_size: int):
    """Returns (reason_ids incl. closing tag, sampled flags, n generated tokens) per prompt."""
    close, eos = think_close_id(tok), tok.eos_token_id
    outs = generate(model, tok, prompts, max_new_tokens=budget, sample=sample, temperature=temperature,
                    top_p=top_p, stop_ids=(close, eos), batch_size=batch_size)
    res = []
    for new, _ in outs:
        n_gen = len(new)
        if new and new[-1] == close:
            res.append((new, [True] * len(new), n_gen))
            continue
        if new and new[-1] == eos:      # ended the turn inside the think block: drop the EOS
            new = new[:-1]
        res.append((new + [close], [True] * len(new) + [False], n_gen))
    return res


def sample_groups(model, tok, segs: list[Segment], langs: list[dict], *, template: str, rl: dict,
                  buffer: PX.PrefixBuffer, rng: random.Random, ledger: BudgetLedger) -> list[list[TrainRollout]]:
    """G rollouts for every source segment."""
    G, kappa, pf = rl["G"], int(rl["reasoning_budget"]), rl["prefix"]
    thinking = kappa > 0
    gen_kw = dict(temperature=rl["temperature"], top_p=rl["top_p"], batch_size=rl["gen_batch_size"])
    prompts = [encode_prompt(tok, s, l, template, thinking) for s, l in zip(segs, langs)]

    # ---- phase 1: K reasoning prefixes per source -> slots[b][k] = (ids, sampled, prefix_id)
    slots: list[list[tuple]] = [[] for _ in segs]
    ctx_tokens = new_tokens = 0
    if thinking:
        K = pf["K"]
        close = think_close_id(tok)
        mask_id = tok.convert_tokens_to_ids(pf["mask_token"])
        need = []                                       # sources that need fresh prefixes
        for b, seg in enumerate(segs):
            got = buffer.get(seg.seg_id, K, rng) if pf["source"] == "buffer" else None
            if got is None:
                need.append(b)
            else:                                       # retrieved: context only, never a loss target
                slots[b] = [(ids, [False] * len(ids), f"buf{k}", True) for k, ids in enumerate(got)]
        if need:
            fresh = gen_reasoning(model, tok, [prompts[b] for b in need for _ in range(K)],
                                  budget=kappa, sample=True, **gen_kw)
            for j, b in enumerate(need):
                mine = fresh[j * K:(j + 1) * K]
                slots[b] = [(ids, smp, f"new{k}", False) for k, (ids, smp, _) in enumerate(mine)]
                ctx_tokens += K * len(prompts[b])
                new_tokens += sum(n for _, _, n in mine)
                if pf["source"] == "buffer":
                    buffer.put(segs[b].seg_id, [ids for ids, _, _ in mine])
        if pf["perturb"]:
            for b in range(len(segs)):
                slots[b] = [(PX.perturb(ids, close, mask_id, p_keep=pf["p_keep"], p_drop=pf["p_drop"], rng=rng),
                             None, pid + "~", True) for ids, _, pid, _ in slots[b]]
                slots[b] = [(ids, [False] * len(ids), pid, enc) for ids, _, pid, enc in slots[b]]
        for b in range(len(segs)):                       # prefixes that must be encoded as plain context
            ctx_tokens += sum(len(prompts[b]) + len(ids) for ids, _, _, enc in slots[b] if enc)
    else:
        K = 1
        slots = [[([], [], None, False)] for _ in segs]
        ctx_tokens += G * sum(len(p) for p in prompts)

    # ---- phase 2: translations
    which = PX.assign(G, K)
    contexts = [prompts[b] + slots[b][which[i]][0] for b in range(len(segs)) for i in range(G)]
    outs = generate(model, tok, contexts, max_new_tokens=rl["max_translation_tokens"], sample=True,
                    stop_ids=(tok.eos_token_id,), **gen_kw)
    new_tokens += sum(len(t) for t, _ in outs)
    ledger.add_gen(ctx_tokens, new_tokens)

    groups = []
    for b, seg in enumerate(segs):
        group = []
        for i in range(G):
            ids, sampled, pid, _ = slots[b][which[i]]
            trans, finished = outs[b * G + i]
            text, ok = decode_translation(tok, trans)
            group.append(TrainRollout(
                seg=seg, sample_idx=i, prompt_ids=prompts[b], reason_ids=ids, reason_sampled=sampled,
                trans_ids=trans, reasoning=tok.decode(ids[:-1]) if ids else "", translation=text,
                parse_ok=ok, finished=finished, prefix_id=pid))
        groups.append(group)
    return groups


def translate_greedy(model, tok, segs: list[Segment], langs: list[dict], *, template: str,
                     reasoning_budget: int, max_new_tokens: int, batch_size: int) -> list[TrainRollout]:
    """Deterministic decoding for evaluation: one greedy output per segment."""
    thinking = reasoning_budget > 0
    prompts = [encode_prompt(tok, s, l, template, thinking) for s, l in zip(segs, langs)]
    reasons = [([], [], 0)] * len(segs)
    if thinking:
        reasons = gen_reasoning(model, tok, prompts, budget=reasoning_budget, sample=False,
                                temperature=1.0, top_p=1.0, batch_size=batch_size)
    outs = generate(model, tok, [p + r[0] for p, r in zip(prompts, reasons)], max_new_tokens=max_new_tokens,
                    sample=False, stop_ids=(tok.eos_token_id,), batch_size=batch_size)
    res = []
    for seg, p, (rids, smp, _), (trans, finished) in zip(segs, prompts, reasons, outs):
        text, ok = decode_translation(tok, trans)
        res.append(TrainRollout(seg=seg, sample_idx=-1, prompt_ids=p, reason_ids=rids, reason_sampled=smp,
                                trans_ids=trans, reasoning=tok.decode(rids[:-1]) if rids else "",
                                translation=text, parse_ok=ok, finished=finished))
    return res
