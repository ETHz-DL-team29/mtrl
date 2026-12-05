#!/usr/bin/env bash
# All remaining plateau experiments, one after another on one GPU (run inside tmux):
#   bash scripts/plateau_all.sh
# 1. round 2 (0.8B): mask / prefix variants with 64-token reasoning from plateau/sft, 3 seeds
# 2. dev evaluation (all 300 sent_dev segments per direction, every metric incl. COMET-22)
# 3. held-out WMT26 documents, translated line by line and rejoined (eval_wmt26_heldout_lines/)
# 4. second SFT starting point (seed 1) with GRPO and its control on top
# 5. the plateau test with Qwen3.5-2B
# Finished training runs and existing evaluations are skipped, so the script can be restarted.
set -u
cd "$(dirname "$0")/.."
PY=/data/116-1/users/xuyao/mtrl/envs/mtrl-score/bin/python
RUNS=/data/116-1/users/xuyao/mtrl/runs
export CUDA_VISIBLE_DEVICES="${CUDA_VISIBLE_DEVICES:-0}" CUDA_DEVICE_ORDER=PCI_BUS_ID PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True

stage() { echo; echo "######## $(date '+%F %T') $*"; }

dev_eval() {   # dev_eval RUN...
  for r in "$@"; do
    if [ -f "$RUNS/$r/eval_sent_dev/scores.jsonl" ]; then echo "== $r: dev evaluation exists"; continue; fi
    if [ ! -f "$RUNS/$r/summary.json" ]; then echo "== $r: not trained, skipping dev evaluation"; continue; fi
    echo "== $r: dev evaluation"
    $PY scripts/evaluate.py --run "$r" --split sent_dev --max-new-tokens 192 --batch-size 128 \
      > "$RUNS/$r/eval_sent_dev.log" 2>&1 || echo "FAILED dev evaluation of $r (see $RUNS/$r/eval_sent_dev.log)"
  done
}

heldout_eval() {   # heldout_eval RUN...   (a name starting with zeroshot/ evaluates the untuned model)
  for r in "$@"; do
    if [ -f "$RUNS/$r/eval_wmt26_heldout_lines/scores.jsonl" ]; then echo "== $r: held-out evaluation exists"; continue; fi
    case "$r" in
      zeroshot/qwen0.8b) sel=(--model Qwen/Qwen3.5-0.8B --name "$r" --n-params 0.8e9) ;;
      zeroshot/qwen2b) sel=(--model Qwen/Qwen3.5-2B --name "$r" --n-params 2.0e9) ;;
      *) if [ ! -f "$RUNS/$r/summary.json" ]; then echo "== $r: not trained, skipping held-out evaluation"; continue; fi
         sel=(--run "$r") ;;
    esac
    echo "== $r: held-out evaluation (line by line)"
    mkdir -p "$RUNS/$r"
    $PY scripts/evaluate.py "${sel[@]}" --split wmt26_heldout --line-split --max-new-tokens 384 --batch-size 128 \
      > "$RUNS/$r/eval_heldout_lines.log" 2>&1 || echo "FAILED held-out evaluation of $r (see $RUNS/$r/eval_heldout_lines.log)"
  done
}

R2=()
for s in 0 1 2; do for v in grpo trans shared2 combo; do R2+=("plateau/${v}_k64_s$s"); done; R2+=("plateau/sft_ctrl_k64_s$s"); done

stage "1. round 2 training"
$PY scripts/run_suite.py configs/suites/plateau2.yaml --train-only

stage "2. dev evaluation, round 2"
dev_eval "${R2[@]}"

stage "3. held-out documents, line by line"
heldout_eval zeroshot/qwen0.8b plateau/sft \
  plateau/grpo_k0_s0 plateau/sft_ctrl_s0 plateau/grpo_k0_s1 plateau/sft_ctrl_s1 plateau/grpo_k0_s2 plateau/sft_ctrl_s2 \
  plateau/grpo_k64_s0 plateau/trans_k64_s0 plateau/shared2_k64_s0 plateau/combo_k64_s0 plateau/sft_ctrl_k64_s0

stage "4. second SFT starting point"
$PY scripts/run_suite.py configs/suites/plateau_b.yaml --train-only
dev_eval plateau_b/sft plateau_b/grpo_k0 plateau_b/sft_ctrl

stage "5. Qwen3.5-2B"
$PY scripts/run_suite.py configs/suites/plateau_2b.yaml --train-only
dev_eval plateau2b/sft plateau2b/grpo_k0_s0 plateau2b/sft_ctrl_s0 plateau2b/grpo_k0_s1 plateau2b/sft_ctrl_s1 \
  plateau2b/grpo_k0_s2 plateau2b/sft_ctrl_s2
heldout_eval zeroshot/qwen2b plateau2b/sft plateau2b/grpo_k0_s0 plateau2b/sft_ctrl_s0

stage "ALL DONE"
