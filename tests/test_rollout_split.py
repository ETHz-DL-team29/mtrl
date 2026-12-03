from types import SimpleNamespace

import pytest

torch = pytest.importorskip("torch")

from mtrl.common.records import Rollout   # noqa: E402
from mtrl.generation.hf_generate import Batch, eos_ids, split_groups   # noqa: E402

PAD = 0


def _rollout(n_prompt):
    return Rollout(seg_id="x", sample_idx=0, model="m", thinking=False, temperature=1.0, raw_output="",
                   reasoning="", translation="", n_prompt_tokens=n_prompt, n_reasoning_tokens=0,
                   n_translation_tokens=0, finish_reason="stop", parse_ok=True)


def test_split_groups_removes_each_prompts_left_padding():
    G, P, T = 2, 4, 3
    prompt = torch.tensor([[PAD, PAD, 5, 6], [PAD, PAD, 5, 6], [7, 8, 9, 6], [7, 8, 9, 6]])  # prompts of 2 and 4 tokens
    tokens = torch.tensor([[1, 2, 3], [1, 3, PAD], [2, 2, 3], [3, PAD, PAD]])
    valid = tokens != PAD
    prompt_att = (prompt != PAD).long()
    batch = Batch(input_ids=torch.cat([prompt, tokens], 1), attention_mask=torch.cat([prompt_att, valid.long()], 1),
                  tokens=tokens, valid=valid, prompt_len=P,
                  rollouts=[_rollout(2), _rollout(2), _rollout(4), _rollout(4)])
    a, b = split_groups(batch, G)
    assert a.prompt_len == 2 and torch.equal(a.input_ids, torch.tensor([[5, 6, 1, 2, 3], [5, 6, 1, 3, PAD]]))
    assert bool(a.attention_mask[:, :2].all()) and torch.equal(a.tokens, tokens[:2])
    assert b.prompt_len == 4 and torch.equal(b.input_ids, batch.input_ids[2:])
    assert a.rollouts == batch.rollouts[:2] and b.rollouts == batch.rollouts[2:]
    assert sum(int(x.attention_mask.sum()) for x in (a, b)) == int(batch.attention_mask.sum())


def test_eos_ids_include_the_tokenizers_end_of_turn():
    model = SimpleNamespace(generation_config=SimpleNamespace(eos_token_id=248044))
    tok = SimpleNamespace(eos_token_id=248046)
    assert eos_ids(tok, model) == [248044, 248046]
