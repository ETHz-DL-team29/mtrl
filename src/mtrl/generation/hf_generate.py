"""Generation with Hugging Face transformers: training rollouts and adapter evaluation.

vLLM (mtrl.generation.vllm_generate) is faster but cannot run on the 1080 Ti cluster and
does not see a LoRA adapter while it is being trained; this backend works everywhere and
returns the token ids the policy-gradient loss needs.
"""
from __future__ import annotations

from dataclasses import dataclass

from mtrl.common.records import Rollout, Segment
from mtrl.generation.prompting import build_messages, parse_output


@dataclass
class Batch:
    """Token-level view of N = len(rollouts) completions (row i <-> rollouts[i])."""
    input_ids: object        # [N, P + T] prompt (left-padded) + completion
    attention_mask: object   # [N, P + T]
    tokens: object           # [N, T] completion ids (padding after EOS)
    valid: object            # [N, T] bool: completion tokens up to and including the first EOS
    prompt_len: int          # P
    rollouts: list           # [Rollout]
    translation_start: object = None   # [N] long with thinking on: first token after </think>,
                                       # T if the rollout never closed its reasoning; None without thinking
    reasoning_capped: object = None    # [N] bool when max_reasoning_tokens is set: True if the closing was forced
    forced_span: tuple = None          # (start, end) completion positions forced on capped rows


def chat_prompts(tok, segs: list[Segment], lang_cfgs: list[dict], template: str, thinking: bool):
    return [tok.apply_chat_template(build_messages(s, lang, template), tokenize=False,
                                    add_generation_prompt=True, enable_thinking=thinking)
            for s, lang in zip(segs, lang_cfgs)]


def eos_ids(tok, model) -> list[int]:
    """generation_config's EOS ids plus the tokenizer's. Qwen3.5's generation_config has only
    <|endoftext|>; an SFT adapter trained to end its turn with <|im_end|> never emits it, so
    generate() must be given both or it decodes every row to max_new_tokens."""
    ids = model.generation_config.eos_token_id
    ids = list(ids) if isinstance(ids, (list, tuple)) else [ids]
    return sorted({i for i in ids + [tok.eos_token_id] if i is not None})


THINK_CLOSE = "</think>"


def _think_close_id(tok) -> int:
    close = tok.convert_tokens_to_ids(THINK_CLOSE)
    if close is None or close == tok.unk_token_id:
        raise ValueError(f"tokenizer has no {THINK_CLOSE} token; thinking mode needs it")
    return int(close)


BUDGET_CLOSE = "\n\nConsidering the limited time, I have to give the translation now.\n"
# Forced on rows still reasoning at the budget, then </think> and "\n\n" as in the chat template.
# A bare </think> mid-sentence is often ignored: the model keeps reasoning after it.


class ReasoningBudgetProcessor:
    """From completion position `max_reasoning_tokens`, force BUDGET_CLOSE + `</think>\n\n` on rows
    that have not already closed reasoning or stopped on EOS. Single-pass: preserves KV /
    recurrent caches. `capped` and `span` say which rows and positions were forced."""

    def __init__(self, tok, prompt_len: int, max_reasoning_tokens: int, eos: list[int]):
        self.close_id = _think_close_id(tok)
        self.forced = (tok.encode(BUDGET_CLOSE, add_special_tokens=False) + [self.close_id]
                       + tok.encode("\n\n", add_special_tokens=False))
        self.prompt_len = prompt_len
        self.span = (max_reasoning_tokens, max_reasoning_tokens + len(self.forced))
        self.eos = eos
        self.capped = None

    def __call__(self, input_ids, scores):
        import torch

        k = input_ids.shape[1] - self.prompt_len - self.span[0]
        if not 0 <= k < len(self.forced):
            return scores
        if k == 0:
            gen = input_ids[:, self.prompt_len:]
            has_closed = (gen == self.close_id).any(dim=1)
            has_eos = torch.isin(gen, torch.tensor(self.eos, device=input_ids.device)).any(dim=1)
            self.capped = ~has_closed & ~has_eos
        if self.capped.any():
            scores = scores.clone()
            scores[self.capped] = float("-inf")
            scores[self.capped, self.forced[k]] = 0.0
        return scores


