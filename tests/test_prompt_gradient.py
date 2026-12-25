"""No download or CUDA. Exercise both attention types and actual cache mutations."""
import inspect
from types import SimpleNamespace

import pytest


def test_hybrid_cache_matches_full_backward(monkeypatch):
    torch = pytest.importorskip("torch")
    tf = pytest.importorskip("transformers", minversion="5.19")
    from transformers.models.qwen3_5 import modeling_qwen3_5 as q
    from mtrl.train.rl import encode_prefix, token_logprobs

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
