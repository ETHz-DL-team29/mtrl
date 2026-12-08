#!/usr/bin/env bash
# 2026-12-09 q2 (after q1; restarted 22:40 after the q1 OOM): ntrex_dev evaluation for #23 and the quality vs cumulative B curves (#22).
# SFT cont: checkpoints nearest to 10.1 PF and 29.0 PF of added compute, the val-best one, and every 500 steps.
# RL: s199/s399/s599/s799/s999 of GRPO, C and A + C, seeds 0-2 (existing evaluations are skipped).
cd ~/mtrl
PY=~/miniforge3/envs/mtrl/bin/python
PY_SCORE=~/miniforge3/envs/mtrl-score/bin/python
C=configs/train
job() { echo "=== $(date "+%F %T") START $*"; "$@"; local rc=$?; echo "=== $(date "+%F %T") END rc=$rc $*"; return $rc; }
until grep -q "ALL DONE" runs/_ops/2026-12-09/q1.log; do sleep 60; done
ev() {  # config run step
    local name=$2_s$3
    [ -f runs/$name/eval/ntrex_dev/scores.jsonl ] && { echo "[skip] $name"; return; }
    job $PY scripts/eval_adapter.py $C/$1.yaml --adapter runs/$2/ckpt/step_$(printf %06d $3)/adapter --split ntrex_dev --name $name
    job $PY_SCORE scripts/score.py --config runs/$name/eval/ntrex_dev/score.yaml
}
# Smoke test of sentence-level WMT26 evaluation (feat/wmt26-doc-split f4d6c17, worktree ~/mtrl-dev):
# base model, first 4 documents per direction. Output goes to runs/smoke_wmt26_sent (not a WMT26 result).
( cd ~/mtrl-dev && export PYTHONPATH=$HOME/mtrl-dev/src && job $PY scripts/eval_adapter.py configs/train/exp1_v1/grpo_from_sft.yaml --base --split wmt26_test --limit 4 --doc-split --max-new-tokens 2048 --batch-size 32 --name smoke_wmt26_sent \
  && job $PY_SCORE scripts/score.py --config runs/smoke_wmt26_sent/eval/wmt26_test_sent/score.yaml )
# Scoring check of one WMT26 participant (feat/wmt26-external-systems, rollouts written by scripts/wmt26_systems.py):
( cd ~/mtrl-sys && export PYTHONPATH=$HOME/mtrl-sys/src && job $PY_SCORE scripts/score.py --config "runs/wmt26_systems/Gemma_4_-_4B/eval/wmt26_test/score.yaml" )
SFT_STEPS=$($PY - <<"PYEOF"
import json
from pathlib import Path
saved = sorted(int(p.name[5:]) for p in Path("runs/v1_sft_cont/ckpt").glob("step_*") if int(p.name[5:]) > 11576)
per = {r["step"]: r["B_back_flops"] for r in map(json.loads, open("runs/v1_sft_cont/train_log.jsonl"))}   # last record per step (resumes repeat steps)
cum, B = {}, 0.0
for st in sorted(x for x in per if x > 11576):
    B += per[st] / 1e15
    cum[st] = B
near = lambda t: min(saved, key=lambda s: abs(cum[s] - t))
val = [v for v in map(json.loads, open("runs/v1_sft_cont/val_log.jsonl")) if v["step"] in saved]
best = max(val, key=lambda v: v["val_chrf"])["step"]
steps = {near(10.1), near(29.0), best} | {s for s in saved if (s + 1) % 500 == 0}
print(" ".join(map(str, sorted(steps))))
PYEOF
)
echo "[select] v1_sft_cont steps: $SFT_STEPS"
for s in $SFT_STEPS; do ev exp1_v1/sft_cont v1_sft_cont $s; done
for s in 199 399 599 799 999; do
    ev exp1_v1/grpo_from_sft rlfix_lr5e-6_v2 $s
    ev exp1_v1/grpo_from_sft_seed1 v1_grpo_from_sft_seed1 $s
    ev exp1_v1/grpo_from_sft_seed2 v1_grpo_from_sft_seed2 $s
    ev exp2/downsample4 exp2_downsample4 $s
    ev exp2/downsample4_seed1 exp2_downsample4_seed1 $s
    ev exp2/downsample4_seed2 exp2_downsample4_seed2 $s
    ev exp2/ppo1_downsample4 exp2_ppo1_downsample4 $s
    ev exp2/ppo1_downsample4_seed1 exp2_ppo1_downsample4_seed1 $s
    ev exp2/ppo1_downsample4_seed2 exp2_ppo1_downsample4_seed2 $s
done
echo "=== $(date "+%F %T") ALL DONE"
