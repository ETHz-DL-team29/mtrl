import pytest

torch = pytest.importorskip("torch")

from mtrl.train.advantage import group_advantages   # noqa: E402
from mtrl.train.losses import pg_loss, step_denominator   # noqa: E402


def test_group_advantages_standardise_and_flag_zero_variance():
    r = torch.tensor([[0.2, 0.4, 0.6, 0.8], [0.5, 0.5, 0.5, 0.5]])
    adv, live = group_advantages(r)
    assert live.tolist() == [True, False]
    assert torch.allclose(adv[0].mean(), torch.tensor(0.0), atol=1e-6)
    assert torch.allclose(adv[0].std(unbiased=False), torch.tensor(1.0), atol=1e-5)
    assert torch.equal(adv[1], torch.zeros(4))


def test_zero_var_eps_filters_near_constant_groups():
    r = torch.tensor([[0.500, 0.504, 0.508, 0.512]])   # std ≈ 0.0045
    adv_strict, live_strict = group_advantages(r, zero_var_eps=0.02)
    assert live_strict.tolist() == [False] and torch.equal(adv_strict, torch.zeros_like(r))
    adv_loose, live_loose = group_advantages(r, zero_var_eps=1e-6)
    assert live_loose.tolist() == [True] and torch.allclose(adv_loose.std(unbiased=False), torch.tensor(1.0), atol=1e-4)


def test_drgrpo_unnormalized_advantages():
    r = torch.tensor([[0.2, 0.4, 0.6, 0.8], [0.50, 0.50, 0.51, 0.51]])   # row 1 std = 0.005 < 0.02
    adv, live = group_advantages(r, zero_var_eps=0.02, normalize_std=False)
    assert live.tolist() == [True, False]
    assert torch.allclose(adv[0], torch.tensor([-0.3, -0.1, 0.1, 0.3]), atol=1e-6)
    assert torch.equal(adv[1], torch.zeros(4))


def ym_loss(new, adv, mask, eps_low=0.2, eps_high=0.28):
    """The loss exactly as written in results/ym/train/code/run_dapo.py."""
    ratio = torch.exp(new - new.detach())
    surr = torch.minimum(ratio * adv[:, None],
                         torch.clamp(ratio, 1 - eps_low, 1 + eps_high) * adv[:, None])
    return -(surr * mask).sum() / mask.sum().clamp(min=1)


def test_on_policy_loss_matches_ym_gradient():
    torch.manual_seed(0)
    logits = torch.randn(4, 6, requires_grad=True)
    adv = torch.randn(4)
    mask = (torch.rand(4, 6) > 0.3).float()
    g_ym = torch.autograd.grad(ym_loss(logits.log_softmax(-1), adv, mask), logits)[0]
    new = logits.log_softmax(-1)
    loss, st = pg_loss(new, new.detach(), adv, mask, clip_low=0.2, clip_high=0.28, agg="token",
                       denom=step_denominator(mask, "token"))
    g_new = torch.autograd.grad(loss, logits)[0]
    assert torch.allclose(g_ym, g_new, atol=1e-7)
    assert st["n_clipped"] == 0 and st["ratio_sum"] == pytest.approx(st["n_tokens"])


def test_clipping_stops_gradient_beyond_bounds():
    new = torch.zeros(1, 2, requires_grad=True)
    old = torch.log(torch.tensor([[1 / 1.5, 1.0]]))   # ratio 1.5 (clipped for A>0), 1.0
    loss, st = pg_loss(new, old, torch.tensor([1.0]), torch.ones(1, 2), clip_low=0.2, clip_high=0.28, agg="token",
                       denom=2)
    g = torch.autograd.grad(loss, new)[0]
    assert g[0, 0] == 0 and g[0, 1] != 0 and st["n_clipped"] == 1


@pytest.mark.parametrize("agg", ["token", "sequence", "constant"])
def test_micro_batches_add_up_to_the_full_batch(agg):
    torch.manual_seed(1)
    logits = torch.randn(6, 5, requires_grad=True)
    adv, w = torch.randn(6), (torch.rand(6, 5) > 0.4).float()
    w[2] = 0                                                   # a rollout with no weight at all
    new = logits.log_softmax(-1)
    denom = step_denominator(w, agg, n_rollouts=6, max_len=10)
    full, _ = pg_loss(new, new.detach(), adv, w, clip_low=0.2, clip_high=0.28, agg=agg, denom=denom)
    parts = sum(pg_loss(new[i:i + 2], new[i:i + 2].detach(), adv[i:i + 2], w[i:i + 2], clip_low=0.2,
                        clip_high=0.28, agg=agg, denom=denom)[0] for i in range(0, 6, 2))
    assert torch.allclose(full, parts, atol=1e-6)


def test_constant_aggregation_removes_length_bias():
    new = torch.zeros(2, 4, requires_grad=True)
    w = torch.tensor([[1.0, 0, 0, 0], [1.0, 1, 1, 1]])         # 1 token vs 4 tokens
    adv = torch.tensor([1.0, 1.0])
    denom = step_denominator(w, "constant", n_rollouts=2, max_len=16)
    assert denom == 32.0
    loss, _ = pg_loss(new, new.detach(), adv, w, clip_low=0.2, clip_high=0.28, agg="constant", denom=denom)
    g = torch.autograd.grad(loss, new)[0]
    assert torch.isclose(g[0, 0], g[1, 0])                     # equal per-token gradient regardless of length
    assert torch.isclose(g[1].sum(), 4 * g[0].sum())


