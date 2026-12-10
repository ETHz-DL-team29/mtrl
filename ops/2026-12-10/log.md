# Ops log 2026-12-10 (03:10 → 11:00, unattended)

Rules as on 12-09: branch → tests → self-review → PR → CI → squash merge; no pushes to main; do not touch
`huaq`, `xu`, `results/ym`; ask before deleting data/checkpoints/branches or force-pushing.
New from the 12-09/10 discussion: single seed per arm (no extra seeds); method names spelled out, no code names.

## Plan (priority order, GPU serial)

1. Gate validation.
   - Probe set (no training): for ntrex_dev sources, synthetic outputs of known type — reference (should pass),
     copy of the English source, reference of another target language of the same source (NTREX is
     multi-parallel: wrong language with correct meaning), first half of the reference (truncation),
     reference repeated twice (run-on), empty. Score with the gate and all metrics → per-rule recall,
     false rejection on references, and whether MetricX-QE alone would catch each type.
   - GRPO without gate (reward = 1 − MetricX-QE/25 for every parsed output; gate still logged), seed 0,
     same config as the QE-reward GRPO seed 0 → gate-failure rate over training and ntrex_dev quality.
2. Thinking after SFT. Checked: the thinking-off prompt is the thinking-on prompt plus an empty
   `\n</think>\n\n`, already excluded from the loss, so #25's "mask the think span" is what the existing SFT
   already does. Test the real hypothesis instead: SFT targets with the model's own reasoning before the
   translation (reasoning masked out of the loss) vs plain SFT on the same examples and steps; evaluate with
   thinking on (parse failures, COMET-22) and off.
3. Prompt sharing with gradient (lossless) vs prompt computed once without gradient: implement the lossless
   version, check gradient equality against the standard update, one GRPO run (seed 0).
4. Strong base check and reward-model cost share (from logs), if time remains.

## Check-ins
