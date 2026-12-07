"""Train one run (SFT, GRPO or DAPO) from a training config. Runs in the generation env.

    python scripts/train.py --config configs/train/smoke_grpo.yaml [--env NAME]

Outputs in runs/{run_name}/:
  config.resolved.yaml  the merged config, env and git commit
  train_log.jsonl       one row per step: loss, reward statistics, tokens, B_test, B_back,
                        wall-clock per phase, peak GPU memory
  curve.jsonl           dev performance P against cumulative compute B (step 0 and every eval)
  rollouts.jsonl        archived training rollouts (RL only)
  checkpoint/           final weights and tokenizer
  best/                 with eval.save_best: the best evaluation's weights, as a run of its own
Runs {run_name}_step{N}/ are snapshots taken at the steps in snapshot_steps.
  summary.json          final budget and dev results; its presence marks the run as complete
A run is not resumable mid-way: an interrupted run is started again from its init.
"""
import argparse
import datetime as dt
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import yaml

from mtrl.common.config import _git_commit
from mtrl.common.env_setup import check_capabilities, gpu_mem_used_gb, setup_env
from mtrl.train.config import checkpoint_path, lang_cfg, load_train_config


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--env")
    ap.add_argument("--force", action="store_true", help="re-run even if summary.json exists")
    ap.add_argument("--overrides", help="JSON object merged over the config (used by run_suite.py)")
    ap.add_argument("--rename", nargs=2, metavar=("OLD", "NEW"), help="replace this run-name prefix")
    args = ap.parse_args()
    cfg, env, languages = load_train_config(args.config, args.env, json.loads(args.overrides or "{}"),
                                            tuple(args.rename) if args.rename else None)
    setup_env(env)
    caps = check_capabilities(env)

    import torch

    from mtrl.common.flops_accounting import BudgetLedger
    from mtrl.common.jsonl_io import append_jsonl
    from mtrl.data.segment_loader import load_segments
    from mtrl.train import grpo, sft
    from mtrl.train.evalloop import evaluate
    from mtrl.train.policy import load_policy
    from mtrl.train.prefixes import PrefixBuffer
    from mtrl.train.reward_client import RewardClient
    from mtrl.train.rollout import sample_groups

    runs_dir = env.path("runs_dir")
    run_dir = runs_dir / cfg["run_name"]
    if (run_dir / "summary.json").exists() and not args.force:
        print(f"[train] {cfg['run_name']} already complete ({run_dir / 'summary.json'}); use --force to redo")
        return
    run_dir.mkdir(parents=True, exist_ok=True)
    for name in ("train_log.jsonl", "curve.jsonl", "rollouts.jsonl"):   # fresh start
        (run_dir / name).unlink(missing_ok=True)

    # ---- budget: cumulative from the pretrained model; optional cap from another run
    start = None
    if cfg["init_from"] and (runs_dir / cfg["init_from"] / "summary.json").exists():
        start = json.loads((runs_dir / cfg["init_from"] / "summary.json").read_text())["budget"]
    max_flops = cfg["budget"]["max_flops"]
    if cfg["budget"]["match_budget_of"]:
        other = runs_dir / cfg["budget"]["match_budget_of"] / "summary.json"
        if not other.exists():
            raise SystemExit(f"[train] budget.match_budget_of: {other} missing (run that config first)")
        max_flops = json.loads(other.read_text())["budget"]["total_flops"]
    cfg["budget"]["max_flops"] = max_flops
    with open(run_dir / "config.resolved.yaml", "w", encoding="utf-8") as f:
        yaml.safe_dump({"train": cfg, "env": env.name, "gpu": caps, "git_commit": _git_commit(),
                        "time": dt.datetime.now().isoformat(timespec="seconds")}, f, sort_keys=False)

    random.seed(cfg["seed"])
    torch.manual_seed(cfg["seed"])
    rng = random.Random(cfg["seed"])
    algo, rl, optim = cfg["algo"], cfg["rl"], cfg["optim"]
    langs = {d: lang_cfg(languages, d) for d in cfg["directions"]}
    data_dir = env.path("data_dir")

    # ---- data: the configured slice of every direction's train file, mixed and shuffled
    dc = cfg["data"]
    pool = []
    for d in cfg["directions"]:
        segs = load_segments(d, dc["split"], None, cfg["seed"], data_dir=data_dir)
        segs = segs[dc["offset"]:dc["offset"] + dc["limit"] if dc["limit"] else None]
        pool += [s for s in segs if len(s.src) <= dc["max_src_chars"]]
    if not pool:
        raise SystemExit("[train] no training segments in the configured slice")
    rng.shuffle(pool)
    cursor = 0

    def take(n):
        nonlocal cursor
        out = [pool[(cursor + i) % len(pool)] for i in range(n)]
        cursor += n
        return out

    eval_sets = {}
    for split, n in cfg["eval"]["sets"].items():
        if n:
            eval_sets[split] = [s for d in cfg["directions"]
                                for s in load_segments(d, split, None, cfg["seed"], data_dir=data_dir)[:n]]

    # ---- model, optimiser, reward scorer
    init = checkpoint_path(env, cfg["init_from"]) or cfg["model"]["name"]
    print(f"[train] {cfg['run_name']}: algo={algo} init={init} pool={len(pool)} segments", flush=True)
    model, tok = load_policy(init)
    opt = torch.optim.AdamW(model.parameters(), lr=optim["lr"], weight_decay=optim["weight_decay"])
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / max(optim["warmup_steps"], 1)))
    ledger = BudgetLedger(cfg["model"]["n_params"], cfg["reward"]["scorer_n_params"], start)
    client = RewardClient(env, run_dir / "logs" / "reward_server.log",
                          copy_ratio_max=cfg["reward"]["copy_ratio_max"], batch_size=cfg["reward"]["batch_size"])
    buffer = PrefixBuffer()
    eval_budget = 0 if algo == "sft" else int(rl["reasoning_budget"])
    train_wall = 0.0
    last_eval = None

    def run_eval(step):
        nonlocal last_eval
        t0 = time.time()
        res = evaluate(model, tok, eval_sets, langs, template=cfg["prompt_template"],
                       reasoning_budget=eval_budget, max_new_tokens=cfg["eval"]["max_new_tokens"],
                       batch_size=cfg["eval"]["batch_size"], client=client)
        last_eval = {"step": step, "budget": ledger.snapshot(), "train_wall_s": round(train_wall, 1),
                     "eval_wall_s": round(time.time() - t0, 1), "dev": res}
        append_jsonl(run_dir / "curve.jsonl", [last_eval])
        brief = {s: {k: round(v, 4) for k, v in t["avg"].items() if k in ("reward", "chrf", "metricx24_ref", "gate_pass")}
                 for s, t in res.items()}
        print(f"[eval] step {step} B={ledger.total:.3e} {brief}", flush=True)

    def save_as(dest, stopped_by):
        """Weights, resolved config and summary.json, so that dest works as an init_from run or
        with scripts/evaluate.py --run."""
        dest.mkdir(parents=True, exist_ok=True)
        model.save_pretrained(dest / "checkpoint")
        tok.save_pretrained(dest / "checkpoint")
        (dest / "config.resolved.yaml").write_text((run_dir / "config.resolved.yaml").read_text())
        (dest / "summary.json").write_text(json.dumps({
            "run_name": str(dest.relative_to(runs_dir)), "algo": algo, "steps": step, "init_from": cfg["init_from"],
            "budget": ledger.snapshot(), "budget_at_init": start or {}, "train_wall_s": round(train_wall, 1),
            "gpu_hours": round(train_wall / 3600, 4), "dev": last_eval["dev"], "dev_step": last_eval["step"],
            "stopped_by": stopped_by, "copy_of": cfg["run_name"]}, indent=2, ensure_ascii=False))

    def collect():
        """Scored groups for one update; DAPO's dynamic sampling resamples zero-variance groups."""
        kept, stds, n_roll, n_gate_fail, rounds = [], [], 0, 0, 0
        want = rl["groups_per_step"]
        while len(kept) < want and rounds < (rl["max_resample_rounds"] if rl["dynamic_sampling"] else 1):
            rounds += 1
            segs = take(want - len(kept))
            groups = sample_groups(model, tok, segs, [langs[s.direction] for s in segs],
                                   template=cfg["prompt_template"], rl=rl, buffer=buffer, rng=rng, ledger=ledger)
            flat = [r for g in groups for r in g]
            res = client.score([{"src": r.seg.src, "hyp": r.translation, "parse_ok": r.parse_ok,
                                 "direction": r.seg.direction} for r in flat])
            ledger.add_score(res["scorer_tokens"])
            for i, r in enumerate(flat):
                r.reward, r.gate_reason, r.qe = res["reward"][i], res["gate_reason"][i], res["metrics"]["metricx24_qe"][i]
            n_roll += len(flat)
            n_gate_fail += sum(not ok for ok in res["gate_ok"])
            for g in groups:
                adv, std = grpo.group_advantages([r.reward for r in g])
                for r, a in zip(g, adv):
                    r.adv = a if std > rl["min_group_std"] else 0.0
                stds.append(std)
                if std > rl["min_group_std"] or not rl["dynamic_sampling"]:
                    kept.append(g)
            if cfg["archive_rollouts"]:
                append_jsonl(run_dir / "rollouts.jsonl", [{
                    "step": step, "seg_id": r.seg.seg_id, "sample_idx": r.sample_idx, "prefix_id": r.prefix_id,
                    "reasoning": r.reasoning, "translation": r.translation, "reward": r.reward,
                    "gate_reason": r.gate_reason, "metricx24_qe": r.qe, "adv": r.adv,
                    "n_prompt_tokens": len(r.prompt_ids), "n_reasoning_tokens": max(len(r.reason_ids) - 1, 0),
                    "n_translation_tokens": len(r.trans_ids), "finished": r.finished} for r in flat])
        flat = [r for g in kept for r in g]
        info = {"n_sampled_rollouts": n_roll, "sampling_rounds": rounds, "n_groups": len(kept),
                "reward_mean": sum(r.reward for r in flat) / max(len(flat), 1),
                "group_std_mean": sum(stds) / len(stds),
                "zero_var_frac": sum(s <= rl["min_group_std"] for s in stds) / len(stds),
                "gate_fail_frac": n_gate_fail / n_roll,
                "reasoning_tokens_mean": sum(max(len(r.reason_ids) - 1, 0) for r in flat) / max(len(flat), 1),
                "translation_tokens_mean": sum(len(r.trans_ids) for r in flat) / max(len(flat), 1),
                "buffer_hits": buffer.hits, "buffer_misses": buffer.misses}
        return kept, info

    # ---- loop
    step = 0
    run_eval(0)
    max_steps = cfg["budget"]["max_steps"]
    es = cfg["budget"]["early_stop"]

    def dev_metric():
        split, metric = es["metric"].split(".")
        return last_eval["dev"][split]["avg"][metric]

    es_best, es_bad, plateaued = (dev_metric() if es else None), 0, False
    sb = cfg["eval"]["save_best"]

    def metric_of(name):
        split, metric = name.split(".")
        return last_eval["dev"][split]["avg"][metric]

    sb_best = metric_of(sb) if sb else None     # the starting point counts: a run that never improves saves nothing
    if sb:
        import shutil
        shutil.rmtree(run_dir / "best", ignore_errors=True)
    while step < max_steps and not plateaued and (max_flops is None or ledger.total < max_flops):
        torch.cuda.reset_peak_memory_stats()
        t0 = time.time()
        row = {"step": step + 1, "algo": algo}
        if algo == "sft":
            exs = [e for e in (sft.encode_example(tok, s, langs[s.direction], cfg["prompt_template"],
                                                  cfg["sft"]["max_tokens"]) for s in take(cfg["sft"]["batch_size"])) if e]
            row.update(sft.sft_step(model, opt, sched, exs, optim, ledger, tok.pad_token_id))
            row["update_wall_s"] = round(time.time() - t0, 2)
        else:
            groups, info = collect()
            t1 = time.time()
            row.update(info)
            row.update(grpo.update(model, opt, sched, groups, rl, optim, ledger, tok.pad_token_id, rng))
            row["rollout_wall_s"], row["update_wall_s"] = round(t1 - t0, 2), round(time.time() - t1, 2)
        step += 1
        train_wall += time.time() - t0
        row.update({"lr": sched.get_last_lr()[0], "train_wall_s": round(train_wall, 1),
                    "peak_mem_gb": round(torch.cuda.max_memory_allocated() / 1e9, 2),
                    "gpu_mem_used_gb": gpu_mem_used_gb(), **ledger.snapshot()})
        append_jsonl(run_dir / "train_log.jsonl", [row])
        if step % 5 == 0 or step == 1:
            keys = ("loss", "reward_mean", "group_std_mean", "zero_var_frac", "gate_fail_frac", "peak_mem_gb")
            print(f"[train] step {step} B={ledger.total:.3e} " +
                  " ".join(f"{k}={row[k]:.4g}" for k in keys if k in row), flush=True)
        if step % cfg["eval"]["every_steps"] == 0:
            run_eval(step)
            if sb and metric_of(sb) > sb_best:
                sb_best = metric_of(sb)
                save_as(run_dir / "best", f"best {sb}")
                print(f"[train] best {sb}={sb_best:.4g} at step {step}: saved to {run_dir / 'best'}", flush=True)
            if step in cfg["snapshot_steps"]:
                save_as(runs_dir / f"{cfg['run_name']}_step{step}", "snapshot")
                print(f"[train] snapshot at step {step}: {cfg['run_name']}_step{step}", flush=True)
            if es:
                if dev_metric() > es_best + es["min_delta"]:
                    es_best, es_bad = dev_metric(), 0
                else:
                    es_bad += 1
                plateaued = es_bad >= es["patience"]
                print(f"[train] early stop: best {es['metric']}={es_best:.4g}, "
                      f"{es_bad}/{es['patience']} evaluations without improvement", flush=True)
    if last_eval["step"] != step:
        run_eval(step)

    client.close()
    if cfg["save_checkpoint"]:
        model.save_pretrained(run_dir / "checkpoint")
        tok.save_pretrained(run_dir / "checkpoint")
    summary = {"run_name": cfg["run_name"], "algo": algo, "steps": step, "init_from": cfg["init_from"],
               "budget": ledger.snapshot(), "budget_at_init": start or {}, "train_wall_s": round(train_wall, 1),
               "gpu_hours": round(train_wall / 3600, 4), "dev": last_eval["dev"],
               "stopped_by": ("early_stop" if plateaued else
                              "max_flops" if max_flops is not None and ledger.total >= max_flops else "max_steps")}
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"[train] done: {step} steps, B={ledger.total:.3e} FLOPs, {train_wall / 60:.1f} min -> {run_dir}")


if __name__ == "__main__":
    main()
