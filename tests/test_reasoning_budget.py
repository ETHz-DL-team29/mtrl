from __future__ import annotations

from types import SimpleNamespace

import pytest

torch = pytest.importorskip("torch")

from mtrl.common.records import Segment   # noqa: E402
from mtrl.generation import hf_generate   # noqa: E402
from mtrl.generation.hf_generate import (ReasoningBudgetProcessor, generate_greedy,   # noqa: E402
                                         sample_group)
from mtrl.train.masks import MaskContext, build_mask   # noqa: E402
from mtrl.train.rl import sampled_mask   # noqa: E402

PAD, EOS, CLOSE, UNK = 0, 1, 2, 3
R1, R2, T1, T2, W, NL = 4, 5, 6, 7, 8, 9
ID_TO_STR = {PAD: "", EOS: "", CLOSE: "</think>", R1: "think1 ", R2: "think2 ", T1: "hola ", T2: "mundo",
             W: "wrap ", NL: "\n\n"}
FORCED = [W, W, CLOSE, NL]   # BUDGET_CLOSE = "wrap up" (2 words) + </think> + "\n\n"


@pytest.fixture(autouse=True)
def short_budget_close(monkeypatch):
    monkeypatch.setattr(hf_generate, "BUDGET_CLOSE", "wrap up")


class _Encoding(dict):
    def __init__(self, input_ids, attention_mask):
        super().__init__(input_ids=input_ids, attention_mask=attention_mask)
        self.input_ids = input_ids
        self.attention_mask = attention_mask

    def to(self, device):
        return _Encoding(self.input_ids.to(device), self.attention_mask.to(device))


class _FakeTokenizer:
    pad_token_id = PAD
    eos_token_id = EOS
    unk_token_id = UNK

    def apply_chat_template(self, messages, *, tokenize, add_generation_prompt, enable_thinking):
        return messages[0]["content"]

    def convert_tokens_to_ids(self, token):
        return CLOSE if token == "</think>" else UNK

    def __call__(self, prompts, *, return_tensors, padding, add_special_tokens):
        lens = [max(2, len(p.split())) for p in prompts]
        P = max(lens)
        ids = torch.full((len(prompts), P), PAD, dtype=torch.long)
        att = torch.zeros((len(prompts), P), dtype=torch.long)
        for i, L in enumerate(lens):
            ids[i, P - L:] = R1
            att[i, P - L:] = 1
        return _Encoding(ids, att)

    def encode(self, text, add_special_tokens=False):
        return [NL] if not text.strip() else [W] * len(text.split())

    def batch_decode(self, token_ids, skip_special_tokens=True):
        return ["".join(ID_TO_STR.get(int(t), "") for t in row) for row in token_ids]


class _ScriptedModel:
    """Minimal autoregressive model that follows per-row token plans and runs logits_processor."""

    def __init__(self, plans: list[list[int]], vocab_size: int = 10):
        self.plans = plans
        self.vocab_size = vocab_size
        self.device = torch.device("cpu")
        self.generation_config = SimpleNamespace(eos_token_id=EOS)

    def generate(self, *, input_ids, attention_mask, max_new_tokens, num_return_sequences=1,
                 pad_token_id=PAD, logits_processor=None, **kwargs):
        self.kwargs = kwargs
        seqs = input_ids.repeat_interleave(num_return_sequences, dim=0)
        N = seqs.shape[0]
        assert len(self.plans) == N
        finished = torch.zeros(N, dtype=torch.bool)
        for step in range(max_new_tokens):
            scores = torch.full((N, self.vocab_size), -10.0)
            for i, plan in enumerate(self.plans):
                tok = plan[step] if step < len(plan) else EOS
                scores[i, tok] = 10.0
            for proc in logits_processor or []:
                scores = proc(seqs, scores)
            nxt = scores.argmax(dim=-1)
            nxt = torch.where(finished, torch.full_like(nxt, pad_token_id), nxt)
            seqs = torch.cat([seqs, nxt[:, None]], dim=1)
            finished = finished | (nxt == EOS)
            if finished.all():
                break
        return seqs


