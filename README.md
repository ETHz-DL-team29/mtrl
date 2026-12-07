# mtrl

Compute-efficient reinforcement learning (GRPO-style) for low-resource English-to-xx machine translation with small language models.

The repository has two parts:

- **Zero-shot evaluation** (Sections 3-6): off-the-shelf Qwen3.5-0.8B and Qwen3.5-2B translate a fixed set of segments with vLLM; the outputs are checked, scored and summarised. It answers how good the models are per direction, how much of the output is reasoning, how much the reward varies within a group of G = 8 samples, and how often outputs fail the rule-based gate.
- **Training experiments** (Section 7): SFT, GRPO and DAPO with selective token updates and reasoning-prefix reuse, compute accounting in FLOPs, and the experiment suites of the proposal.

**Core data convention:** every model output is split into a *reasoning* part and a *translation* part, and the tokens of each part are counted separately (`Rollout.reasoning`, `Rollout.translation`). Both planned methods, selective token updates and reasoning-prefix reuse, depend on this split.

**Results:** see [`RESULTS.md`](RESULTS.md). In short, QE-reward GRPO beats SFT at equal compute once SFT has plateaued (0.8B and 2B, held-out COMET-22 +0.035); reasoning and the efficiency interventions did not pay off at 0.8B.

Two machines are configured: a single RTX 4070 Super (12 GB; zero-shot stage only) and `cudahpc25` (A40, 48 GB; everything). On `cudahpc25` all large files live under `/data/116-1/users/xuyao/mtrl` (Section 2.1).

---

## 1. Repository layout

| Path | Contents |
| --- | --- |
| `configs/zeroshot.yaml` | Experiment config: directions, models, thinking settings, sampling, prompt template, metrics |
| `configs/quick.yaml` | Quick end-to-end check: en-is only, Qwen3.5-0.8B, thinking off, 5 documents; results go to `runs/quick/` |
| `configs/env/local_4070S_12G.yaml` | Hardware and paths: dtype, vLLM memory settings, scoring batch size |
| `configs/env/euler_1080Ti_11G.yaml` | Placeholder (comments only) for the Euler cluster; not used yet |
| `configs/languages.yaml` | Per target language: English name, fastText label, allowed length ratio, WMT26 language code |
| `src/mtrl/common/` | Shared foundation used by every stage |
| `src/mtrl/common/config.py` | Loads and merges the experiment and env configs; writes `config.resolved.yaml` |
| `src/mtrl/common/env_setup.py` | Sets cache directories, reads `.env`, checks that the GPU matches the env name |
| `src/mtrl/common/records.py` | Record types: `Segment` (source and optional reference), `Rollout` (one model output), `Score` (gate result, metrics, reward) |
| `src/mtrl/common/jsonl_io.py` | jsonl read/write, crash-safe append, set of completed keys for resuming |
| `src/mtrl/common/flops_accounting.py` | FLOPs accounting from token counts (pure functions) |
| `src/mtrl/data/segment_loader.py` | `load_segments()`: reads processed `Segment` files |
| `src/mtrl/data/wmt26_converter.py` | WMT26 test set -> `Segment` rows; HTML-to-text cleanup |
| `src/mtrl/generation/` | Producing model outputs |
| `src/mtrl/generation/prompting.py` | `build_messages()` and `parse_output()` (reasoning/translation split, wrapper stripping) |
| `src/mtrl/generation/vllm_generate.py` | Generation with vLLM |
| `src/mtrl/scoring/` | Judging model outputs |
| `src/mtrl/scoring/rule_gate.py` | Rule-based gate: parse_fail, empty, copy_source, wrong_lang, length_ratio |
| `src/mtrl/scoring/metrics.py` | MetricX-24 (QE and reference-based), CometKiwi22, chrF++, COMET-22 behind one signature |
| `src/mtrl/scoring/reward.py` | `reward = gate * (1 - MetricX_QE / 25)` |
| `src/mtrl/analysis/zeroshot_stats.py` | Summary tables and figures |
| `src/mtrl/train/` | Training: `config.py`, `policy.py` (HF model, generation), `rollout.py`, `masks.py`, `prefixes.py`, `grpo.py`, `sft.py`, `evalloop.py`, `reward_client.py` |
| `src/mtrl/scoring/reward_server.py` | Gate + MetricX reward as a process the trainer talks to |
| `configs/train_data.yaml` | MTData corpora, filters and split sizes for the training data |
| `configs/exp/`, `configs/suites/` | One config per training run; suites list the runs of an experiment series |
| `configs/train/` | Smoke-test configs (a few steps per code path) |
| `configs/env/cudahpc_A40_48G.yaml` | Env config of the A40 server; all paths on `/data/116-1` |
| `scripts/prepare_train_data.py`, `train.py`, `evaluate.py`, `run_suite.py`, `report.py` | Training-data preparation, one training run, final evaluation, suite runner, compute-quality report |
| `scripts/run.py` | **Main entry point**: runs all stages for one config |
| `scripts/` (others) | One script per stage: `download.py`, `prepare_data.py`, `generate.py`, `score.py`, `analyze.py` |
| `scripts/verify_metricx.py` | One-off check that our MetricX scores match the official implementation (Section 3.7) |
| `scripts/_cli.py` | Shared command-line arguments of the stage scripts |
| `setup/` | Install script and dependency lists for the two conda envs (generation, scoring) |
| `tests/` | CPU-only tests; no GPU packages required |
| `data/`, `runs/` | Data and run outputs; not tracked by git (see Section 5) |

