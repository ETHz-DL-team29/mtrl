#!/usr/bin/env bash
# 2026-12-09 q3 (queued 01:2x, starts when q2b prints ALL DONE). All from ~/mtrl main 12af5e0 (#32 doc split, #33 external systems, #37 candidate B).
# 1. WMT26 fixed system list (ops log, 22:30): base, SFT s11576, SFT equal compute (+29.0 PF), GRPO x3, C x3 val-best
# 2. WMT26 participants scored with our pipeline (36 systems)
# 3. #28 reward ablation: ref, ref_chrf (seed 0) + val-best ntrex_dev evals
# 4. #26 ParIce en-is SFT arms R / P_strict / P_huaq / RP_large + ntrex_dev evals of the last checkpoint
# 5. WMT26 list item 6: A+C x3, candidate B x3 val-best
cd ~/mtrl
PY=~/miniforge3/envs/mtrl/bin/python
PY_SCORE=~/miniforge3/envs/mtrl-score/bin/python
C=configs/train
job() { echo "=== $(date "+%F %T") START $*"; "$@"; local rc=$?; echo "=== $(date "+%F %T") END rc=$rc $*"; return $rc; }
wmt() {  # config adapter_dir name   (adapter_dir "base" = no adapter)
    [ -f runs/$3/eval/wmt26_test_sent/scores.jsonl ] && { echo "[skip] wmt $3"; return; }
    local a="--adapter $2/adapter"; [ $2 = base ] && a=--base
    job $PY scripts/eval_adapter.py $C/$1.yaml $a --split wmt26_test --doc-split --max-new-tokens 2048 --batch-size 32 --name $3 \
      && job $PY_SCORE scripts/score.py --config runs/$3/eval/wmt26_test_sent/score.yaml
}
ev() {  # config run step
    local name=$2_s$3
    [ -f runs/$name/eval/ntrex_dev/scores.jsonl ] && { echo "[skip] $name"; return; }
    job $PY scripts/eval_adapter.py $C/$1.yaml --adapter runs/$2/ckpt/step_$(printf %06d $3)/adapter --split ntrex_dev --name $name \
      && job $PY_SCORE scripts/score.py --config runs/$name/eval/ntrex_dev/score.yaml
}
valbest() {
    $PY - "$1" <<"PYEOF"
import json, sys
from pathlib import Path
run = sys.argv[1]
saved = {int(p.name[5:]) for p in Path(f"runs/{run}/ckpt").glob("step_*")}
val = [v for v in map(json.loads, open(f"runs/{run}/val_log.jsonl")) if v["step"] in saved]
print(max(val, key=lambda v: v["val_chrf"])["step"])
PYEOF
}
until grep -q "ALL DONE" runs/_ops/2026-12-09/q2b.log; do sleep 60; done
echo "=== $(date "+%F %T") q3 begins at $(git log --oneline -1)"

ck() { echo runs/$1/ckpt/step_$(printf %06d $2); }
wmt exp1_v1/grpo_from_sft base exp1_base
wmt exp1_v1/sft_cont $(ck exp1_sft 11576) exp1_sft_s11576
wmt exp1_v1/sft_cont $(ck v1_sft_cont 14399) v1_sft_cont_s14399
wmt exp1_v1/grpo_from_sft $(ck rlfix_lr5e-6_v2 799) rlfix_lr5e-6_v2_s799
wmt exp1_v1/grpo_from_sft_seed1 $(ck v1_grpo_from_sft_seed1 599) v1_grpo_from_sft_seed1_s599
wmt exp1_v1/grpo_from_sft_seed2 $(ck v1_grpo_from_sft_seed2 899) v1_grpo_from_sft_seed2_s899
wmt exp2/downsample4 $(ck exp2_downsample4 899) exp2_downsample4_s899
wmt exp2/downsample4_seed1 $(ck exp2_downsample4_seed1 899) exp2_downsample4_seed1_s899
wmt exp2/downsample4_seed2 $(ck exp2_downsample4_seed2 599) exp2_downsample4_seed2_s599

for f in runs/wmt26_systems/*/eval/wmt26_test/score.yaml; do
    [ -f ${f%score.yaml}scores.jsonl ] && { echo "[skip] $f"; continue; }
    job $PY_SCORE scripts/score.py --config $f
done

for r in ref ref_chrf; do
    job $PY scripts/train.py $C/reward/$r.yaml
    st=$(valbest reward_$r) && echo "[select] reward_$r val-best step $st" && ev reward/$r reward_$r $st
done

for a in R P_strict P_huaq RP_large; do
    job $PY scripts/train.py $C/parice/$a.yaml && ev parice/$a parice_$a 2499
done

wmt exp2/ppo1_downsample4 $(ck exp2_ppo1_downsample4 699) exp2_ppo1_downsample4_s699
wmt exp2/ppo1_downsample4_seed1 $(ck exp2_ppo1_downsample4_seed1 399) exp2_ppo1_downsample4_seed1_s399
wmt exp2/ppo1_downsample4_seed2 $(ck exp2_ppo1_downsample4_seed2 999) exp2_ppo1_downsample4_seed2_s999
for c in shared_prefix:exp2_shared_prefix shared_prefix_seed1:exp2_shared_prefix_seed1 shared_prefix_seed2:exp2_shared_prefix_seed2; do
    st=$(valbest ${c#*:}) && echo "[select] ${c#*:} val-best step $st" && \
      wmt exp2/${c%%:*} $(ck ${c#*:} $st) ${c#*:}_s$st
done
echo "=== $(date "+%F %T") ALL DONE"