def test_processor_forces_closing_only_for_unclosed_active_rows():
    proc = ReasoningBudgetProcessor(_FakeTokenizer(), prompt_len=3, max_reasoning_tokens=3, eos=[EOS])
    assert proc.forced == FORCED and proc.span == (3, 7)
    scores = torch.zeros(4, 10)
    # Before limit: no-op
    before = torch.tensor([[R1, R1, R1, R1, R2]] * 4)
    assert torch.equal(proc(before, scores), scores) and proc.capped is None

    # At limit (3 generated tokens):
    # row 0 closed early, row 1 hit EOS early, row 2 still reasoning, row 3 closed on last allowed token
    seqs = torch.tensor([
        [R1, R1, R1, R1, CLOSE, T1],
        [R1, R1, R1, R1, EOS, PAD],
        [R1, R1, R1, R1, R2, R1],
        [R1, R1, R1, R1, R2, CLOSE],
    ])
    for k, want in enumerate(FORCED):      # the whole closing is forced on row 2 only, token by token
        out = proc(seqs, scores)
        assert proc.capped.tolist() == [False, False, True, False]
        assert all(torch.equal(out[i], scores[i]) for i in (0, 1, 3))
        assert out[2].argmax().item() == want and torch.isneginf(out[2]).sum() == 9
        seqs = torch.cat([seqs, out.argmax(-1, keepdim=True)], dim=1)

    # After the closing: no-op, keeps recorded capped mask
    assert torch.equal(proc(seqs, scores), scores)
    assert proc.capped.tolist() == [False, False, True, False]


def test_sample_group_mixed_budget_alignment_and_masking():
    tok = _FakeTokenizer()
    seg = Segment(seg_id="en-is/dev/0", direction="en-is", src="hello world", ref="halló heimur")
    lang = {"name": "Icelandic"}
    # max_reasoning_tokens=3, max_new_tokens=12:
    # row 0: natural </think> at index 1 -> translation at 2..3 + EOS
    # row 1: keeps reasoning past 3 -> forced closing at 3..6 (wrap wrap </think> \n\n) -> translation at 7..8 + EOS
    # row 2: EOS at index 1 before </think> -> parse_ok False, not capped
    model = _ScriptedModel([
        [R1, CLOSE, T1, T2, EOS],
        [R1, R2, R1, R2, R2, R2, R2, T1, T2, EOS],    # plan entries 3..6 are overridden by the processor
        [R1, EOS],
    ])
    batch = sample_group(model, tok, [seg], [lang], template="{src}", thinking=True, group=3,
                         temperature=0.9, top_p=1.0, rep_penalty=1.0, max_new_tokens=12,
                         model_name="fake", max_reasoning_tokens=3)
    T = batch.tokens.shape[1]
    assert batch.reasoning_capped.tolist() == [False, True, False]
    assert batch.forced_span == (3, 7)
    assert batch.tokens[1, 3:7].tolist() == FORCED
    assert batch.translation_start.tolist() == [2, 6, T]   # forced "\n\n" (6) is after </think>; sampled_mask drops it
    assert [r.reasoning_capped for r in batch.rollouts] == [False, True, False]
    assert [r.parse_ok for r in batch.rollouts] == [True, True, False]
    assert batch.rollouts[0].translation == "hola mundo"
    assert batch.rollouts[1].translation == "hola mundo"
    assert batch.rollouts[2].translation == ""

    # No internal padding holes in attention_mask (contiguous 1s in every row)
    for row in batch.attention_mask:
        ones = row.nonzero().flatten()
        assert int(ones[-1] - ones[0] + 1) == len(ones)

    # sampled_mask drops ONLY the forced closing on capped rows, before any mask or entropy quantile
    sampled = sampled_mask(batch.valid, batch.reasoning_capped, batch.forced_span)
    assert sampled[0, 1].item() is True        # natural </think> stays sampled
    assert not sampled[1, 3:7].any()           # forced closing excluded
    assert batch.valid[1, 3:7].all()           # original valid / attention_mask still keeps it
    assert int(sampled[1].sum()) == 6          # R1 R2 R1 + T1 T2 EOS

    ctx = MaskContext(tokens=batch.tokens, valid=sampled, translation_start=batch.translation_start)
    w_full = build_mask("full", ctx)
    assert w_full[0, 1].item() == 1.0          # natural </think> kept under full mask
    assert (w_full[1, 3:7] == 0.0).all()       # forced closing zeroed
    assert w_full[1, 2].item() == 1.0          # sampled reasoning kept
    assert w_full[1, 7].item() == 1.0          # translation token kept

    w_tr = build_mask("translation", ctx)
    assert (w_tr[1, :7] == 0.0).all() and (w_tr[1, 7:10] == 1.0).all()
    assert (w_tr[2] == 0.0).all()

    # Entropy-based masks must not let forced tokens consume a quantile slot
    ent = torch.linspace(0.1, 0.7, T).unsqueeze(0).repeat(3, 1)
    ent[1, 3:7] = 99.0                         # extreme entropy on the forced closing
    w_hi = build_mask("highent", MaskContext(tokens=batch.tokens, valid=sampled, entropy=ent), q=0.5)
    assert (w_hi[1, 3:7] == 0.0).all()
    assert int(w_hi[1].sum()) == 3             # top 50% of the 6 sampled tokens in row 1

    # block mask indexes into valid positions: the hole neither shrinks L nor excludes the tail
    w_blk_all = build_mask("block", MaskContext(tokens=batch.tokens, valid=sampled,
                                                generator=torch.Generator().manual_seed(0)), q=1.0)
    assert (w_blk_all[1, 3:7] == 0.0).all() and w_blk_all[1, 9].item() == 1.0 and int(w_blk_all[1].sum()) == 6
    for seed in range(10):
        w_blk = build_mask("block", MaskContext(tokens=batch.tokens, valid=sampled,
                                                generator=torch.Generator().manual_seed(seed)), q=0.5)
        assert (w_blk[1, 3:7] == 0.0).all() and int(w_blk[1].sum()) == 3