def translation_starts(tok, tokens):
    """[N] index of the first token after </think> in each completion; T when there is none
    (a rollout cut off by max_new_tokens inside its reasoning has no translation tokens)."""
    import torch

    close = _think_close_id(tok)
    hit = tokens == close
    T = tokens.shape[1]
    first = torch.where(hit.any(1), hit.int().argmax(1) + 1, torch.full_like(hit[:, 0], T, dtype=torch.long))
    return first.clamp(max=T)


def completion_mask(tokens, eos: list[int]):
    """([N, T] bool True up to and including the first EOS, [N] bool row contains an EOS)."""
    import torch

    is_eos = torch.isin(tokens, torch.tensor(eos, device=tokens.device))
    after = torch.cumsum(is_eos.int(), dim=1) - is_eos.int()   # EOS seen strictly before t
    return after == 0, is_eos.any(dim=1).tolist()


def _rollouts(tok, segs, texts, valid, stopped, *, model_name, thinking, temperature, n_prompt, sample_idx,
              capped=None):
    out = []
    for i, (seg, text) in enumerate(zip(segs, texts)):
        reasoning, translation, ok = parse_output(text, thinking)
        n_tr = len(tok.encode(translation, add_special_tokens=False)) if translation else 0
        n_all = int(valid[i].sum())
        out.append(Rollout(seg_id=seg.seg_id, sample_idx=sample_idx(i), model=model_name, thinking=thinking,
                           temperature=temperature, raw_output=text, reasoning=reasoning,
                           translation=translation, n_prompt_tokens=n_prompt[i],
                           n_reasoning_tokens=max(n_all - n_tr, 0) if thinking else 0,
                           n_translation_tokens=n_tr, finish_reason="stop" if stopped[i] else "length",
                           parse_ok=ok, reasoning_capped=bool(capped[i]) if capped is not None else False))
    return out


def sample_group(model, tok, segs: list[Segment], lang_cfgs: list[dict], *, template: str,
                 thinking: bool, group: int, temperature: float, top_p: float,
                 rep_penalty: float, max_new_tokens: int, model_name: str,
                 max_reasoning_tokens: int | None = None) -> Batch:
    """G samples for each of the B segments; rows are segment-major (b * G + g)."""
    import torch

    enc = tok(chat_prompts(tok, segs, lang_cfgs, template, thinking), return_tensors="pt",
              padding=True, add_special_tokens=False).to(model.device)   # the chat template has its specials
    P = enc.input_ids.shape[1]
    eos = eos_ids(tok, model)
    proc = ReasoningBudgetProcessor(tok, P, max_reasoning_tokens, eos) if max_reasoning_tokens is not None else None
    extra = {"logits_processor": [proc]} if proc is not None else {}
    with torch.no_grad():   # not inference_mode: the sequences feed the loss forward afterwards
        seqs = model.generate(**enc, do_sample=True, temperature=temperature, top_p=top_p, top_k=0,
                              repetition_penalty=rep_penalty, max_new_tokens=max_new_tokens,
                              num_return_sequences=group, pad_token_id=tok.pad_token_id, eos_token_id=eos, **extra)
    tokens = seqs[:, P:]
    valid, stopped = completion_mask(tokens, eos)
    capped = None
    if proc is not None:
        capped = proc.capped if proc.capped is not None else torch.zeros(tokens.shape[0], dtype=torch.bool,
                                                                         device=tokens.device)
    texts = tok.batch_decode(torch.where(valid, tokens, tok.pad_token_id), skip_special_tokens=True)
    prompt_att = enc.attention_mask.repeat_interleave(group, dim=0)
    rep_segs = [s for s in segs for _ in range(group)]
    n_prompt = prompt_att.sum(1).tolist()
    rolls = _rollouts(tok, rep_segs, texts, valid, stopped, model_name=model_name, thinking=thinking,
                      temperature=temperature, n_prompt=n_prompt, sample_idx=lambda i: i % group,
                      capped=capped.tolist() if capped is not None else None)
    return Batch(input_ids=seqs, attention_mask=torch.cat([prompt_att, valid.long()], dim=1),
                 tokens=tokens, valid=valid, prompt_len=P, rollouts=rolls,
                 translation_start=translation_starts(tok, tokens) if thinking else None,
                 reasoning_capped=capped, forced_span=proc.span if proc is not None else None)


