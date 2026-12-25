"""No download or CUDA. Exercise both attention types and actual cache mutations."""
import inspect
from types import SimpleNamespace

import pytest


@pytest.fixture
def hybrid(monkeypatch):
    torch = pytest.importorskip("torch")
    tf = pytest.importorskip("transformers", minversion="5.19")
    from transformers.models.qwen3_5 import modeling_qwen3_5 as q

    for name in ("causal_conv1d_fn", "causal_conv1d_update", "torch_chunk_gated_delta_rule",
                 "torch_recurrent_gated_delta_rule"):
        monkeypatch.setattr(q, name, inspect.unwrap(getattr(q, name)))
    cfg = tf.Qwen3_5TextConfig(
        vocab_size=64, hidden_size=32, intermediate_size=48, num_hidden_layers=3,
        num_attention_heads=2, num_key_value_heads=1, head_dim=16,
        linear_num_key_heads=2, linear_num_value_heads=2, linear_key_head_dim=8, linear_value_head_dim=8,
        layer_types=["linear_attention", "full_attention", "linear_attention"],
        rope_parameters={"rope_type": "default", "rope_theta": 10000,
                         "mrope_section": [2, 1, 1], "partial_rotary_factor": 1.0})
    cfg._attn_implementation = "sdpa"
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(791)
        model = tf.Qwen3_5ForCausalLM(cfg).train()
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    ids = torch.tensor([[2, 3, 4, 5, 6, 7, 8, 9], [2, 3, 4, 5, 6, 1, 0, 0], [2, 3, 4, 5, 6, 4, 7, 0]])
    att = ids.ne(0).long()
    batch = SimpleNamespace(input_ids=ids, prompt_len=5)
    w = torch.tensor([1., -.5, -.2])[:, None] * att[:, 5:]

    return model, batch, att, w


def test_hybrid_cache_matches_full_backward(hybrid):
    from mtrl.train.rl import encode_prefix, token_logprobs
    import torch

    model, batch, att, w = hybrid
    ids = batch.input_ids

    def run(kind):
        model.zero_grad(set_to_none=True)
        prefix = None if kind == "full" else encode_prefix(model, batch, differentiable=kind == "grad")
        logps = []
        for sl in (slice(0, 2), slice(2, 3)):
            lp, _ = token_logprobs(model, ids[sl], att[sl], ids[sl, 5:], want_entropy=False, prefix=prefix)
            (lp * w[sl]).sum().backward()
            logps.append(lp.detach())
        if kind == "grad":
            prefix.backward()
            assert {k for _, k, _, x in prefix.edges if x.grad.abs().max() > 0} == {
                "keys", "values", "conv_states", "recurrent_states"}
        assert model.is_gradient_checkpointing
        return torch.cat(logps)[w != 0], {k: x.grad.clone() for k, x in model.named_parameters() if x.grad is not None}

    lp, gradients = run("full")
    lp2, gradients2 = run("grad")
    torch.testing.assert_close(lp, lp2, atol=2e-6, rtol=1e-5)
    torch.testing.assert_close(gradients, gradients2, atol=3e-6, rtol=1e-4)
    _, stopped = run("stop")
    assert any((gradients[k] - stopped[k]).norm() > 1e-5 for k in gradients)


def test_reject_detached_or_partial_state():
    torch = pytest.importorskip("torch")
    from mtrl.train.prompt_gradient import PromptGradient

    layer = SimpleNamespace(keys=torch.zeros(1, requires_grad=True))
    cache = SimpleNamespace(layers=[layer])
    with pytest.raises(TypeError):
        PromptGradient(cache)
    layer.values = layer.keys.detach()
    with pytest.raises(ValueError, match="Detached"):
        PromptGradient(cache)


def test_two_updates_and_budget(hybrid, monkeypatch):
    import copy
    from pathlib import Path

    import torch
    from mtrl.common.train_config import load_train_config
    from mtrl.generation.hf_generate import Batch
    from mtrl.train import rl

    model, source, att, _ = hybrid
    ids = source.input_ids
    rows = [SimpleNamespace(finish_reason="stop", translation="test")] * 3
    batch = Batch(ids, att, ids[:, 5:], att[:, 5:].bool(), 5, rows)
    scores = [dict(gate_reason="ok", gate_ok=True, metricx=1.) for _ in rows]
    cost = dict(attempts=1, rollout_tokens=21, metricx_tokens=6, sec_gen=0, sec_score=0)
    adv = torch.tensor([[1., -.25, -.75]])
    monkeypatch.setattr(rl, "_sample_until_signal", lambda *args: (
        [batch], scores, adv, adv, torch.tensor([True]), cost))
    monkeypatch.setattr(rl, "checkpoint", lambda *args: None)
    monkeypatch.setattr(torch.Tensor, "cuda", lambda self: self)
    monkeypatch.setattr(torch.cuda, "max_memory_allocated", lambda: 0)

    def execute(arm):
        config = Path(__file__).resolve().parents[1] / f"configs/train/prompt_budget/{arm}.yaml"
        run = load_train_config(config, "local_4070S_12G")
        run.train.schedule["steps"] = 1
        run.train.algorithm["group"] = 3
        m = copy.deepcopy(model)
        optim = torch.optim.SGD(m.parameters(), lr=.03)
        states, log = [], {}
        optim.register_step_post_hook(lambda *args: states.append(torch.cat(
            [p.detach().flatten() for p in m.parameters()])))
        s = rl.Session(run, None, m, optim, list(m.parameters()), 0, [], [],
                       scaler=torch.amp.GradScaler("cuda", enabled=False))
        monkeypatch.setattr(rl, "start", lambda *args, **kwargs: s)
        monkeypatch.setattr(s, "log", lambda _, rec: log.update(rec))
        rl.train(run)
        assert len(states) == 2
        return torch.stack(states), log["B_back_flops"]

    full, f = execute("full")
    grad, g = execute("grad")
    stop, s = execute("stop")
    torch.testing.assert_close(full, grad, atol=1e-6, rtol=1e-4)
    assert not torch.allclose(full, stop)
    assert f - g == 2 * 6 * 2e9 * (3 - 1) * 4
    assert g - s == 2 * (6 - 2) * 2e9 * 4