def test_constant_denominator_ignores_dropped_groups_and_masks():
    w_all = [torch.ones(4, 8), torch.ones(4, 8)]               # B = 2 groups of G = 4 live
    w_one = [torch.ones(4, 8)]                                 # one group dropped (zero variance)
    w_masked = [torch.ones(4, 8) * torch.tensor([1.0, 1, 0, 0])[:, None]]   # two rollouts fully masked
    d = [step_denominator(w, "constant", n_rollouts=8, max_len=16) for w in (w_all, w_one, w_masked)]
    assert d == [128.0, 128.0, 128.0]


@pytest.mark.parametrize("agg", ["token", "sequence", "constant"])
def test_multi_prompt_per_group_batches_match_full_step(agg):
    """Per-prompt groups with different T_b accumulate to the exact same loss as one padded step."""
    torch.manual_seed(2)
    # Prompt 0: G=3, T=4; Prompt 1: G=3, T=7
    lp0 = torch.randn(3, 4, requires_grad=True)
    lp1 = torch.randn(3, 7, requires_grad=True)
    w0 = torch.tensor([[1, 1, 0, 0], [1, 1, 1, 1], [1, 0, 0, 0]], dtype=torch.float)
    w1 = torch.tensor([[1, 1, 1, 1, 1, 0, 0], [1, 1, 1, 1, 1, 1, 1], [0, 0, 0, 0, 0, 0, 0]], dtype=torch.float)
    a0, a1 = torch.tensor([-0.5, 0.2, 0.3]), torch.tensor([0.8, -0.4, -0.4])

    denom_groups = step_denominator([w0, w1], agg, n_rollouts=6, max_len=12)
    loss_groups = (
        pg_loss(lp0, lp0.detach(), a0, w0, clip_low=0.2, clip_high=0.28, agg=agg, denom=denom_groups)[0]
        + pg_loss(lp1, lp1.detach(), a1, w1, clip_low=0.2, clip_high=0.28, agg=agg, denom=denom_groups)[0]
    )

    pad = torch.zeros(3, 3)
    lp_full = torch.cat([torch.cat([lp0, pad], dim=1), lp1], dim=0)
    w_full = torch.cat([torch.cat([w0, pad], dim=1), w1], dim=0)
    a_full = torch.cat([a0, a1], dim=0)
    denom_full = step_denominator(w_full, agg, n_rollouts=6, max_len=12)
    loss_full, _ = pg_loss(lp_full, lp_full.detach(), a_full, w_full, clip_low=0.2, clip_high=0.28,
                           agg=agg, denom=denom_full)
    assert denom_groups == denom_full
    assert torch.allclose(loss_groups, loss_full, atol=1e-6)


def test_sequence_aggregation_weights_rollouts_equally():
    new = torch.zeros(2, 4, requires_grad=True)
    w = torch.tensor([[1.0, 0, 0, 0], [1.0, 1, 1, 1]])         # 1 token vs 4 tokens
    adv = torch.tensor([1.0, 1.0])
    loss, _ = pg_loss(new, new.detach(), adv, w, clip_low=0.2, clip_high=0.28, agg="sequence",
                      denom=step_denominator(w, "sequence"))
    g = torch.autograd.grad(loss, new)[0]
    assert torch.isclose(g[0].sum(), g[1].sum())              # equal total weight per rollout


def test_k3_kl_is_non_negative_and_zero_at_the_reference():
    new = torch.randn(3, 4, requires_grad=True)
    ref = new.detach() + 0.3 * torch.randn(3, 4)
    w = torch.ones(3, 4)
    _, st = pg_loss(new, new.detach(), torch.zeros(3), w, clip_low=0.2, clip_high=0.28, agg="token", denom=12,
                    logp_ref=ref, kl_coef=0.1)
    assert st["kl_sum"] > 0
    _, st0 = pg_loss(new, new.detach(), torch.zeros(3), w, clip_low=0.2, clip_high=0.28, agg="token", denom=12,
                     logp_ref=new.detach(), kl_coef=0.1)
    assert st0["kl_sum"] == pytest.approx(0.0, abs=1e-6)


def test_max_variance_subset_takes_the_extremes():
    from mtrl.train.advantage import max_variance_subset

    R = torch.tensor([[0.5, 0.1, 0.9, 0.3, 0.7, 0.2, 0.8, 0.4],
                      [0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3]])
    idx = max_variance_subset(R, 4)
    assert sorted(idx[0].tolist()) == [1, 2, 5, 6]          # 0.1, 0.2 and 0.8, 0.9
    assert idx.shape == (2, 4) and len(set(idx[1].tolist())) == 4
    sub = R.gather(1, idx)
    assert sub[0].std(unbiased=False) > R[0].std(unbiased=False)


def test_random_subset_distinct_and_deterministic():
    from mtrl.train.advantage import random_subset

    g1 = torch.Generator().manual_seed(42)
    g2 = torch.Generator().manual_seed(42)
    idx1 = random_subset(3, 8, 4, generator=g1)
    idx2 = random_subset(3, 8, 4, generator=g2)
    assert idx1.shape == (3, 4)
    assert torch.equal(idx1, idx2)
    for row in idx1.tolist():
        assert len(set(row)) == 4 and all(0 <= x < 8 for x in row)
