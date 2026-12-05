"""Supervised fine-tuning step: cross-entropy on the reference translation.

The example is the chat prompt with thinking switched off, followed by the reference
and the end-of-turn token; the loss covers the reference tokens (token-level mean over
the batch). The whole sequence is run with gradient, so B_back = 6N per token and
B_test = 0.
"""
from __future__ import annotations

import torch

from mtrl.common.flops_accounting import BudgetLedger
from mtrl.common.records import Segment
from mtrl.train.policy import amp, encode_prompt


def encode_example(tok, seg: Segment, lang: dict, template: str, max_tokens: int) -> tuple[list[int], int] | None:
    """(token ids, number of prompt tokens); None if the example is longer than max_tokens."""
    prompt = encode_prompt(tok, seg, lang, template, thinking=False)
    target = tok.encode(seg.ref.strip(), add_special_tokens=False) + [tok.eos_token_id]
    if len(prompt) + len(target) > max_tokens:
        return None
    return prompt + target, len(prompt)


def sft_step(model, opt, sched, examples: list[tuple[list[int], int]], optim: dict,
             ledger: BudgetLedger, pad_id: int) -> dict:
    examples = sorted(examples, key=lambda e: len(e[0]), reverse=True)
    n_targets = sum(len(ids) - n_prompt for ids, n_prompt in examples)
    opt.zero_grad(set_to_none=True)
    loss_sum = 0.0
    for i in range(0, len(examples), optim["micro_batch"]):
        mb = examples[i:i + optim["micro_batch"]]
        L = max(len(ids) for ids, _ in mb)
        x = torch.full((len(mb), L), pad_id, dtype=torch.long)
        att = torch.zeros((len(mb), L), dtype=torch.long)
        rows, cols, tgt = [], [], []
        for j, (ids, n_prompt) in enumerate(mb):
            x[j, :len(ids)] = torch.tensor(ids)
            att[j, :len(ids)] = 1
            for t in range(n_prompt, len(ids)):
                rows.append(j)
                cols.append(t - 1)
                tgt.append(ids[t])
        with amp():
            h = model.model(input_ids=x.cuda(), attention_mask=att.cuda()).last_hidden_state
            logits = model.lm_head(h[torch.tensor(rows), torch.tensor(cols)])
        loss = torch.nn.functional.cross_entropy(logits.float(), torch.tensor(tgt, device=logits.device),
                                                 reduction="sum") / n_targets
        loss.backward()
        loss_sum += loss.item()
        ledger.add_back(sum(len(ids) for ids, _ in mb))
    gn = torch.nn.utils.clip_grad_norm_(model.parameters(), optim["grad_clip"])
    opt.step()
    sched.step()
    opt.zero_grad(set_to_none=True)
    return {"loss": loss_sum, "n_loss_tokens": n_targets, "grad_norm": float(gn), "n_examples": len(examples)}
