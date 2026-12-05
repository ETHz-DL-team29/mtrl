"""Policy model for training: loading, prompt encoding and batched generation (HF).

Training uses Hugging Face directly instead of vLLM, because rollouts must come from
the weights that are being updated. Weights are kept in fp32 (bf16 parameters lose
updates of size lr ~1e-5); forward passes run under bf16 autocast.

Qwen3.5 is a hybrid of attention and recurrent (gated delta rule) layers. Left padding,
right padding and continuing from a cached prefix were checked on Qwen3.5-0.8B to
reproduce the unpadded logits to ~1e-5, which the batching below relies on.
"""
from __future__ import annotations

import torch

from mtrl.common.records import Segment
from mtrl.generation.prompting import THINK_CLOSE, THINK_OPEN, build_messages, strip_wrappers


AUTOCAST = True   # bf16 autocast for all policy passes; scripts/checks switch it off to test exactness in fp32


def amp():
    return torch.autocast("cuda", dtype=torch.bfloat16, enabled=AUTOCAST)


def load_policy(name_or_path: str):
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(name_or_path)
    model = AutoModelForCausalLM.from_pretrained(name_or_path, dtype=torch.float32).to("cuda")
    model.eval()   # no dropout in Qwen3.5; eval mode keeps generation and updates consistent
    return model, tok


def think_close_id(tok) -> int:
    ids = tok.encode(THINK_CLOSE, add_special_tokens=False)
    if len(ids) != 1:
        raise ValueError(f"{THINK_CLOSE} is not a single token for this tokenizer")
    return ids[0]


def encode_prompt(tok, seg: Segment, lang: dict, template: str, thinking: bool) -> list[int]:
    text = tok.apply_chat_template(build_messages(seg, lang, template), tokenize=False,
                                   add_generation_prompt=True, enable_thinking=thinking)
    return tok.encode(text, add_special_tokens=False)


def decode_translation(tok, trans_ids: list[int]) -> tuple[str, bool]:
    """Text of the answer part and parse_ok (False if stray think tags appear in it)."""
    text = tok.decode(trans_ids, skip_special_tokens=False)
    ok = THINK_OPEN not in text and THINK_CLOSE not in text
    text = tok.decode(trans_ids, skip_special_tokens=True)
    return strip_wrappers(text.replace(THINK_OPEN, " ").replace(THINK_CLOSE, " ")), ok


@torch.no_grad()
def generate(model, tok, contexts: list[list[int]], *, max_new_tokens: int, sample: bool,
             temperature: float = 1.0, top_p: float = 1.0, stop_ids: tuple[int, ...],
             batch_size: int) -> list[tuple[list[int], bool]]:
    """Continue every context. Returns (new token ids up to and including the first stop
    token, finished) per context; finished is False when max_new_tokens was reached."""
    out: list = [None] * len(contexts)
    order = sorted(range(len(contexts)), key=lambda i: len(contexts[i]), reverse=True)
    pad = tok.pad_token_id
    kw = dict(do_sample=True, temperature=temperature, top_p=top_p, top_k=0) if sample else \
        dict(do_sample=False, temperature=None, top_p=None, top_k=None)
    for b in range(0, len(order), batch_size):
        idx = order[b:b + batch_size]
        L = max(len(contexts[i]) for i in idx)
        ids = torch.full((len(idx), L), pad, dtype=torch.long)
        att = torch.zeros((len(idx), L), dtype=torch.long)
        for j, i in enumerate(idx):          # left padding: generation continues at the right edge
            n = len(contexts[i])
            ids[j, L - n:] = torch.tensor(contexts[i])
            att[j, L - n:] = 1
        with amp():
            seqs = model.generate(input_ids=ids.cuda(), attention_mask=att.cuda(),
                                  max_new_tokens=max_new_tokens, eos_token_id=list(stop_ids),
                                  pad_token_id=pad, repetition_penalty=1.0, **kw)
        for j, i in enumerate(idx):
            new, finished = [], False
            for t in seqs[j, L:].tolist():
                new.append(t)
                if t in stop_ids:
                    finished = True
                    break
            out[i] = (new, finished)
    return out
