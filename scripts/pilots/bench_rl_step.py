"""Where an RL / SFT step spends its time, with the training code itself:

    python scripts/pilots/bench_rl_step.py configs/train/exp1/grpo.yaml --init runs/exp1_sft/ckpt/step_011576/adapter

Rollout generation for B prompts x G samples (one generate per prompt, as rl.py does, vs
all B prompts in one generate; with and without the LoRA adapter active), the policy
update forward + backward at several micro-batch sizes, and an SFT update of 8 examples
at batch 1 x 8, 4 x 2 and 8 x 1. Each case is repeated with the same seeds; medians.
"""
import argparse
import statistics
import time


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("--init", required=True, help="adapter directory to start from")
    ap.add_argument("--prompts", type=int, default=4)
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--micro", default="2,4,8")
    args = ap.parse_args()

    import torch

    import tempfile
    from pathlib import Path

    import yaml

    from mtrl.common.train_config import load_train_config
    from mtrl.generation.hf_generate import sample_group
    from mtrl.train.common import start
    from mtrl.train.rl import token_logprobs
    from mtrl.train.sft import collate, encode_example, end_of_turn_id

    cfg = Path(tempfile.mkdtemp()) / "bench.yaml"
    cfg.write_text(yaml.safe_dump({"base": str(Path(args.config).resolve()), "run_name": "bench_rl_step",
                                   "init": {"from": str(Path(args.init).resolve())},
                                   "algorithm": {"kl_coef": 0.0}, "schedule": {"val_every": 0}}))
    run = load_train_config(cfg)
    s = start(run, need_scorer=False)
    t, ro, G = s.cfg, s.cfg.rollout, s.cfg.algorithm["group"]
    B = args.prompts
    segs = s.train_segs[:B * args.reps]

    def gen(batch_segs, seed):
        torch.manual_seed(seed)
        return sample_group(s.model, s.tok, batch_segs, [s.lang_of(x) for x in batch_segs], template=t.prompt_template,
                            thinking=t.thinking, group=G, temperature=ro["temperature"], top_p=ro["top_p"],
                            rep_penalty=ro["rep_penalty"], max_new_tokens=ro["max_new_tokens"],
                            model_name=t.model["name"], max_reasoning_tokens=ro["max_reasoning_tokens"])

    def timed(fn):
        torch.cuda.synchronize()
        t0 = time.time()
        out = fn()
        torch.cuda.synchronize()
        return time.time() - t0, out

    def report(name, secs, extra=""):
        print(f"{name:38s} median {statistics.median(secs):6.2f} s  (min {min(secs):.2f}, max {max(secs):.2f}) {extra}",
              flush=True)

    s.model.eval()
    gen(segs[:1], 0)                                     # warm-up
    cases = {"per prompt (rl.py today)": lambda r, ctx: [gen([x], 1000 * r + i)
                                                         for i, x in enumerate(segs[r * B:(r + 1) * B])],
             "all prompts in one generate": lambda r, ctx: [gen(segs[r * B:(r + 1) * B], 1000 * r)]}
    for adapter_on in (True, False):
        for name, fn in cases.items():
            secs, lens = [], []
            for r in range(args.reps):
                if adapter_on:
                    sec, batches = timed(lambda: fn(r, None))
                else:
                    with s.model.disable_adapter():
                        sec, batches = timed(lambda: fn(r, None))
                secs.append(sec)
                lens += [(int(b.tokens.shape[1]), round(float(b.valid.sum(1).float().mean()), 1)) for b in batches]
            report(f"gen {name}, LoRA {'on' if adapter_on else 'off'}", secs,
                   f"[decode steps, mean len] {lens[:2 * B]}")

    s.model.train()
    batch = gen(segs[:1], 7)
    A = torch.randn(G, device="cuda")
    for mb in map(int, args.micro.split(",")):
        secs = []
        torch.cuda.reset_peak_memory_stats()
        for r in range(args.reps):
            def step():
                s.optimizer.zero_grad(set_to_none=True)
                for i in range(0, G, mb):
                    logp, _ = token_logprobs(s.model, batch.input_ids[i:i + mb], batch.attention_mask[i:i + mb],
                                             batch.tokens[i:i + mb], want_entropy=True)
                    (-(logp * batch.valid[i:i + mb]).sum(1) * A[i:i + mb]).mean().backward()
            secs.append(timed(step)[0])
        report(f"update fwd+bwd {G} rollouts, micro {mb}", secs,
               f"peak {torch.cuda.max_memory_allocated() / 2**30:.2f} GB")

    eot = end_of_turn_id(s.tok)
    ex = [encode_example(s.tok, x, s.lang_of(x), t.prompt_template, t.thinking, 1024, eot) for x in s.train_segs[:8]]
    for bs in (1, 4, 8):
        secs = []
        torch.cuda.reset_peak_memory_stats()
        for r in range(args.reps):
            def step():
                s.optimizer.zero_grad(set_to_none=True)
                for i in range(0, 8, bs):
                    ids, att, lab = collate(ex[i:i + bs], s.tok.pad_token_id)
                    (s.model(input_ids=ids, attention_mask=att, labels=lab, use_cache=False).loss * bs / 8).backward()
            secs.append(timed(step)[0])
        report(f"SFT 8 examples, batch {bs} x {8 // bs}", secs, f"peak {torch.cuda.max_memory_allocated() / 2**30:.2f} GB")
    s.close()


if __name__ == "__main__":
    main()