---

## 2. Installation (Linux server, once)

```bash
git clone https://github.com/ETHz-DL-team29/mtrl.git && cd mtrl
```

```bash
bash setup/install_local_4070S_12G.sh
```

The script creates (or reuses) **two conda environments**, because the generation and scoring dependencies cannot be installed together:

| Env | Contents | Used by |
| --- | --- | --- |
| `mtrl` (Python 3.12) | vLLM, which pulls torch, CUDA and transformers 5.x (Qwen3.5 exists only in transformers >= 5) | `generate` |
| `mtrl-score` (Python 3.11) | unbabel-comet (requires transformers < 5, numpy < 2, huggingface-hub < 1, protobuf < 5), MetricX, sacrebleu, fastText, pandas, matplotlib, pytest | `download`, `prepare`, `score`, `analyze`, tests, `verify_metricx.py` |

In each env it installs the requirements (`setup/requirements-generate.txt`, `setup/requirements-score.txt`; vLLM first, so that it decides the torch and CUDA versions), installs the package itself (`pip install -e .`), and writes the installed versions to `setup/requirements-{generate,score}.lock.txt`. **Commit the two lock files after the first successful install.** The script downloads no models or data; `scripts/run.py` does that.

The env config maps each stage group to its interpreter (`python.generate`, `python.score` in `configs/env/local_4070S_12G.yaml`); the script prints the actual paths at the end, so check that they match. A platform where everything fits in one env simply omits the `python` entry.

Create the per-machine settings file:

```bash
cp .env.example .env
```

Edit `.env` and set:

- `HF_TOKEN=...`: Hugging Face token used for all model downloads;
- `MTRL_ENV=local_4070S_12G`: the env config this machine uses, so that `--env` never has to be typed.

`.env` is git-ignored. CometKiwi22 (`Unbabel/wmt22-cometkiwi-da`) is gated: accept its terms on the Hugging Face model page with the account that owns the token.

Verify the install:

```bash
conda activate mtrl-score && pytest -q
```

### 2.1 A40 server (`cudahpc25`)

```bash
bash setup/install_cudahpc_A40_48G.sh
```

Differences from the 4070S install:

