"""Exercise the real multi-epoch update on fixed CPU rollouts."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from mtrl.common.train_config import load_train_config, validate
from mtrl.generation.hf_generate import Batch
from mtrl.train import rl

torch = pytest.importorskip("torch")
CONFIGS = Path(__file__).resolve().parents[1] / "configs/train/performance"


@pytest.mark.parametrize("section,key,value", [
    ("algorithm", "reuse_first_epoch_logprobs", "yes"),
    ("algorithm", "ppo_epochs", 1),
    ("algorithm", "translation_prefix", True),
    ("adapter", "dropout", 0.1),
    ("mask", "name", "highent"),
    ("mask", "name", "lowent"),
])
def test_reuse_rejects_incompatible_options(section, key, value):
    cfg = load_train_config(CONFIGS / "standard_reuse.yaml", "local_4070S_12G").train
    getattr(cfg, section)[key] = value
    with pytest.raises(ValueError, match="reuse_first_epoch_logprobs"):
        validate(cfg)


def test_short_batch_uses_padded_width():
    run = load_train_config(CONFIGS / "standard_adaptive.yaml", "local_4070SAdaptive_12G")
    session = rl.Session(run, None, None, None, [], 0, [], [])
    assert session.micro_batch(112) == 4
    assert session.micro_batch(113) == 2


@pytest.mark.parametrize("method", ["standard", "shared_prompt"])
@pytest.mark.parametrize("bonus", [0.0, 0.01])
def test_reuse_matches_both_optimizer_steps(monkeypatch, method, bonus):
    # Two groups, three rows per group and a partial last micro-batch.
    tokens = torch.tensor([[1, 2], [2, 0], [3, 1]])
    valid = tokens != 0
    prompt = torch.ones(3, 2, dtype=torch.long)
    rows = [SimpleNamespace(finish_reason="stop", translation="")] * 3
    batches = [Batch(torch.cat((prompt, t), 1), torch.cat((prompt, valid), 1), t, valid, 2, rows)
               for t in (tokens, tokens.flip(0))]
    scores = [dict(gate_reason="ok", gate_ok=True, metricx=1.0)] * 6
    adv = torch.tensor([[1., -1., 0.], [-0.5, -0.5, 1.]])
    cost = dict(attempts=1, rollout_tokens=22, metricx_tokens=6, sec_gen=0, sec_score=0)
    monkeypatch.setattr(rl, "_sample_until_signal", lambda *args: (
        batches, scores, adv, adv, torch.tensor([True, True]), cost))
    monkeypatch.setattr(rl, "encode_prefix", lambda *args: object())
    monkeypatch.setattr(rl, "checkpoint", lambda *args: None)
    monkeypatch.setattr(torch.Tensor, "cuda", lambda self: self)
    monkeypatch.setattr(torch.cuda, "max_memory_allocated", lambda: 0)

    def execute(suffix):
        run = load_train_config(CONFIGS / f"{method}{suffix}.yaml", "local_4070S_12G")
        run.train.schedule["steps"] = 1
        run.train.algorithm.update(group=3, prompts_per_step=2, ent_coef=bonus)
        model = torch.nn.Embedding.from_pretrained(torch.tensor([[0.], [0.1], [0.2], [0.4]]), freeze=False)
        optim = torch.optim.SGD(model.parameters(), lr=0.3)
        s = rl.Session(run, None, model, optim, list(model.parameters()), 0, [], [],
                       scaler=torch.amp.GradScaler("cuda", enabled=False))
        states, calls, log = [], [], {}
        optim.register_step_post_hook(lambda *args: states.append(model.weight.detach().clone()))

        def logprobs(model, inputs, mask, targets, *, want_entropy, prefix):
            calls.append(torch.is_grad_enabled())
            p = model.weight[:, 0].log_softmax(0)
            entropy = -(p.exp() * p).sum().expand_as(targets) if want_entropy else None
            return p[targets], entropy

        monkeypatch.setattr(rl, "start", lambda *args, **kwargs: s)
        monkeypatch.setattr(rl, "token_logprobs", logprobs)
        monkeypatch.setattr(s, "log", lambda _, rec: log.update(rec))
        rl.train(run)
        return torch.stack(states), calls, log

    before, calls, base = execute("")
    after, reused, fast = execute("_reuse")
    assert len(after) == 2 and not torch.equal(after[0], after[1])
    torch.testing.assert_close(before, after, rtol=0, atol=0)
    assert calls == [False] * 4 + [True] * 8 and reused == [True] * 8
    for key in ("ratio", "clip_frac", "loss", "entropy", "B_test_flops"):
        assert fast[key] == base[key]
    prefix = base["n_prefix_tokens"]
    assert base["B_back_flops"] - fast["B_back_flops"] == 2 * 2e9 * (22 - 2 * prefix)
