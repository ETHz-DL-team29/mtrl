"""Training config: one YAML per run, merged over DEFAULTS (and over an optional `base:` file).

Unlike the zero-shot ExpConfig this is a plain nested dict: training has many optional
knobs and every run only overrides a few of them. `resolve()` fills algorithm presets
and derived values; the result is written to runs/{run_name}/config.resolved.yaml.
"""
from __future__ import annotations

import copy
from pathlib import Path

import yaml

from mtrl.common.config import REPO_ROOT, EnvConfig, load_env, resolve_env_name

DEFAULTS = {
    "run_name": None,
    "seed": 0,
    "algo": "grpo",                     # sft | grpo | dapo
    "model": {"name": "Qwen/Qwen3.5-0.8B", "n_params": 0.8e9},
    "init_from": None,                  # run name (-> runs/{name}/checkpoint) or a path; null = pretrained
    "directions": ["en-is", "en-hy", "en-be", "en-kk", "en-et"],
    "prompt_template": ("Translate the following English text into {tgt_lang_name}.\n"
                        "Output only the translation, nothing else.\n\n{src}\n"),
    # Rows of data/processed/{direction}/train.jsonl used by this run: [offset, offset+limit).
    # The SFT warm-up takes the first rows; RL and budget-matched SFT both take the rows after it.
    "data": {"split": "train", "offset": 0, "limit": None, "max_src_chars": 400},
    "optim": {"lr": 1.0e-5, "weight_decay": 0.0, "warmup_steps": 10, "grad_clip": 1.0,
              "micro_batch": 8},        # sequences per forward/backward chunk (bounds logits memory)
    # Stop at whichever comes first. match_budget_of: stop when this run's cumulative
    # FLOPs reach the final B of another run (builds the equal-budget SFT baseline R).
    # early_stop: {metric: sent_dev.chrf, patience: 3, min_delta: 0.3} stops when the dev
    # metric has not improved by min_delta for `patience` evaluations in a row (higher = better).
    "budget": {"max_steps": 100, "max_flops": None, "match_budget_of": None, "early_stop": None},
    "sft": {"batch_size": 32, "max_tokens": 384},
    "rl": {
        "groups_per_step": 8,           # sources per update
        "G": 8,                         # rollouts per source
        "temperature": 1.0, "top_p": 1.0,
        "reasoning_budget": 0,          # kappa: max reasoning tokens per rollout; 0 = thinking off
        "max_translation_tokens": 192,
        "gen_batch_size": 64,
        "ppo_epochs": 1,                # >1 re-uses a rollout batch; the clip then becomes active
        "clip_low": 0.2, "clip_high": 0.2,
        "dynamic_sampling": False,      # DAPO: resample until groups_per_step groups have reward variance
        "min_group_std": 1.0e-4, "max_resample_rounds": 3,
        "mask": {"regime": "full",      # full | translation | subset
                 "q": 0.5,              # subset: retention rate of reasoning tokens
                 "select": "random"},   # random (reward-independent Bernoulli) | entropy (top-q by entropy)
        "prefix": {"K": None,           # reasoning prefixes per source; null = G (no reuse)
                   "source": "fresh",   # fresh | buffer (replay: reuse prefixes stored for this source)
                   "perturb": False,    # randomly keep / drop / mask stored prefix tokens
                   "p_keep": 0.8, "p_drop": 0.1, "p_mask": 0.1,
                   "mask_token": "<|fim_pad|>"},
    },
    "reward": {"copy_ratio_max": 0.8, "batch_size": 32, "scorer_n_params": 1.2e9},
    "eval": {"every_steps": 25,
             "sets": {"sent_dev": 100, "wmt26_dev": 0},   # split -> segments per direction (0 = skip)
             "max_new_tokens": {"sent_dev": 256, "wmt26_dev": 3072},
             "batch_size": 32,
             # save_best: "sent_dev.chrf" keeps the weights of the best evaluation (higher = better)
             # in runs/{run_name}/best/ as a run of its own (checkpoint, summary.json, resolved config).
             "save_best": None},
    # Steps at which a copy of the model is saved as the run "{run_name}_step{N}" (checkpoint,
    # summary.json with the budget so far, resolved config), so later runs can start from it.
    # Each step should be a multiple of eval.every_steps, so the snapshot has dev results.
    "snapshot_steps": [],
    "save_checkpoint": True,
    "archive_rollouts": True,
}