def test_sample_group_all_finish_before_budget():
    tok = _FakeTokenizer()
    seg = Segment(seg_id="en-is/dev/0", direction="en-is", src="hi", ref="hæ")
    model = _ScriptedModel([[R1, CLOSE, T1, EOS], [CLOSE, T2, EOS]])
    batch = sample_group(model, tok, [seg], [{"name": "Icelandic"}], template="{src}", thinking=True,
                         group=2, temperature=0.9, top_p=1.0, rep_penalty=1.0, max_new_tokens=10,
                         model_name="fake", max_reasoning_tokens=6)
    assert batch.reasoning_capped.tolist() == [False, False]
    assert all(r.parse_ok and not r.reasoning_capped for r in batch.rollouts)


def test_generate_greedy_respects_budget_and_original_order():
    tok = _FakeTokenizer()
    segs = [
        Segment(seg_id="en-is/dev/0", direction="en-is", src="short", ref="stutt"),
        Segment(seg_id="en-is/dev/1", direction="en-is", src="much longer source sentence", ref="lengra"),
    ]
    langs = [{"name": "Icelandic"}, {"name": "Icelandic"}]
    # generate_greedy sorts longest first: seg 1 is row 0 (closing forced at 2..5), seg 0 is row 1 (natural close)
    model = _ScriptedModel([
        [R1, R2, R1, R1, R1, R1, T2, EOS],
        [R1, CLOSE, T1, EOS],
    ])
    rolls = generate_greedy(model, tok, segs, langs, template="{src}", thinking=True,
                            max_new_tokens=10, batch_size=2, model_name="fake", max_reasoning_tokens=2)
    assert [r.seg_id for r in rolls] == ["en-is/dev/0", "en-is/dev/1"]
    assert [r.reasoning_capped for r in rolls] == [False, True]
    assert [r.translation for r in rolls] == ["hola", "mundo"]
    assert all(r.parse_ok for r in rolls)
    assert rolls[1].reasoning == "think1 think2 wrap wrap"


def test_generate_greedy_sampling_passes_settings_and_marks_sample():
    tok = _FakeTokenizer()
    seg = Segment(seg_id="en-is/dev/0", direction="en-is", src="short", ref="stutt")
    model = _ScriptedModel([[R1, CLOSE, T1, EOS]])
    sampling = {"temperature": 1.0, "top_p": 0.95, "top_k": 20}
    rolls = generate_greedy(model, tok, [seg], [{"name": "Icelandic"}], template="{src}", thinking=True,
                            max_new_tokens=10, batch_size=1, model_name="fake", max_reasoning_tokens=2,
                            sampling=sampling)
    assert model.kwargs["do_sample"] is True and {k: model.kwargs[k] for k in sampling} == sampling
    assert rolls[0].sample_idx == 0 and rolls[0].temperature == 1.0 and rolls[0].translation == "hola"


def test_evaluate_summarize_tracks_reasoning_capped():
    pytest.importorskip("sacrebleu")
    from mtrl.train.evaluate import summarize

    rows = [
        {"direction": "en-is", "ref": "halló", "hyp": "halló", "gate_ok": True, "gate_reason": "ok",
         "ym_gate_ok": True, "finish_reason": "stop", "qe": 2.0, "metricx_ref": 1.0, "reward": 0.92,
         "reasoning_capped": True},
        {"direction": "en-is", "ref": "heimur", "hyp": "heimur", "gate_ok": True, "gate_reason": "ok",
         "ym_gate_ok": True, "finish_reason": "stop", "qe": 3.0, "metricx_ref": 2.0, "reward": 0.88,
         "reasoning_capped": False},
    ]
    s = summarize(rows)
    assert s["en-is"]["reasoning_capped"] == 0.5 and s["all"]["reasoning_capped"] == 0.5
