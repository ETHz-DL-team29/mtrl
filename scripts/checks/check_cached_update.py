"""GPU check of the translation-only update path (generation env; about a minute).

    python scripts/checks/check_cached_update.py [--env NAME] [--model Qwen/Qwen3.5-0.8B]

Verifies on the real model that
  1. log-probs from the split pass (prompt + reasoning cached without gradient, translation
     with gradient) equal those of an ordinary full-sequence pass, in a padded batch:
     to 1e-3 in fp32. The bf16 difference is printed for information; it is rounding
     noise of the size seen when the same pass is batched differently (~0.1 nat);
  2. backward() works through the split pass and leaves no gradient path into the prefix:
     the split-pass gradient differs from the full-pass gradient (the prefix path is cut)
     but is non-zero;
  3. a full update step runs for every mask regime.
Exits non-zero on failure. Run it after changing transformers / torch versions.
"""
import argparse
import random

from mtrl.common.config import load_env, resolve_env_name
from mtrl.common.env_setup import setup_env


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env")
    ap.add_argument("--model", default="Qwen/Qwen3.5-0.8B")
    args = ap.parse_args()
    setup_env(load_env(resolve_env_name(args.env)))
    import torch

    from mtrl.common.flops_accounting import BudgetLedger
    from mtrl.common.records import Segment
    from mtrl.train import grpo
    from mtrl.train import policy
    from mtrl.train.policy import load_policy
    from mtrl.train.rollout import TrainRollout

    model, tok = load_policy(args.model)
    print("device:", torch.cuda.get_device_name(0))
    enc = lambda t: tok.encode(t, add_special_tokens=False)   # noqa: E731
    seg = Segment("x", "en-is", "src", None)
    texts = [("Translate into Icelandic: The weather is nice today.\n<think>\n", "The user wants a translation of a short sentence.\n</think>", "\n\nVeðrið er gott í dag."),
             ("Translate into Kazakh: I would like two tickets to the museum, please, and a map of the city.\n<think>\n", "Short.\n</think>", "\n\nМаған мұражайға екі билет пен қала картасы керек."),
             ("Translate: Hello.\n<think>\n", "Greeting; keep it informal and brief, one word is enough here.\n</think>", "\n\nHalló.")]
    rolls = []
    for i, (p, r, t) in enumerate(texts):
        rids = enc(r)
        rolls.append(TrainRollout(seg=seg, sample_idx=i, prompt_ids=enc(p), reason_ids=rids, reason_sampled=[True] * len(rids),
                                  trans_ids=enc(t) + [tok.eos_token_id], reasoning="", translation="", parse_ok=True,
                                  finished=True, adv=[1.0, -1.0, 0.5][i]))
    rng, pad = random.Random(0), tok.pad_token_id

    def logps(regime):
        exs = grpo.build_examples([rolls], {"regime": regime, "q": 0.5, "select": "random"}, rng)
        lp, counts = grpo.token_logps(model, exs, pad, 0.5)
        return lp, counts

    def split_vs_full():
        with torch.no_grad():
            lp_split, c_split = logps("translation")
            lp_full, c_full = logps("full")
        # translation targets are the last len(trans) targets of each example in the full regime
        parts = [p[-c:] for p, c in zip(lp_full.split(c_full), c_split)]
        return (lp_split - torch.cat(parts)).abs().max().item(), sum(c_split)

    policy.AUTOCAST = False
    diff, n = split_vs_full()
    policy.AUTOCAST = True
    print(f"1. max |log-prob split - full| over {n} translation tokens: fp32 {diff:.2e}, bf16 {split_vs_full()[0]:.2e}")
    assert diff < 1e-3, "split pass disagrees with the full pass"
    lp_split, c_split = logps("translation")
    c_full = logps("full")[1]

    def grad_of(lp):
        model.zero_grad()
        lp.sum().backward()
        return torch.cat([p.grad.flatten().float() for p in model.parameters() if p.grad is not None])

    g_split = grad_of(lp_split)
    g_full = grad_of(torch.cat([p[-c:] for p, c in zip(logps("full")[0].split(c_full), c_split)]))
    cos = torch.nn.functional.cosine_similarity(g_split, g_full, dim=0).item()
    print(f"2. gradient norm split {g_split.norm():.3f}, full {g_full.norm():.3f}, cosine {cos:.3f}")
    assert g_split.norm() > 0 and 0.0 < cos < 0.9999, "unexpected gradient of the split pass"

    opt = torch.optim.AdamW(model.parameters(), lr=1e-7)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: 1.0)
    for regime, select, epochs in [("full", "random", 1), ("translation", "random", 2), ("subset", "random", 1), ("subset", "entropy", 2)]:
        led = BudgetLedger(0.8e9, 1.2e9)
        rl = {"mask": {"regime": regime, "q": 0.5, "select": select}, "ppo_epochs": epochs, "clip_low": 0.2, "clip_high": 0.2}
        st = grpo.update(model, opt, sched, [rolls], rl, {"micro_batch": 2, "grad_clip": 1.0}, led, pad, rng)
        print(f"3. update {regime}/{select} epochs={epochs}: loss {st['loss']:.4f}, loss tokens {st['n_loss_tokens']}, "
              f"grad tokens {led.t['back_grad_tokens']:.0f}, no-grad tokens {led.t['back_nograd_tokens']:.0f}")
        assert st["n_updated"] == 3 and st["grad_norm"] > 0
    print("OK")


if __name__ == "__main__":
    main()