def split_groups(batch: Batch, group: int) -> list[Batch]:
    """One Batch per prompt from a segment-major sample_group over several prompts, each with
    its prompt's left padding removed: the same tensors a sample_group on that prompt alone gives."""
    out = []
    for b in range(len(batch.rollouts) // group):
        rows = slice(b * group, (b + 1) * group)
        pad = batch.prompt_len - batch.rollouts[b * group].n_prompt_tokens
        out.append(Batch(input_ids=batch.input_ids[rows, pad:], attention_mask=batch.attention_mask[rows, pad:],
                         tokens=batch.tokens[rows], valid=batch.valid[rows], prompt_len=batch.prompt_len - pad,
                         rollouts=batch.rollouts[rows],
                         translation_start=None if batch.translation_start is None else batch.translation_start[rows],
                         reasoning_capped=None if batch.reasoning_capped is None else batch.reasoning_capped[rows],
                         forced_span=batch.forced_span))
    return out


def select_rows(batch: Batch, rows: list[int]) -> Batch:
    """The Batch of the given rollouts (rows) of one group; padding columns are kept."""
    pick = lambda x: None if x is None else x[rows]   # noqa: E731
    return Batch(input_ids=batch.input_ids[rows], attention_mask=batch.attention_mask[rows],
                 tokens=batch.tokens[rows], valid=batch.valid[rows], prompt_len=batch.prompt_len,
                 rollouts=[batch.rollouts[i] for i in rows], translation_start=pick(batch.translation_start),
                 reasoning_capped=pick(batch.reasoning_capped), forced_span=batch.forced_span)


def generate_greedy(model, tok, segs: list[Segment], lang_cfgs: list[dict], *, template: str,
                    thinking: bool, max_new_tokens: int, batch_size: int, model_name: str,
                    max_reasoning_tokens: int | None = None, sampling: dict | None = None,
                    decode_kwargs: dict | None = None) -> list[Rollout]:
    """One output per segment, longest prompts first to surface OOM early. Greedy (sample_idx = -1)
    unless `sampling` ({temperature, top_p, top_k}) is given: then one sample (sample_idx = 0).
    `decode_kwargs` go to `model.generate` as is (e.g. {no_repeat_ngram_size: 4})."""
    import torch

    order = sorted(range(len(segs)), key=lambda i: len(segs[i].src), reverse=True)
    out: list = [None] * len(segs)
    eos = eos_ids(tok, model)
    for b in range(0, len(order), batch_size):
        idx = order[b:b + batch_size]
        bs = [segs[i] for i in idx]
        enc = tok(chat_prompts(tok, bs, [lang_cfgs[i] for i in idx], template, thinking),
                  return_tensors="pt", padding=True, add_special_tokens=False).to(model.device)
        P = enc.input_ids.shape[1]
        proc = (ReasoningBudgetProcessor(tok, P, max_reasoning_tokens, eos)
                if max_reasoning_tokens is not None else None)
        extra = {"logits_processor": [proc]} if proc is not None else {}
        with torch.inference_mode():
            seqs = model.generate(**enc, max_new_tokens=max_new_tokens, pad_token_id=tok.pad_token_id, eos_token_id=eos,
                                  **({"do_sample": True, **sampling} if sampling else {"do_sample": False}), **extra,
                                  **(decode_kwargs or {}))
        tokens = seqs[:, P:]
        valid, stopped = completion_mask(tokens, eos)
        capped = None
        if proc is not None:
            capped = proc.capped.tolist() if proc.capped is not None else [False] * len(bs)
        texts = tok.batch_decode(torch.where(valid, tokens, tok.pad_token_id), skip_special_tokens=True)
        rolls = _rollouts(tok, bs, texts, valid, stopped, model_name=model_name, thinking=thinking,
                          temperature=sampling["temperature"] if sampling else 0.0,
                          n_prompt=enc.attention_mask.sum(1).tolist(), sample_idx=lambda i: 0 if sampling else -1,
                          capped=capped)
        for i, r in zip(idx, rolls):
            out[i] = r
    return out