ALGO_PRESETS = {  # applied only to keys the run's YAML does not set itself
    "grpo": {},
    "dapo": {"rl": {"clip_high": 0.28, "dynamic_sampling": True}},
    "sft": {},
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _read(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        d = yaml.safe_load(f) or {}
    base = d.pop("base", None)
    if base:
        bpath = Path(base) if Path(base).is_absolute() else REPO_ROOT / base
        d = _merge(_read(bpath), d)
    return d


def _floats(d: dict) -> None:
    """YAML reads 0.8e9 / 1e-5 (no dot or sign) as strings; convert numeric-looking strings."""
    for k, v in d.items():
        if isinstance(v, dict):
            _floats(v)
        elif isinstance(v, str):
            try:
                d[k] = float(v)
            except ValueError:
                pass


def resolve(user: dict) -> dict:
    algo = user.get("algo", DEFAULTS["algo"])
    if algo not in ALGO_PRESETS:
        raise ValueError(f"algo must be one of {sorted(ALGO_PRESETS)}, got {algo!r}")
    cfg = _merge(_merge(DEFAULTS, ALGO_PRESETS[algo]), user)
    _floats(cfg)
    if not cfg["run_name"]:
        raise ValueError("run_name is required")
    rl = cfg["rl"]
    if rl["prefix"]["K"] is None:
        rl["prefix"]["K"] = rl["G"]
    if not 1 <= rl["prefix"]["K"] <= rl["G"]:
        raise ValueError("rl.prefix.K must be in [1, G]")
    if rl["mask"]["regime"] not in ("full", "translation", "subset"):
        raise ValueError("rl.mask.regime must be full / translation / subset")
    p = rl["prefix"]
    if abs(p["p_keep"] + p["p_drop"] + p["p_mask"] - 1.0) > 1e-6:
        raise ValueError("rl.prefix p_keep + p_drop + p_mask must be 1")
    return cfg


def load_train_config(path: str, env_name: str | None = None, overrides: dict | None = None,
                      rename: tuple[str, str] | None = None) -> tuple[dict, EnvConfig, dict]:
    """Returns (train config dict, EnvConfig, languages dict).

    `overrides` is merged over the file (a suite uses it to run the same configs with
    another model); `rename` = (old, new) replaces that prefix in run_name, init_from and
    budget.match_budget_of, so the variant gets its own run directories.
    """
    user = _read(Path(path))
    if rename:
        swap = lambda v: rename[1] + v[len(rename[0]):] if isinstance(v, str) and v.startswith(rename[0]) else v  # noqa: E731
        user["run_name"] = swap(user.get("run_name"))
        user["init_from"] = swap(user.get("init_from"))
        if user.get("budget", {}).get("match_budget_of"):
            user["budget"]["match_budget_of"] = swap(user["budget"]["match_budget_of"])
    user = _merge(user, overrides or {})        # after the rename: names in `overrides` are literal
    cfg = resolve(user)
    env = load_env(resolve_env_name(env_name))
    with open(REPO_ROOT / "configs" / "languages.yaml", encoding="utf-8") as f:
        languages = yaml.safe_load(f)
    return cfg, env, languages


def lang_cfg(languages: dict, direction: str) -> dict:
    tgt = direction.split("-", 1)[1]
    return {"code": tgt, **languages[tgt]}


def checkpoint_path(env: EnvConfig, init_from: str | None) -> str | None:
    """A run name resolves to runs/{name}/checkpoint; anything else is used as given."""
    if not init_from:
        return None
    cand = env.path("runs_dir") / init_from / "checkpoint"
    return str(cand) if cand.exists() else init_from
