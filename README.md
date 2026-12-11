# mtrl

Compute-efficient reinforcement learning (GRPO-style) for low-resource English-to-xx machine translation with small language models.

**Zero-shot evaluation:** off-the-shelf `Qwen3.5-0.8B` and `Qwen3.5-2B` translate a fixed set of segments; outputs are gated, scored, and summarised to choose directions and verify signal (pilot results: [docs/language_selection.md](docs/language_selection.md)):

1. How good are the models zero-shot on each direction, and how much headroom is left?
2. With thinking enabled, what share of the generated tokens is reasoning, and does it improve quality?
3. When sampling G = 8 translations per segment at T = 1.0, how much does the reward vary within a group? Near-zero variance means GRPO gets no learning signal.
4. How often do outputs fail the rule-based gate (parse failure, empty output, copied source, wrong language, abnormal length), and for which reasons?

**Post-training:** LoRA SFT and compute-efficient group policy-gradient RL (GRPO, DAPO, Prompt-Once Stop-Gradient, PODS max-variance rollout down-sampling, and lossless prefix reuse) on the MetricX-24 QE reward with Qwen3.5-2B, trained on WMT26 mtdata corpora (`en-hy`, `en-kk`, `en-be`, `en-is`, plus `en-cs` control) and developed on NTREX-128; WMT26 is the held-out test set. See [docs/research_plan.md](docs/research_plan.md) for the locked research scope, [docs/results.md](docs/results.md) for all verified experimental results, [docs/data.md](docs/data.md) for directions and data, [docs/training.md](docs/training.md) for usage and platforms, and [docs/train_merge_plan.md](docs/train_merge_plan.md) for the migration from `results/ym`.

**Core data convention:** every model output is split into a *reasoning* part and a *translation* part (`Rollout.reasoning`, `Rollout.translation`) with separate token counts. Because zero-shot and RL pilots showed that thinking mode hurts quality and inflates token cost 3x-58x on Qwen3.5-2B, all main post-training runs operate with thinking disabled and focus compute reduction on prompt encoding (Prompt-Once Stop-Gradient) and rollout selection (PODS 4/8 down-sampling).

Code is developed on a laptop; all scripts run on a single-GPU Linux server (RTX 4070 Super, 12 GB).

---

## 1. Repository layout

| Path | Contents |
| --- | --- |
| `configs/zeroshot.yaml` | Experiment config: directions, models, thinking settings, sampling, prompt template, metrics |
| `configs/quick.yaml` | Quick end-to-end check: en-is only, Qwen3.5-0.8B, thinking off, 5 documents; results go to `runs/quick/` |
| `configs/env/local_4070S_12G.yaml` | Hardware and paths: dtype, vLLM memory settings, scoring batch size |
| `configs/env/dinfk_1080Ti_11G.yaml` | D-INFK student cluster (GTX 1080 Ti, fp16, no vLLM); written, not yet tested |
| `configs/train/` | Training configs (`base:` inheritance): `_common`, `_base_rl`, `_base_sft`, `baselines/` (SFT, continued SFT, GRPO, DAPO), `efficiency/` (Prompt-Once Stop-Gradient, PODS 4/8, Single PPO Epoch, combinations, lossless translation prefix reuse), `ablations/` (reward, gate, decoding diagnostics, Random 4/8 control for PODS 4/8), `quick_*` smoke tests, and `ym/` historical presets |
| `configs/train_data.yaml` | Training / development / test data definition (`scripts/prepare_train_data.py`) |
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
| `src/mtrl/train/` | Training: `policy` (LoRA), `advantage`, `losses`, `masks`, `rl` (GRPO/DAPO, Prompt-Once Stop-Gradient, PODS down-sampling), `sft`, `translation_prefix` (lossless Qwen3.5 prefix reuse), `checkpoint`, `evaluate` |
| `src/mtrl/common/train_config.py` | Training config loader and validation |
| `src/mtrl/data/parallel_corpus.py`, `ntrex_converter.py` | Training pairs from mtdata (cleaning, deduplication, decontamination, cap); NTREX-128 development splits |
| `src/mtrl/data/flores_converter.py` | FLORES+ reader (decontamination list; the first exploration trained on it) |
| `src/mtrl/generation/hf_generate.py` | HF generation for training rollouts and adapter evaluation |
| `src/mtrl/scoring/server.py`, `client.py` | MetricX HTTP service (scoring env) and its client (training env) |
| `scripts/train.py`, `eval_adapter.py`, `compare_runs.py` | Train a config, evaluate adapters / the base model, tabulate runs |
| `scripts/prepare_train_data.py`, `scorer_server.py`, `convert_ym_ckpt.py` | training / dev / test data (`configs/train_data.yaml`, rationale in `docs/data.md`), scoring service, results/ym checkpoint conversion |
| `scripts/check_rollout_logprobs.py` | Diagnostic: sampling and training forward agree on token log-probs |
| `scripts/pilots/`, `configs/pilots/` | One-off measurements behind the docs: language-selection pilots, platform speed, FLORES+-era drift check |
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

## 7. Known hardware and metric notes

- **MetricX equivalence verified.** `scripts/verify_metricx.py` verified that our `MT5ForConditionalGeneration` wrapper matches the official `MT5ForRegression` within bf16 rounding tolerance (0.25).
- **MetricX input length.** MetricX truncates its input (source + translation) to 1536 tokens. On WMT26 document-level evaluation (`--doc-split`), documents are split into sentences for translation and rejoined for scoring; roughly the longest 10-15% of WMT26 documents exceed 1536 tokens.
- **Qwen3.5 in vLLM.** The small Qwen3.5 models are published as image-text-to-text. Text-only prompts work with `limit_mm_per_prompt={image: 0, video: 0}`.
- **CometKiwi22 access.** Requires an accepted gated-model agreement on Hugging Face for the token in `.env`.
- **Byte-level BPE caveat for repetition penalty.** Do not use `repetition_penalty > 1.0` as the primary decoding protocol on Qwen3.5: scripts split into single UTF-8 bytes (such as Armenian, `en-hy`) suffer severe quality degradation (-2.0 to -2.6 COMET-22) under repetition penalty. Use standard greedy decoding as the primary evaluation protocol.
