#!/usr/bin/env bash
# Follow-up experiments after the plateau results, one after another on one GPU (run inside tmux):
#   bash scripts/switch_all.sh
# 1. switch point: GRPO vs equal-budget SFT from SFT snapshots at 500 / 1,500 / 4,000 / 7,500 steps,
#    with the best checkpoint by dev chrF++ kept (early-stopped RL)            configs/suites/switch.yaml
# 2. dev evaluation of all of them (1,500 segments, every metric)
# 3. best-of-N reranking with MetricX-QE on dev: plateau/sft with N = 16, plateau/grpo_k0_s0 with N = 8
# 4. held-out documents (line by line) for the switch-point runs
# 5. held-out documents for runs that so far had dev results only (second SFT start, 2B seeds 1 and 2)
# Finished training runs and existing evaluations are skipped, so the script can be restarted.
set -u
cd "$(dirname "$0")/.."
PY=/data/116-1/users/xuyao/mtrl/envs/mtrl-score/bin/python
RUNS=/data/116-1/users/xuyao/mtrl/runs
export CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-0}" CUDA_DEVICE_ORDER=PCI_BUS_ID PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

stage() { echo; echo "######## $(date '+%F %T') $*"; }

run_eval() {   # run_eval TAG LOGNAME RUN EXTRA_ARGS...   (skips missing runs and finished evaluations)
  local tag=$1 log=$2 r=$3; shift 3
  if [ -f "$RUNS/$r/$tag/scores.jsonl" ]; then echo "== $r: $tag exists"; return; fi
  if [ ! -f "$RUNS/$r/summary.json" ]; then echo "== $r: not trained, skipping $tag"; return; fi
  echo "== $r: $tag"
  $PY scripts/evaluate.py --run "$r" "$@" > "$RUNS/$r/$log" 2>&1 || echo "FAILED $tag of $r (see $RUNS/$r/$log)"
}
dev_eval() { for r in "$@"; do run_eval eval_sent_dev eval_sent_dev.log "$r" --split sent_dev --max-new-tokens 192 --batch-size 128; done; }
heldout_eval() { for r in "$@"; do run_eval eval_wmt26_heldout_lines eval_heldout_lines.log "$r" --split wmt26_heldout --line-split --max-new-tokens 384 --batch-size 128; done; }

SW=()
for n in 500 1500 4000; do SW+=("switch/grpo_at$n" "switch/grpo_at$n/best" "switch/ctrl_at$n"); done
SW+=("switch/grpo_at7500" "switch/grpo_at7500/best")

stage "1. switch-point training"
$PY scripts/run_suite.py configs/suites/switch.yaml --train-only

stage "2. dev evaluation"
dev_eval switch/sft_step500 switch/sft_step1500 switch/sft_step4000 "${SW[@]}"

stage "3. best-of-N on dev"
run_eval eval_sent_dev_bo16 eval_sent_dev_bo16.log plateau/sft --split sent_dev --samples 16 --max-new-tokens 192 --batch-size 256
run_eval eval_sent_dev_bo8 eval_sent_dev_bo8.log plateau/grpo_k0_s0 --split sent_dev --samples 8 --max-new-tokens 192 --batch-size 256

stage "4. held-out, switch point"
heldout_eval "${SW[@]}"

stage "5. held-out, remaining seeds"
heldout_eval plateau_b/sft plateau_b/grpo_k0 plateau_b/sft_ctrl \
  plateau2b/grpo_k0_s1 plateau2b/sft_ctrl_s1 plateau2b/grpo_k0_s2 plateau2b/sft_ctrl_s2

stage "ALL DONE"