- The two conda envs are created by prefix in `/data/116-1/users/xuyao/mtrl/envs/` (`mtrl`, `mtrl-score`), and pip / conda caches, models, data and runs go to the same disk. Activate by path: `conda activate /data/116-1/users/xuyao/mtrl/envs/mtrl-score`.
- The server's NVIDIA driver (555.42) supports CUDA 12.x only, while the PyPI wheels of vLLM 0.32 and torch are built for CUDA 13. The script installs the `+cu129` release wheel of vLLM 0.32.0 and torch 2.13.0 from the cu129 index in both envs.
- `.env` needs `MTRL_ENV=cudahpc_A40_48G` and `CUDA_VISIBLE_DEVICES=0`. The code sets `CUDA_DEVICE_ORDER=PCI_BUS_ID`, so the index means the same card as in `nvidia-smi` (the server mixes A40 and L40S cards, and CUDA's default order differs).

---

## 3. Running

Everything is driven by one command and one config file. Run from the repository root with the scoring env active (`conda activate mtrl-score`); `run.py` starts every stage with the interpreter of its env, so the active env only matters for `run.py` itself.

### 3.1 Quick end-to-end check (run this first)

```bash
python scripts/run.py configs/quick.yaml
```

This runs en-is only, Qwen3.5-0.8B, thinking off and 5 documents, and finishes in a few minutes. Afterwards `runs/quick/report/summary.md` should exist. If a stage fails, the error is in `runs/quick/logs/<stage>.log`.

### 3.2 Full zero-shot run

```bash
python scripts/run.py configs/zeroshot.yaml
```

Start it inside `tmux` so that it survives a dropped SSH connection. Results go to `runs/zeroshot_v1/`.

### 3.3 What `run.py` does

It runs five stages in order, each in its own process and with the interpreter of its conda env. Generation and scoring therefore never share the GPU, and scoring loads one metric model at a time.

| Stage | Script | Env | What it does |
| --- | --- | --- | --- |
| `download` | `download.py` | `mtrl-score` | **The only stage that uses the network.** Downloads the policy models, the scorer models and the tokenizers they load (MetricX + mT5, CometKiwi + InfoXLM, COMET-22 + XLM-R) into the Hugging Face cache, and the WMT26 test set and fastText `lid.176.bin` into `data/`. Fails early if a required model is unavailable; warns if a gated optional one (CometKiwi) is |
| `prepare` | `prepare_data.py` | `mtrl-score` | Offline: converts `data/raw/wmt26-genmt.jsonl` into `data/processed/{direction}/{split}.jsonl`; skips directions that already exist |
| `generate` | `generate.py` | `mtrl` | Greedy + G sampled outputs with vLLM -> `rollouts.jsonl` |
| `score` | `score.py` | `mtrl-score` | Gate, metrics, reward -> `scores.jsonl` |
| `analyze` | `analyze.py` | `mtrl-score` | Summary tables and figures -> `report/` |

Where downloads go: models and tokenizers in the Hugging Face cache (`paths.hf_home` in the env config); everything else under `data/` (`data/raw/` for the test set, `data/models/` for fastText, `data/processed/` for converted segments).

Useful variations:

| Goal | Command |
| --- | --- |
| Run only some stages | `python scripts/run.py configs/zeroshot.yaml --stages score,analyze` |
| Use another env config | `python scripts/run.py configs/zeroshot.yaml --env <name>` |
| Change what is run | Edit or copy the config: `directions`, `models`, `thinking`, `limit`, `metrics` |

The stage scripts can also be run directly for debugging, e.g. `python scripts/score.py --config configs/zeroshot.yaml --metric chrf`. They accept `--model`, `--thinking true/false`, `--limit N` and (score only) `--metric NAME`; command-line values override the config.

### 3.4 Resuming after an interruption

Re-run the same command.

- `generate.py` appends to `rollouts.jsonl` after every `chunk_size` segments (default 50) and skips keys `(seg_id, sample_idx, model, thinking)` that already exist. An interruption loses at most the chunk in progress.
- `score.py` keeps one part file per stage, `score_parts/{gate,<metric>}.jsonl`, each resumed independently by the same key. `scores.jsonl` is rebuilt from the part files at the end of every run.
- A line truncated by an interruption is skipped on read (with a warning), and the next append starts on a fresh line.
- `download` and `prepare` skip anything already present.

### 3.5 Data: WMT26 General MT test set

Source: `data/wmt26-genmt.jsonl` of [wmt-conference/wmt26-general-mt](https://github.com/wmt-conference/wmt26-general-mt) (format checked on 2026-11-10).

- 198 documents per English-to-X direction; the same English documents for every target language.
- Human references exist for en-is and en-et only; en-hy, en-be and en-kk are scored with reference-free metrics only.
- Inputs are documents (median ~400 characters, max ~4,700). The `<p>` / `<br>` markup is converted to one line per paragraph and HTML entities are unescaped.
- Speech-domain inputs are ASR transcripts (the official text input); the manual transcript is kept in `meta.gold_transcript`. Video and screenshot inputs are ignored.
- This is the official test set; WMT26 has no separate dev set, so `split: test`.

### 3.6 Expected runtime (estimate, not measured)

Full run: 5 directions x 198 documents x 2 models x 2 thinking settings x 9 outputs (1 greedy + 8 samples) = 35,640 outputs.

- Thinking off: assuming ~400 tokens per output (document-level), about 7M generated tokens.
- Thinking on: assuming ~1,400 tokens per output, about 25M generated tokens.
- At an assumed vLLM throughput of ~5k tokens/s (0.8B) and ~2.5k tokens/s (2B) on the 4070 Super, generation takes about 3 hours; scoring adds about 1-1.5 hours.

**Total: about 4-5 hours, which should fit in one night.** The throughput figures are assumptions. After the quick check, re-estimate from measured throughput:

```bash
python -c "import pandas as pd; d=pd.read_json('runs/quick/compute.jsonl',lines=True); g=d[d.type=='gen']; print((g.reasoning_tokens+g.translation_tokens).sum()/g.wall_s.sum(),'gen tok/s')"
```

If the full run is not expected to finish overnight, report the estimate before reducing its scope.

### 3.7 Verifying MetricX

Run once on the GPU server after the quick check, before trusting any reward:

```bash
conda activate mtrl-score && python scripts/verify_metricx.py configs/quick.yaml
```

It scores the same inputs (the first 16 rollouts, or references if no rollouts exist yet) with our implementation and with the official `MT5ForRegression` from google-research/metricx (cloned into `data/external/metricx` on first use, never pip-installed), and prints both scores and their absolute difference per example, plus the maximum and mean difference for the QE and, when every example has a reference, the reference-based mode. It exits with `OK` and status 0 if the maximum difference is within the tolerance (0.25 for bf16, i.e. two bf16 rounding steps in the 16-32 range, 0.05 for fp16, 1e-3 for fp32; override with `--tol`), and with `MISMATCH` and status 1 otherwise.

---

## 4. Configuration

- **Experiment configs** (`configs/zeroshot.yaml`) specify *what* to run and contain no paths or memory settings. **Env configs** (`configs/env/*.yaml`) specify hardware and paths only. A top-level key defined in both, or an unknown key, raises an error.
- **Env selection:** `--env` if given, otherwise `MTRL_ENV` from the shell or `.env`.
- **Env naming:** `[provider]_[gpu]_[gdram]`, e.g. `local_4070S_12G`. The file name, the `name` field and the env name used must be identical, and the memory in the name must equal `gpu.mem_gb`.
- **GPU check** at the start of `generate.py` and `score.py`; any failure aborts the run instead of silently downgrading:
  - the device name must contain `gpu.match`;
  - total memory must be within 15% of `gpu.mem_gb`;
  - `dtype: bf16` requires compute capability >= 8.0;
  - `use_vllm: true` requires compute capability >= 7.0.
- Relative paths in env configs are resolved against the repository root.
- `limit` (experiment config) keeps only the first N documents per direction; `null` means all.
- Output length limits: 3072 tokens with thinking off, 6144 with thinking on, sized for document-level inputs. `vllm.max_model_len: 8192` must cover the prompt plus the output limit.
- The `len_ratio` ranges in `languages.yaml` are initial values; re-tune them from the length distribution of the greedy outputs.

---

## 5. Outputs (`runs/{run_name}/`)

| File | Contents |
| --- | --- |
| `config.resolved.yaml` | Merged config, git commit and timestamp (rewritten by every `generate.py` / `score.py` run) |
| `rollouts.jsonl` | One `Rollout` per line: raw output, reasoning and translation, prompt/reasoning/translation token counts, finish reason, parse status. Greedy outputs have `sample_idx = -1`; samples have `0..G-1` |
| `score_parts/gate.jsonl` | Gate result and failure reason per rollout |
| `score_parts/<metric>.jsonl` | Metric value per rollout. Empty or unparsable translations are not scored; reference-based metrics are computed only where a reference exists |
| `scores.jsonl` | One `Score` per line: gate result, `metrics` dict (missing metrics omitted, never written as 0), reward. Reward is 0 if the gate fails and null if the gate passes but MetricX-QE has not been computed yet |
| `compute.jsonl` | `type=header`: GPU name, memory, compute capability. `type=gen`: tokens, FLOPs, wall time and GPU memory per generation chunk. `type=score`: inputs, tokens, FLOPs and wall time per scoring chunk |
| `report/summary.csv` | All statistics per (direction, model, thinking) |
| `report/summary.md` | Main table and gate-failure breakdown |
| `report/reward_thinking.png` | Greedy reward with thinking on vs. off, per direction |
| `report/reward_std_hist.png` | Distribution of the within-group reward standard deviation |

Main columns of `summary`:

| Column | Meaning |
| --- | --- |
| `qe_greedy_mean` | Mean MetricX-24 QE of greedy outputs (0-25, lower is better) |
| `kiwi_greedy_mean` | Mean CometKiwi22 of greedy outputs (if available) |
| `reward_greedy_mean` | Mean reward of greedy outputs |
| `gate_fail_rate`, `gate_fail_<reason>` | Share of scored rollouts failing the gate, overall and per reason |
| `reward_std_within_group_mean` | Standard deviation of the G sampled rewards per segment, averaged over segments |
| `frac_low_variance_groups` | Share of segments whose within-group std is below `analysis.low_variance_eps` (groups rejected entirely by the gate count as low-variance) |
| `best_of_G_minus_mean` | Per segment, max minus mean of the G rewards, averaged; a rough measure of learnable headroom |
| `reasoning_tokens_mean`, `translation_tokens_mean` | Mean token counts of the two output parts |
| `reasoning_token_share` | Reasoning tokens as a share of all generated tokens |
| `truncation_rate` | Share of outputs with `finish_reason == "length"` |
| `B_test_flops` | Generation plus scoring FLOPs |

**FLOPs accounting:**

- Forward pass: 2 * N * tokens; training step: 6 * N * tokens. Parameter counts N come from the config (`models[].n_params`, `scorer_params`), so analysis never loads a model.
- Prompt tokens are counted once per rollout, without credit for vLLM prefix caching; generation FLOPs are therefore an upper bound.
- Scorer input tokens are counted with the mT5 tokenizer for all neural metrics, which is an approximation for the COMET models.

---

## 6. Implementation notes

- **Thinking switch.** Thinking is controlled by the chat-template argument `enable_thinking`, not by the prompt.
  - With thinking on, the Qwen3.5 template ends the prompt with `<think>`, so the output usually contains only the closing `</think>`. `parse_output` handles both forms.
  - Thinking on but no `</think>` in the output (typically truncation at the length limit) is recorded as `parse_ok = False`.
  - Thinking off: a leading empty `<think></think>` block is tolerated; any other think tag (the 0.8B model sometimes emits a stray `</think>` mid-output) is recorded as `parse_ok = False`, so the output is gated as `parse_fail` and not scored. Its text is kept as the translation so that its tokens still count towards the FLOPs.
- **Wrapper stripping.** The rules live in two lists in `generation/prompting.py`, `PREFIX_PATTERNS` and `QUOTE_PAIRS`; extend them there.
- **Seeds.** Sampling seeds are derived from `seg_id`, so results do not depend on chunking or on where a run was resumed.
- **MetricX-24.** The official repository is not a dependency.
  - Its `MT5ForRegression` is equivalent to running Hugging Face `MT5ForConditionalGeneration` for one decoder step from token 0, reading the logit of `<extra_id_10>` (id 250089) and clamping it to [0, 25]. The checkpoint weights load directly into the Hugging Face class.
  - Input format and truncation (1536 tokens, trailing EOS removed) follow the official `predict.py`.
- **CometKiwi22** is gated. Without access, `score.py` prints a warning and skips this metric; all other metrics still run.
- **fastText and numpy >= 2.** The known `copy=False` incompatibility is worked around in `scoring/rule_gate.py` (`predict_lang`).

---

## 7. Training experiments (SFT, GRPO, DAPO)

This part implements Sections 2, 3 and 5 of the proposal: the compute budget, selective token updates, reasoning-prefix reuse, and Experiments I-IV.

### 7.1 Running

All commands run from the repository root with the scoring env active; each step is started with the interpreter of the env it needs.

```bash
# once: models, WMT26 data, parallel training data (MTData), dev / held-out splits
python scripts/run.py configs/zeroshot.yaml --stages download,prepare
python scripts/prepare_train_data.py

# every code path for a few steps (about 25 minutes); run this first on a new machine
python scripts/run_suite.py configs/suites/smoke.yaml
python scripts/report.py configs/suites/smoke.yaml

# the experiments (inside tmux; finished runs are skipped when the command is repeated)
python scripts/run_suite.py configs/suites/main.yaml
python scripts/report.py configs/suites/main.yaml
```

A single run: `<generation env python> scripts/train.py --config configs/exp/e1_grpo_k64.yaml`. A single final evaluation: `python scripts/evaluate.py --run exp/e1_grpo_k64`.

The experiments reported in `RESULTS.md` start RL from an SFT model trained to its plateau:

```bash
python scripts/run_suite.py configs/suites/plateau.yaml   # SFT plateau, GRPO kappa=0 and SFT control, 3 seeds
bash scripts/plateau_all.sh                               # round 2 (kappa=64 variants), second SFT start, 2B, all evaluations
python scripts/analysis/plateau_results.py --out reports/plateau/tables.md
```

`scripts/switch_all.sh` runs the follow-ups (switch point `configs/suites/switch.yaml`, best-of-N, remaining held-out evaluations); `scripts/analysis/best_of_n.py` summarises best-of-N. Both chain scripts run on `CUDA_VISIBLE_DEVICES` (default 0) and skip finished runs and evaluations, so they can be restarted; their logs are `runs/logs/plateau_all.log` and `runs/logs/switch_all.log`. Options used there:

- **Early stopping:** `budget.early_stop: {metric: sent_dev.chrf, patience: 3, min_delta: 0.3}` stops a run once the dev metric has not improved by `min_delta` for `patience` evaluations (`summary.json` then has `stopped_by: early_stop`). Used for the SFT plateau runs.
- **Snapshots and best checkpoint:** `snapshot_steps: [500, 1500]` saves the model at those steps as runs `{run_name}_step{N}` (usable as `init_from`); `eval.save_best: sent_dev.chrf` keeps the best evaluation's weights in `runs/{run_name}/best/`, which `evaluate.py --run {run_name}/best` evaluates.
- **Best-of-N:** `scripts/evaluate.py --run RUN --split sent_dev --samples N [--temperature T]` draws N sampled translations per segment (thinking off) into `eval_sent_dev_bo{N}/`.
- **Line-by-line held-out evaluation:** `scripts/evaluate.py --run RUN --split wmt26_heldout --line-split` translates each document line by line and rejoins the lines, writing to `eval_wmt26_heldout_lines/`. The models are trained on sentences and degrade on whole documents.

After changing the torch or transformers version, re-run the model-level check of the translation-only update (generation env, about a minute):

```bash
/data/116-1/users/xuyao/mtrl/envs/mtrl/bin/python scripts/checks/check_cached_update.py
```

It compares log-probs from the split pass (cached prefix without gradient, translation with gradient) with an ordinary full pass and runs one update per mask regime.

### 7.2 Data

| File (`data/processed/{direction}/`) | Contents | Used for |
| --- | --- | --- |
| `train.jsonl` | Filtered, shuffled sentence pairs from MTData (`configs/train_data.yaml` lists the corpora) | Rows 0-3999: SFT warm-up. Later rows: RL (sources only) and budget-matched SFT (sources and references) |
| `sent_dev.jsonl` | 300 sentence pairs held out of `train` | Dev curves; has references in all five directions |
| `wmt26_dev.jsonl` | 48 of the 198 WMT26 documents (the same ones in every direction) | Document-level dev, for tuning |
| `wmt26_heldout.jsonl` | The other 150 WMT26 documents | Final results only |

Filters: 20-400 characters, target/source length ratio 0.5-2.0, exact duplicates removed, fastText language id on both sides, at most 40,000 pairs per corpus and 60,000 per direction. FLORES and NTREX are not used.

### 7.3 Method summary

- **Policy.** Hugging Face `Qwen3_5ForCausalLM`, full fine-tuning, fp32 weights with bf16 autocast, AdamW. vLLM is not used in training because rollouts must come from the weights being updated.
- **Reward.** `mtrl.scoring.reward_server` runs in the scoring env as a child process of the trainer and returns the same gate and `gate x (1 - MetricX-QE / 25)` reward as `scripts/score.py`.
- **Rollouts** (`train/rollout.py`). Two phases: reasoning, then translation. The reasoning budget kappa (`rl.reasoning_budget`) caps the reasoning length; a prefix that is still open at the cap gets the closing tag appended. kappa = 0 switches thinking off.
- **Loss** (`train/grpo.py`). The clipped, group-normalised objective of the proposal, normalised by the number of selected tokens; no critic and no KL term. With `ppo_epochs: 1` (default) the importance ratio is 1 and the clip is inactive. DAPO = wider upper clip (0.28) plus dynamic sampling, which resamples groups whose rewards are all equal.
- **Selective token updates** (`train/masks.py`, `rl.mask.regime`): `full`, `translation`, `subset` (translation plus a share `q` of the reasoning tokens, chosen at random or by entropy). `translation` encodes prompt and reasoning without gradient and backpropagates through the translation tokens only; `subset` only changes the loss mask.
- **Reasoning-prefix reuse** (`train/prefixes.py`, `rl.prefix`): `K` prefixes per source shared by the `G` rollouts; `perturb: true` randomly keeps, drops or masks prefix tokens; `source: buffer` reuses prefixes stored for a source seen before. Retrieved or perturbed prefixes are context only and never receive a loss.
- **Budget** (`common/flops_accounting.py`, `BudgetLedger`). B_test = 2N per context or generated token in rollouts, plus 2 N_scorer per MetricX input token. B_back = 6N per token in a pass with gradient, plus 2N per token encoded without gradient inside the update. B is cumulative from the pretrained model: a run started from the warm-up inherits its budget. Evaluation compute is not counted. Wall-clock time per phase and peak GPU memory are logged next to the FLOPs.
- **Equal-budget SFT.** `budget.match_budget_of: <run>` stops a run when it has spent the final budget of another run; `exp/r_sft_matched` continues the warm-up until the budget of the most expensive RL run of Experiment I. `scripts/report.py` reads the SFT curve at every other run's budget.

### 7.4 Experiments (`configs/exp/`, suite `configs/suites/main.yaml`)

All runs use Qwen3.5-0.8B, the five directions mixed, G = 8, 8 sources per step, 200 steps, and start from the SFT warm-up `exp/r0_sft_warmup` (R0).

| Experiment | Runs | Factor |
| --- | --- | --- |
| I. Frontier | `e1_grpo_k0`, `e1_dapo_k0`, `e1_grpo_k64`, `e1_dapo_k64`, `e1_grpo_k256`, `r_sft_matched` | Algorithm and reasoning budget (0 / 64 / 256 tokens), against SFT at equal budget |
| II. Selective updates | `e2_translation`, `e2_subset_q25/q50/q75`, `e2_entropy_q50` (full-token = `e1_grpo_k64`) | Mask regime and retention rate q |
| III. Prefix reuse | `e3_shared_k4/k2/k1`, `e3_masked_k2/k1`, `e3_buffer_k2` with `e3_pool_control` (no reuse = `e1_grpo_k64`) | K/G, perturbation, replay buffer |
| IV. Combination | `e4_combo_k64`, `e4_combo_masked`, `e4_combo_k256`, `e4_translation_k0` | Both interventions together, and the reasoning budget |

Results of this suite: SFT matched to the RL budget beat every RL run (`reports/main/`), because the 300-step warm-up was far from its plateau. The follow-up plateau suites (`plateau.yaml`, `plateau2.yaml`, `plateau_b.yaml`, `plateau_2b.yaml`) are described in `RESULTS.md`.

`configs/suites/main_2b.yaml` repeats the frontier and the headline interventions with Qwen3.5-2B (same config files; the suite swaps the model in and writes to `runs/exp2b/`). `configs/suites/pilot.yaml` runs 20 steps of four RL variants to measure speed and memory on a new machine.

### 7.5 Outputs

Per run, in `runs/{run_name}/`:

| File | Contents |
| --- | --- |
| `config.resolved.yaml` | Merged training config, env, GPU, git commit |
| `train_log.jsonl` | Per step: loss, reward mean, within-group reward std, share of zero-variance groups, gate failure rate, token counts, B_test, B_back, wall-clock per phase, peak memory |
| `curve.jsonl` | Dev performance against cumulative B (step 0 and every `eval.every_steps`) |
| `rollouts.jsonl` | Every training rollout: reasoning, translation, reward, gate reason, advantage, prefix id |
| `checkpoint/` | Final weights and tokenizer |
| `summary.json` | Final budget, GPU hours and dev results; marks the run as complete |
| `eval_{split}/` | Final evaluation: `rollouts.jsonl`, `scores.jsonl` in the zero-shot formats |

`scripts/report.py` writes `runs/reports/{suite}/`: `frontier.csv/.md/.png` (P, B_test, B_back, GPU hours, peak memory, Delta P against SFT at equal budget, eta against R0), `heldout.csv/.md` (final metrics per system and direction) and `failure_gain.md` (source copying, off-target language, omissions, lost named entities or numbers, relative to a baseline system).

### 7.6 Measured on the A40 (2026-11-11)

What has been executed on `cudahpc25`, GPU 0 (A40, 48 GB):

- `configs/suites/smoke.yaml`: all 11 training variants, final evaluation and report, without errors.
- `scripts/checks/check_cached_update.py`: the split pass of the translation-only update matches a full pass to 2e-5 in fp32.
- `configs/quick.yaml`: the zero-shot stage (vLLM generation, scoring, analysis).
- `exp/r0_sft_warmup` (the real warm-up) and `configs/suites/pilot.yaml` (20 steps of four RL variants started from it).
- `configs/suites/smoke_2b.yaml`: SFT and RL updates with Qwen3.5-2B.

`main_2b.yaml` has not been run; the 2B results come from `plateau_2b.yaml`, which needs `micro_batch: 1` (micro-batch 2 ran out of memory during SFT).

| Run (Qwen3.5-0.8B) | Time per step | Peak memory (trainer) | Dev evaluation |
| --- | --- | --- | --- |
| SFT, batch 32 | 1.4 s | 31 GB | 1.3 min |
| GRPO, kappa = 0 | 10 s | 27 GB | 1.3 min |
| GRPO, kappa = 64 | 13 s | 28 GB | 1.8 min |
| GRPO, kappa = 64, translation-only + K = 2 | 14 s | 21 GB | 1.8 min |
| GRPO, kappa = 256 | 44 s | 38 GB (micro-batch 8; the configs now use 4) | 5.3 min |

The reward scorer adds about 3 GB. Generation runs at roughly 840 tokens/s at batch 64; a decoding step costs about 75 ms almost independently of the batch size, so wall-clock time is driven by the longest rollout in a batch. With these figures the 23 remaining runs of the main suite need roughly 27 hours of training, plus the final evaluations on the held-out documents (not timed). Qwen3.5-2B fits with micro-batch 4 but fills the card (38-40 GB trainer peak, up to 48 GB device memory during SFT).

Observations from the warm-up and the pilot (20 RL steps) are superseded by `RESULTS.md`. One still applies: the SFT targets contain no reasoning, so after SFT the model writes a draft translation inside the think block; the reasoning runs measure "draft, then translate".

### 7.7 Not implemented

- The cESA audit of the QE reward, LTB diagnostics and human evaluation.
- The untuned large reference systems (Qwen3.5 27B / 35B-A3B).
- The prefix-reuse variant that masks the final response instead of the reasoning.
- Encoding a shared prefix once for all rollouts that use it in the update: Qwen3.5's layer cache cannot be indexed per batch row in transformers 5.19, so every rollout encodes its prefix itself, and the ledger counts it that way.
- Resuming a training run mid-way; an interrupted run starts again from its init.
- Multiple seeds are supported (`seed` in the config); the main suite contains one seed, the plateau suites three.

---

## 8. Open items

- **MetricX equivalence.** MetricX is computed with `MT5ForConditionalGeneration` instead of the official `MT5ForRegression` (see Section 6). Run `scripts/verify_metricx.py` (Section 3.7) on the server before trusting the rewards.
- **MetricX input length.** MetricX truncates its input (source + translation) to 1536 tokens. Roughly the longest 10-15% of WMT26 documents exceed this, so their QE score covers only the beginning of the document.
- **Qwen3.5 in vLLM.** The small Qwen3.5 models are published as image-text-to-text. Text-only prompts worked on this server in October 2026 with `limit_mm_per_prompt={image: 0, video: 0}`; re-check after a vLLM upgrade.
- **CometKiwi22 access.** Access worked in October 2026; re-check if the token or account changes.
- **MetricX bf16 checkpoint.** Confirm that `google/metricx-24-hybrid-large-v2p6-bfloat16` exists. If it does not, `download` and `score` fall back to the fp32 checkpoint loaded in the env dtype.
