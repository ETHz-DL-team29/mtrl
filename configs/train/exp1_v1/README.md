# Experiment I v1

v0 (`../exp1/`) ran RL at lr 2e-5. From SFT, GRPO at lr 2e-5 collapses after about 400 steps
(entropy 1.5 -> 5); a KL of 0.04 to the SFT adapter does not stop it, while lr 5e-6 is stable
and the best result so far (`docs/experiments_2026-12-03.md`). v1 changes only the RL learning rate.

| Config | Start | Run name |
|---|---|---|
| `../exp1/sft.yaml` + `schedule.steps: 12500` | base | `exp1_sft` (1 epoch; RL starts from step 11576, the last before `max_hours`) |
| `grpo_from_sft.yaml` | SFT s11576 | `v1_grpo_from_sft` (seed 0 = `rlfix_lr5e-6_v2`) |
| `dapo_from_sft.yaml` | SFT s11576 | `v1_dapo_from_sft` |
| `grpo.yaml` | base | `v1_grpo` |
| `dapo.yaml` | base | `v1_dapo` |
| `sft_cont.yaml` | SFT s11576 (resumed, optimizer state kept) | `v1_sft_cont` (equal-compute SFT, #23) |

Seeds: `grpo_from_sft_seed{1,2}.yaml`. The seed changes prompt
order and rollout sampling; the SFT start and the 40-per-direction validation subset stay fixed.
