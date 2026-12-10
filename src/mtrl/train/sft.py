"""LoRA SFT on (source, reference) pairs: cross-entropy on the reference tokens only.

The prompt is built exactly as in generation (chat template, thinking switch); the
target is the reference followed by the chat template's end-of-turn token. One step = one
optimizer update over batch_size x grad_accum examples, taken in a seeded shuffled order
(an epoch is one pass over all training segments). B_back counts every executed token
(prompt + target, no padding): the prompt runs forward and backward too.
"""
from __future__ import annotations

import json
import random
import time

from mtrl.common.flops_accounting import train_flops
from mtrl.train.common import checkpoint, start, validate


def end_of_turn_id(tok) -> int:
    """The token the chat template puts after an assistant message (<|im_end|> for Qwen)."""
    marker = "\x00"
    text = tok.apply_chat_template([{"role": "user", "content": "x"}, {"role": "assistant", "content": marker}],
                                   tokenize=False)
    after = text[text.rindex(marker) + len(marker):]
    return tok(after, add_special_tokens=False).input_ids[0]


def encode_example(tok, seg, lang, template, thinking, max_len, eot, reasoning=None, reasoning_loss=False):
    """Prompt tokens are masked out of the loss. `reasoning` (thinking on only): text the model
    wrote after `<think>\n`, up to and including `</think>\n\n`; it goes between the prompt and
    the reference and is masked out too, so only the translation is trained, unless
    `reasoning_loss`: then it is part of the target (self-distillation of the base model's reasoning)."""
    from mtrl.generation.hf_generate import chat_prompts

    prompt = chat_prompts(tok, [seg], [lang], template, thinking)[0]
    target = seg.ref
    if reasoning_loss:
        target = (reasoning or "") + target
    else:
        prompt += reasoning or ""
    p_ids = tok(prompt, add_special_tokens=False).input_ids
    t_ids = tok(target, add_special_tokens=False).input_ids + [eot]
    if len(p_ids) >= max_len:
        raise ValueError(f"{seg.seg_id}: prompt has {len(p_ids)} tokens, sft.max_len={max_len} leaves no target")
    ids = (p_ids + t_ids)[:max_len]
    labels = ([-100] * len(p_ids) + t_ids)[:max_len]
    return ids, labels


def load_reasoning(path) -> dict[str, str]:
    """seg_id -> completion prefix up to and including `</think>\n\n`, from an eval_adapter
    rollouts.jsonl run with thinking on (greedy, one row per segment); rows without `</think>` skipped."""
    from mtrl.common.jsonl_io import read_jsonl
    from mtrl.generation.hf_generate import THINK_CLOSE

    out = {}
    for r in read_jsonl(path):
        raw = r["raw_output"]
        if THINK_CLOSE in raw:
            out[r["seg_id"]] = raw[:raw.index(THINK_CLOSE) + len(THINK_CLOSE)] + "\n\n"
    return out


def collate(examples, pad_id):
    import torch

    L = max(len(i) for i, _ in examples)
    ids = torch.full((len(examples), L), pad_id, dtype=torch.long)
    att = torch.zeros((len(examples), L), dtype=torch.long)
    lab = torch.full((len(examples), L), -100, dtype=torch.long)
    for j, (i, lb) in enumerate(examples):
        ids[j, :len(i)] = torch.tensor(i)
        att[j, :len(i)] = 1
        lab[j, :len(lb)] = torch.tensor(lb)
    return ids.cuda(), att.cuda(), lab.cuda()


def example_order(n: int, seed: int, epoch: int) -> list[int]:
    order = list(range(n))
    random.Random(seed * 7919 + epoch).shuffle(order)
    return order


class ExampleStream:
    """Global example index -> segment, one seeded shuffle per epoch (cached)."""

    def __init__(self, segs, seed: int):
        self.segs, self.seed = segs, seed
        self.epoch, self.order = None, None

    def __getitem__(self, g: int):
        epoch = g // len(self.segs)
        if epoch != self.epoch:
            self.epoch, self.order = epoch, example_order(len(self.segs), self.seed, epoch)
        return self.segs[self.order[g % len(self.segs)]]


def train(run) -> None:
    import torch

    s = start(run, need_scorer=False)
    t = s.cfg
    sc, sched = t.sft, t.schedule
    segs = [x for x in s.train_segs if x.ref]
    reasoning = None
    if sc.get("reasoning_from"):     # #25: train only on segments with a reasoning pass of the base model
        reasoning = load_reasoning(sc["reasoning_from"])
        segs = [x for x in segs if x.seg_id in reasoning]
        print(f"[sft] {len(segs)} segments with reasoning from {sc['reasoning_from']}", flush=True)
        if not t.thinking:          # control arm: the same segments, plain targets
            reasoning = None
    stream = ExampleStream(segs, t.seed)
    eot = end_of_turn_id(s.tok)
    per_step = sc["batch_size"] * sc["grad_accum"]
    n_params = t.model["n_params"]
    step = s.start_step - 1
    try:
        for step in range(s.start_step, sched["steps"]):
            if s.out_of_time():
                print(f"[sft] max_hours reached at step {step}", flush=True)
                step -= 1
                break
            t0 = time.time()
            s.optimizer.zero_grad(set_to_none=True)
            loss_sum, n_tok, n_exec = 0.0, 0, 0
            for micro in range(sc["grad_accum"]):
                examples = []
                for k in range(sc["batch_size"]):
                    seg = stream[step * per_step + micro * sc["batch_size"] + k]      # global example index
                    examples.append(encode_example(s.tok, seg, s.lang_of(seg), t.prompt_template, t.thinking,
                                                   sc["max_len"], eot,
                                                   reasoning=reasoning[seg.seg_id] if reasoning else None,
                                                   reasoning_loss=sc.get("reasoning_loss", False)))
                ids, att, lab = collate(examples, s.tok.pad_token_id)
                out = s.model(input_ids=ids, attention_mask=att, labels=lab, use_cache=False)
                if run.env.dtype != "fp16" and not torch.isfinite(out.loss):     # fp16: the loss scaler handles inf
                    raise FloatingPointError(f"non-finite SFT loss at step {step}")
                s.backward(out.loss / sc["grad_accum"])
                loss_sum += float(out.loss)
                n_tok += int((lab != -100).sum())
                n_exec += int(att.sum())
            gn = s.optimizer_step()
            rec = {"step": step, "loss": loss_sum / sc["grad_accum"], "grad_norm": gn, "n_target_tokens": n_tok,
                   "n_exec_tokens": n_exec, "epoch": round((step + 1) * per_step / len(segs), 3),
                   "loss_scale": float(s.scaler.get_scale()), "B_back_flops": train_flops(n_exec, n_params),
                   "sec": round(time.time() - t0, 2), "vram_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2)}
            s.log("train_log.jsonl", rec)
            if step % sched.get("log_every", 1) == 0:
                print("[sft]", json.dumps(rec), flush=True)
            if (step + 1) % sched["ckpt_every"] == 0:
                checkpoint(s, step)
            if sched.get("val_every") and (step + 1) % sched["val_every"] == 0:
                validate(s, step)
        if step >= s.start_step and (step + 1) % sched["ckpt_every"] != 0:   # not saved in the loop
            checkpoint(s, step)
        print(f"[sft] done: {t.run_name} at step {step} ({(time.time() - s.t0) / 3600:.2f} h)", flush=True)
    finally:
        s.close()
