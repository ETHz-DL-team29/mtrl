"""Training config: configs/train/*.yaml + configs/env/{env}.yaml.

A training YAML may name a parent with `base: <file>` (resolved relative to its own
directory); dicts are merged recursively, the child wins. The env config is the same
one the zero-shot stages use; the two must not share top-level keys.

`method` selects the trainer: "rl" (group policy gradient, mtrl.train.rl) or "sft"
(mtrl.train.sft). Method-specific sections are validated here so a typo fails before
any model is loaded.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

from mtrl.common.config import (REPO_ROOT, EnvConfig, deep_merge,  # noqa: F401 (deep_merge re-exported)
                                lang_config, load_env, read_yaml_with_base, resolve_env_name, write_resolved)

METHODS = ("rl", "sft")
ADAPTER_TARGETS = ("all", "attn", "mlp")
REWARD_MODES = ("qe", "ref", "ref_chrf")   # ref, ref_chrf: results/ym reproduction and the #28 reward
                                           # ablation only; the proposal trains on QE (reference-based
                                           # MetricX is a diagnostic)
LOSS_AGG = ("token", "sequence", "constant")   # DAPO token mean / GRPO per-sequence mean / Dr. GRPO B*G*max_new_tokens
UPDATE_SELECTIONS = ("pods", "random")         # rollout down-sampling rule when update_rollouts < group
GATE_MODES = ("main", "ym_compat", "off")
INIT_BASE = "base"
BUDGET_ROOM = 32   # tokens after max_reasoning_tokens: forced closing (~20 tokens) + a translation

# Sections each method needs (beyond the common ones), with their required keys.
REQUIRED = {
    "rl": {"algorithm": ["group", "prompts_per_step", "ppo_epochs", "clip_low", "clip_high",
                         "zero_var_retries", "zero_var_eps", "normalize_std",
                         "ent_coef", "loss_agg", "kl_coef"],
           "rollout": ["temperature", "top_p", "rep_penalty", "max_new_tokens", "max_reasoning_tokens"],
           "reward": ["mode", "gate", "copy_ratio_max", "scorer_n_params"],
           "mask": ["name"]},
    "sft": {"sft": ["batch_size", "grad_accum", "max_len"]},
}


@dataclass
class TrainConfig:
    run_name: str
    method: str                 # rl | sft
    seed: int
    model: dict                 # {name, n_params}
    data: dict                  # {directions, train_split, val_split, train_limit, val_limit}
    thinking: bool
    prompt_template: str
    init: dict                  # {from: base | <run_name> | <adapter dir>}
    adapter: dict               # {r, alpha, dropout, targets: all|attn|mlp, layers: all | "0-23" | [0, 4]}
    optim: dict                 # {lr, betas, weight_decay, grad_clip}
    schedule: dict              # {steps, max_hours, ckpt_every, keep_ckpts, val_every, log_every}
    eval: dict                  # {split, limit, max_new_tokens, batch_size}
    algorithm: dict = field(default_factory=dict)   # rl
    rollout: dict = field(default_factory=dict)     # rl
    reward: dict = field(default_factory=dict)      # rl
    mask: dict = field(default_factory=dict)        # rl
    sft: dict = field(default_factory=dict)         # sft
    notes: str = ""


@dataclass
class TrainRunConfig:
    train: TrainConfig
    env: EnvConfig
    languages: dict
    source: str = ""            # path of the training YAML

    @property
    def run_dir(self) -> Path:
        return self.env.path("runs_dir") / self.train.run_name

    @property
    def ckpt_dir(self) -> Path:
        """env paths.ckpt_dir/{run_name} if set (e.g. scratch or Google Drive), else run_dir/ckpt."""
        if "ckpt_dir" in self.env.paths:
            return self.env.path("ckpt_dir") / self.train.run_name
        return self.run_dir / "ckpt"

    def lang(self, direction: str) -> dict:
        return lang_config(self.languages, direction)


def read_train_yaml(path) -> dict:
    return read_yaml_with_base(path)


def validate(cfg: TrainConfig) -> None:
    if cfg.method not in METHODS:
        raise ValueError(f"method must be one of {METHODS}, got {cfg.method!r}")
    if cfg.adapter.get("targets") not in ADAPTER_TARGETS:
        raise ValueError(f"adapter.targets must be one of {ADAPTER_TARGETS}")
    for section, keys in REQUIRED[cfg.method].items():
        missing = [k for k in keys if k not in getattr(cfg, section)]
        if missing:
            raise ValueError(f"{cfg.method}: {section} is missing {missing}")
    if cfg.method == "rl":
        if cfg.reward["mode"] not in REWARD_MODES:
            raise ValueError(f"reward.mode must be one of {REWARD_MODES}")
        if cfg.reward["gate"] not in GATE_MODES:
            raise ValueError(f"reward.gate must be one of {GATE_MODES}")
        if cfg.algorithm["loss_agg"] not in LOSS_AGG:
            raise ValueError(f"algorithm.loss_agg must be one of {LOSS_AGG}")
        if "micro_batch" in cfg.algorithm:
            raise ValueError("algorithm.micro_batch moved to the env config (train.micro_batch): it is a memory "
                             "knob and must not change the objective")
        if cfg.mask["name"] in ("translation", "translation_q") and not cfg.thinking:
            raise ValueError(f"mask {cfg.mask['name']!r} needs thinking: true (without reasoning every token "
                             f"is a translation token)")
        if cfg.algorithm["group"] < 2:
            raise ValueError("algorithm.group must be >= 2 (advantages are relative within a group)")
        if cfg.algorithm["prompts_per_step"] < 1:
            raise ValueError("algorithm.prompts_per_step must be >= 1")
        if cfg.algorithm["ppo_epochs"] < 1:
            raise ValueError("algorithm.ppo_epochs must be >= 1")
        if isinstance(cfg.algorithm["zero_var_eps"], bool) or cfg.algorithm["zero_var_eps"] < 0:
            raise ValueError("algorithm.zero_var_eps must be a non-negative number")
        k = cfg.algorithm["update_rollouts"]
        if k is not None and (isinstance(k, bool) or not isinstance(k, int) or k < 2 or k % 2
                              or k > cfg.algorithm["group"]):
            raise ValueError("algorithm.update_rollouts must be null or an even int in [2, group]")
        if cfg.algorithm["update_selection"] not in UPDATE_SELECTIONS:
            raise ValueError(f"algorithm.update_selection must be one of {UPDATE_SELECTIONS}")
        if not isinstance(cfg.algorithm["shared_prefix"], bool):
            raise ValueError("algorithm.shared_prefix must be a bool")
        diff = cfg.algorithm.get("differentiable_prefix", False)
        if not isinstance(diff, bool) or (diff and (not cfg.algorithm["shared_prefix"]
                                                   or cfg.adapter["dropout"]
                                                   or cfg.model["name"] != "Qwen/Qwen3.5-2B")):
            raise ValueError("differentiable_prefix requires shared_prefix and dropout-free Qwen3.5-2B")
        tree = cfg.algorithm.get("translation_prefix", False)
        if not isinstance(tree, bool):
            raise ValueError("algorithm.translation_prefix must be a bool")
        if tree and (cfg.algorithm["shared_prefix"] or cfg.thinking):
            raise ValueError("translation_prefix requires shared_prefix: false and thinking: false")
        reuse = cfg.algorithm.get("reuse_first_epoch_logprobs", False)
        if not isinstance(reuse, bool):
            raise ValueError("algorithm.reuse_first_epoch_logprobs must be a bool")
        if reuse:
            from mtrl.train.masks import NEEDS_ENTROPY

            if tree or cfg.mask["name"] in NEEDS_ENTROPY or cfg.adapter["dropout"] or cfg.algorithm["ppo_epochs"] < 2:
                raise ValueError("reuse_first_epoch_logprobs requires multiple epochs, zero adapter dropout, "
                                 "no entropy mask and translation_prefix disabled")
        if not isinstance(cfg.algorithm["normalize_std"], bool):
            raise ValueError("algorithm.normalize_std must be a bool")
    missing = [k for k in ("max_reasoning_tokens", "sampling") if k not in cfg.eval]
    if missing:
        raise ValueError(f"eval is missing {missing}")
    sampling = cfg.eval["sampling"]
    if sampling is not None and (set(sampling) != {"temperature", "top_p", "top_k"} or sampling["temperature"] <= 0):
        raise ValueError(f"eval.sampling must be null or {{temperature > 0, top_p, top_k}}, got {sampling!r}")
    for name, sec in ([("rollout", cfg.rollout)] if cfg.method == "rl" else []) + [("eval", cfg.eval)]:
        budget = sec["max_reasoning_tokens"]
        if budget is not None:
            if not cfg.thinking:
                raise ValueError(f"{name}.max_reasoning_tokens requires thinking: true")
            if isinstance(budget, bool) or not isinstance(budget, int) or budget < 1:
                raise ValueError(f"{name}.max_reasoning_tokens must be a positive int, got {budget!r}")
            if budget + BUDGET_ROOM > sec["max_new_tokens"]:
                raise ValueError(
                    f"{name}.max_reasoning_tokens ({budget}) must be <= {name}.max_new_tokens - {BUDGET_ROOM} "
                    f"({sec['max_new_tokens'] - BUDGET_ROOM}) to leave room for the forced closing and a translation"
                )
    if not cfg.data.get("directions"):
        raise ValueError("data.directions is empty")


def _numeric(d: dict, keys) -> None:
    for k in keys:   # YAML reads 2e-5 as a string
        if k in d and isinstance(d[k], str):
            d[k] = float(d[k])


def load_train_config(path, env_name: str | None = None) -> TrainRunConfig:
    env_name = resolve_env_name(env_name)
    d = read_train_yaml(path)
    env = load_env(env_name)
    clash = set(d) & set(asdict(env))
    if clash:
        raise ValueError(f"keys defined in both training and env config: {sorted(clash)}")
    d["model"]["n_params"] = float(d["model"]["n_params"])
    _numeric(d.get("optim", {}), ["lr", "weight_decay", "grad_clip"])
    _numeric(d.get("algorithm", {}), ["zero_var_eps"])
    cfg = TrainConfig(**d)
    validate(cfg)
    with open(REPO_ROOT / "configs" / "languages.yaml", encoding="utf-8") as f:
        languages = yaml.safe_load(f)
    run = TrainRunConfig(train=cfg, env=env, languages=languages, source=str(path))
    for direction in cfg.data["directions"]:
        run.lang(direction)   # fail early on unknown languages
    return run


def save_resolved(run: TrainRunConfig) -> Path:
    return write_resolved(run.run_dir, {"train": asdict(run.train), "env": asdict(run.env), "source": run.source})
