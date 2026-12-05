"""FLOPs accounting from token counts (pure functions; no torch).

Approximations: forward ~ 2*N*tokens, training step ~ 6*N*tokens.
Prompt tokens are counted once per rollout (no credit for vLLM prefix caching),
i.e. an upper bound on generation cost.
"""
from __future__ import annotations

from typing import Iterable


def forward_flops(n_tokens: int, n_params: float) -> float:
    return 2.0 * n_params * n_tokens


def train_flops(n_tokens: int, n_params: float) -> float:
    return 6.0 * n_params * n_tokens


def _get(r, k):
    return r[k] if isinstance(r, dict) else getattr(r, k)


def rollout_cost(rollouts: Iterable, n_params: float) -> dict:
    """Rollouts may be Rollout objects or dicts. Returns token totals and forward FLOPs per part."""
    tok = {"prompt": 0, "reasoning": 0, "translation": 0}
    for r in rollouts:
        tok["prompt"] += _get(r, "n_prompt_tokens")
        tok["reasoning"] += _get(r, "n_reasoning_tokens")
        tok["translation"] += _get(r, "n_translation_tokens")
    out = {f"{k}_tokens": v for k, v in tok.items()}
    out.update({f"{k}_flops": forward_flops(v, n_params) for k, v in tok.items()})
    out["total_flops"] = sum(out[f"{k}_flops"] for k in tok)
    return out


def scoring_cost(n_inputs: int, avg_tokens: float, n_params_scorer: float) -> float:
    return forward_flops(n_inputs * avg_tokens, n_params_scorer)


class BudgetLedger:
    """Cumulative compute of a training run, split as in the proposal:

      B_test = forward-only compute for rollouts (context + generated tokens, 2N each)
               and reward scoring (2 * N_scorer per scorer input token);
      B_back = parameter-update compute: 6N per token in a pass with gradient, 2N per
               token encoded without gradient inside the update (no-grad prefix, old log-probs).

    Token counts are what the trainer actually executed. `start` carries the totals of
    the run this one was initialised from, so B is cumulative from the pretrained model.
    Evaluation compute is never added.
    """

    KEYS = ("gen_context_tokens", "gen_new_tokens", "score_tokens", "back_grad_tokens",
            "back_nograd_tokens", "b_test_gen", "b_test_score", "b_back")

    def __init__(self, n_params: float, scorer_n_params: float, start: dict | None = None):
        self.n, self.ns = float(n_params), float(scorer_n_params)
        self.t = {k: float((start or {}).get(k, 0.0)) for k in self.KEYS}

    def add_gen(self, context_tokens: int, new_tokens: int) -> None:
        self.t["gen_context_tokens"] += context_tokens
        self.t["gen_new_tokens"] += new_tokens
        self.t["b_test_gen"] += forward_flops(context_tokens + new_tokens, self.n)

    def add_score(self, scorer_tokens: int) -> None:
        self.t["score_tokens"] += scorer_tokens
        self.t["b_test_score"] += forward_flops(scorer_tokens, self.ns)

    def add_back(self, grad_tokens: int, nograd_tokens: int = 0) -> None:
        self.t["back_grad_tokens"] += grad_tokens
        self.t["back_nograd_tokens"] += nograd_tokens
        self.t["b_back"] += train_flops(grad_tokens, self.n) + forward_flops(nograd_tokens, self.n)

    @property
    def b_test(self) -> float:
        return self.t["b_test_gen"] + self.t["b_test_score"]

    @property
    def b_back(self) -> float:
        return self.t["b_back"]

    @property
    def total(self) -> float:
        return self.b_test + self.b_back

    def snapshot(self) -> dict:
        return {**self.t, "b_test": self.b_test, "total_flops": self.total}
