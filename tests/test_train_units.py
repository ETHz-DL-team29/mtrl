"""Pure-Python parts of the training code (no GPU, no model)."""
import random

import pytest

from mtrl.common.flops_accounting import BudgetLedger
from mtrl.train import prefixes as PX
from mtrl.train.config import resolve
from mtrl.train.masks import loss_masks


def test_resolve_defaults_and_presets():
    cfg = resolve({"run_name": "r", "algo": "dapo", "rl": {"G": 4}})
    assert cfg["rl"]["clip_high"] == 0.28 and cfg["rl"]["dynamic_sampling"] is True
    assert cfg["rl"]["prefix"]["K"] == 4                      # null -> G (no reuse)
    assert resolve({"run_name": "r", "algo": "dapo", "rl": {"clip_high": 0.2}})["rl"]["clip_high"] == 0.2
    assert resolve({"run_name": "r", "optim": {"lr": "2e-6"}})["optim"]["lr"] == 2e-6
    with pytest.raises(ValueError):
        resolve({"run_name": "r", "rl": {"G": 4, "prefix": {"K": 5}}})
    with pytest.raises(ValueError):
        resolve({"algo": "grpo"})


def test_loss_masks_regimes():
    rng = random.Random(0)
    sampled = [True, True, True, False]                       # last = forced closing tag
    full, _ = loss_masks(sampled, 3, regime="full", q=0.5, select="random", rng=rng)
    assert full == [True, True, True, False, True, True, True]
    trans, cand = loss_masks(sampled, 3, regime="translation", q=0.5, select="random", rng=rng)
    assert trans == [False] * 4 + [True] * 3 and not any(cand)
    sub, _ = loss_masks([True] * 2000, 2, regime="subset", q=0.25, select="random", rng=rng)
    assert sub[-2:] == [True, True] and 400 < sum(sub[:2000]) < 600
    ent, cand = loss_masks(sampled, 3, regime="subset", q=0.5, select="entropy", rng=rng)
    assert ent == [False] * 4 + [True] * 3 and cand == sampled + [False] * 3
    # tokens the policy did not sample are never selected
    none, _ = loss_masks([False] * 5, 1, regime="full", q=1.0, select="random", rng=rng)
    assert none == [False] * 5 + [True]


def test_prefix_assign_perturb_buffer():
    assert PX.assign(8, 2) == [0, 1] * 4 and PX.assign(4, 4) == [0, 1, 2, 3]
    rng = random.Random(0)
    ids = list(range(1000)) + [9999]
    out = PX.perturb(ids, close_id=9999, mask_id=-1, p_keep=0.5, p_drop=0.25, rng=rng)
    assert out[-1] == 9999 and len(out) < len(ids)
    assert 150 < out.count(-1) < 350 and 400 < sum(t >= 0 for t in out[:-1]) < 600
    assert PX.perturb(ids, 9999, -1, p_keep=1.0, p_drop=0.0, rng=rng) == ids
    buf = PX.PrefixBuffer(max_per_source=3)
    assert buf.get("a", 2, rng) is None
    buf.put("a", [[1], [2]])
    assert sorted(buf.get("a", 2, rng)) == [[1], [2]]
    buf.put("a", [[3], [4]])
    assert buf.store["a"] == [[2], [3], [4]] and (buf.hits, buf.misses) == (1, 1)


def test_budget_ledger():
    led = BudgetLedger(n_params=10.0, scorer_n_params=3.0)
    led.add_gen(context_tokens=5, new_tokens=5)                # 2 * 10 * 10
    led.add_score(4)                                           # 2 * 3 * 4
    led.add_back(grad_tokens=2, nograd_tokens=1)               # 6 * 10 * 2 + 2 * 10 * 1
    assert (led.b_test, led.b_back, led.total) == (224.0, 140.0, 364.0)
    cont = BudgetLedger(10.0, 3.0, start=led.snapshot())       # a run initialised from another
    cont.add_back(1)
    assert cont.total == 424.0 and cont.snapshot()["b_test"] == 224.0


def test_advantages_and_clip():
    torch = pytest.importorskip("torch")
    from mtrl.train.grpo import clipped_objective, group_advantages

    adv, std = group_advantages([1.0, 0.0, 1.0, 0.0])
    assert std == 0.5 and adv == pytest.approx([1.0, -1.0, 1.0, -1.0], abs=1e-4)
    assert group_advantages([0.3] * 4)[1] == 0.0
    logp_old = torch.zeros(3)
    logp = torch.log(torch.tensor([1.0, 2.0, 0.5]))            # rho = 1, 2, 0.5
    obj, clipped = clipped_objective(logp, logp_old, torch.tensor([1.0, 1.0, -1.0]), 0.2, 0.28)
    assert obj.tolist() == pytest.approx([1.0, 1.28, -0.8])    # upper clip for A>0, lower clip for A<0
    assert clipped.tolist() == [False, True, True]
