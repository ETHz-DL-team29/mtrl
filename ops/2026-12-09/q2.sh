#!/usr/bin/env bash
# 2026-12-09 q2 (after q1). Branch code runs from worktrees with PYTHONPATH set, commits in the log:
#   ~/mtrl-dev  feat/wmt26-doc-split f4d6c17     ~/mtrl-sys  feat/wmt26-external-systems     ~/mtrl-b  feat/shared-prefix 839ef48
# 1. smoke test of sentence-level WMT26 eval (base, 4 docs per direction; pipeline check only, not a result)
# 2. score.py on one WMT26 participant (Gemma 4 4B)
# 3. candidate B GPU check; if it passes, candidate B seed 0
# 4. ntrex_dev evals of v1_sft_cont (#23): nearest to +10.1 PF and +29.0 PF, val-best, every 500 steps
# 5. candidate B seeds 1, 2 (if the check passed); val-best evals of B
# 6. quality vs cumulative B: s199/s399/s599/s799/s999 of GRPO, C, A + C x 3 seeds
cd ~/mtrl
PY=~/miniforge3/envs/mtrl/bin/python
PY_SCORE=~/miniforge3/envs/mtrl-score/bin/python
C=configs/train
job() { echo "=== $(date "+%F %T") START $*"; "$@"; local rc=$?; echo "=== $(date "+%F %T") END rc=$rc $*"; return $rc; }
ev() {  # config run step [workdir]
    local name=$2_s$3 wd=${4:-$HOME/mtrl}
    [ -f runs/$name/eval/ntrex_dev/scores.jsonl ] && { echo "[skip] $name"; return; }
    ( cd $wd && export PYTHONPATH=$wd/src && job $PY scripts/eval_adapter.py $C/$1.yaml --adapter runs/$2/ckpt/step_$(printf %06d $3)/adapter --split ntrex_dev --name $name \
      && job $PY_SCORE scripts/score.py --config runs/$name/eval/ntrex_dev/score.yaml )
}
valbest() {  # run -> val-best saved step (val chrF++)
    $PY - "$1" <<"PYEOF"
import json, sys
from pathlib import Path
run = sys.argv[1]
saved = {int(p.name[5:]) for p in Path(f"runs/{run}/ckpt").glob("step_*")}
val = [v for v in map(json.loads, open(f"runs/{run}/val_log.jsonl")) if v["step"] in saved]
print(max(val, key=lambda v: v["val_chrf"])["step"])
PYEOF
}
until grep -q "ALL DONE" runs/_ops/2026-12-09/q1.log; do sleep 60; done

( cd ~/mtrl-dev && export PYTHONPATH=$HOME/mtrl-dev/src && job $PY scripts/eval_adapter.py $C/exp1_v1/grpo_from_sft.yaml --base --split wmt26_test --limit 4 --doc-split --max-new-tokens 2048 --batch-size 32 --name smoke_wmt26_sent \
  && job $PY_SCORE scripts/score.py --config runs/smoke_wmt26_sent/eval/wmt26_test_sent/score.yaml )
( cd ~/mtrl-sys && export PYTHONPATH=$HOME/mtrl-sys/src && job $PY_SCORE scripts/score.py --config "runs/wmt26_systems/Gemma_4_-_4B/eval/wmt26_test/score.yaml" )

B_OK=0
( cd ~/mtrl-b && export PYTHONPATH=$HOME/mtrl-b/src && job $PY scripts/pilots/check_shared_prefix.py runs/exp1_sft/ckpt/step_011576/adapter ) && B_OK=1
[ $B_OK = 1 ] && ( cd ~/mtrl-b && export PYTHONPATH=$HOME/mtrl-b/src && job $PY scripts/train.py $C/exp2/shared_prefix.yaml )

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
print(" ".join(map(str, sorted({near(10.1), near(29.0), best} | {s for s in saved if (s + 1) % 500 == 0}))))
PYEOF
)
echo "[select] v1_sft_cont steps: $SFT_STEPS"
for s in $SFT_STEPS; do ev exp1_v1/sft_cont v1_sft_cont $s; done

if [ $B_OK = 1 ]; then
    for c in shared_prefix_seed1 shared_prefix_seed2; do ( cd ~/mtrl-b && export PYTHONPATH=$HOME/mtrl-b/src && job $PY scripts/train.py $C/exp2/$c.yaml ); done
    for pair in shared_prefix:exp2_shared_prefix shared_prefix_seed1:exp2_shared_prefix_seed1 shared_prefix_seed2:exp2_shared_prefix_seed2; do
        st=$(valbest ${pair#*:}) && echo "[select] ${pair#*:} val-best step $st" && ev exp2/${pair%%:*} ${pair#*:} $st $HOME/mtrl-b
    done
fi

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
