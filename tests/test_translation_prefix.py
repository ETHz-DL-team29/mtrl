"""Compare the update against main's ordinary causal forward, without downloading weights."""
import copy

import pytest


@pytest.mark.parametrize("backend,use_checkpoint", [("eager", False), ("sdpa", True)])
def test_translation_prefix_policy_update(backend, use_checkpoint, qwen_cpu_kernels):
    torch = pytest.importorskip("torch")
    transformers = pytest.importorskip("transformers", minversion="5.0")
    from mtrl.train.losses import pg_loss
    from mtrl.train.rl import token_logprobs
    from mtrl.train.translation_prefix import check_model, translation_logprobs

    config = transformers.Qwen3_5TextConfig(
        vocab_size=32, hidden_size=32, intermediate_size=48, num_hidden_layers=3,
        num_attention_heads=2, num_key_value_heads=1, head_dim=16,
        linear_num_key_heads=2, linear_num_value_heads=2, linear_key_head_dim=8, linear_value_head_dim=8,
        layer_types=["linear_attention", "full_attention", "linear_attention"],
        rope_parameters={"rope_type": "default", "rope_theta": 10000,
                         "mrope_section": [2, 1, 1], "partial_rotary_factor": 1.0})
    config._attn_implementation = backend
    with torch.random.fork_rng():
        torch.manual_seed(42)
        plain = transformers.Qwen3_5ForCausalLM(config).train()
    tree = copy.deepcopy(plain)
    if use_checkpoint:
        tree.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    # Shared prompt, split after one generated token, repeated suffix after divergence,
    # duplicate candidate and a shorter, right-padded candidate.
    ids = torch.tensor([[1, 2, 5, 6, 7, 8], [1, 2, 5, 4, 7, 8],
                        [1, 2, 5, 6, 7, 8], [1, 2, 3, 0, 0, 0]])
    mask = ids.ne(0)
    tokens = ids[:, 2:]
    valid = mask[:, 2:]
    ref_lp, ref_ent = token_logprobs(plain, ids, mask.long(), tokens, want_entropy=True)
    lp, ent, positions = translation_logprobs(check_model(tree), ids, mask, tokens)
    assert positions == 7
    torch.testing.assert_close(lp[valid], ref_lp[valid], rtol=1e-5, atol=1e-6)
    torch.testing.assert_close(ent[valid], ref_ent[valid], rtol=1e-5, atol=1e-6)
    losses = []
    for scores, entropy in ((ref_lp, ref_ent), (lp, ent)):
        loss, _ = pg_loss(scores, ref_lp.detach() + 0.05, torch.tensor([1., -1., .4, -.5]),
                          valid.float(), clip_low=.2, clip_high=.28, agg="token", denom=valid.sum(),
                          logp_ref=ref_lp.detach() - .1, kl_coef=.02)
        loss = loss - .01 * entropy[valid].mean()
        loss.backward()
        losses.append(loss.detach())
    torch.testing.assert_close(*losses)
    for p, q in zip(plain.parameters(), tree.parameters()):
        torch.testing.assert_close(p.grad, q.grad, rtol=1e-4, atol=2e-6)
