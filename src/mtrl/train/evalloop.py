"""Dev evaluation during training: greedy decoding, then gate + metrics per direction.

Decoding uses the run's own reasoning budget, so P is the performance of the
configuration (algorithm, kappa) as defined in the proposal. Metrics per direction:
reward (gate x MetricX-QE), gate pass rate, MetricX-QE, and where references exist
chrF++ and reference-based MetricX (the V_ref diagnostic; never used for training).
"avg" is the macro average over directions that have the value. Evaluation compute is
not booked on the budget ledger.
"""
from __future__ import annotations

from collections import defaultdict

from mtrl.common.records import Segment
from mtrl.train.reward_client import RewardClient
from mtrl.train.rollout import TrainRollout, translate_greedy

EVAL_METRICS = ("metricx24_qe", "metricx24_ref", "chrf")


def score_outputs(client: RewardClient, outs: list[TrainRollout]) -> dict:
    return client.score([{"src": o.seg.src, "hyp": o.translation, "parse_ok": o.parse_ok,
                          "direction": o.seg.direction, "ref": o.seg.ref} for o in outs],
                        metrics=EVAL_METRICS, all_valid=True)


def summarise(outs: list[TrainRollout], res: dict) -> dict:
    """{direction: {metric: mean}, "avg": {...}} for one evaluation set."""
    by_dir = defaultdict(lambda: defaultdict(list))
    for i, o in enumerate(outs):
        d = by_dir[o.seg.direction]
        d["reward"].append(res["reward"][i])
        d["gate_pass"].append(float(res["gate_ok"][i]))
        d["truncated"].append(float(not o.finished))
        d["reasoning_tokens"].append(float(max(len(o.reason_ids) - 1, 0)))
        for m in EVAL_METRICS:
            if res["metrics"][m][i] is not None:
                d[m].append(res["metrics"][m][i])
    table = {d: {k: sum(v) / len(v) for k, v in vals.items()} | {"n": len(vals["reward"])}
             for d, vals in sorted(by_dir.items())}
    keys = {k for row in table.values() for k in row if k != "n"}
    table["avg"] = {k: sum(row[k] for row in table.values() if k in row) /
                    sum(k in row for row in table.values()) for k in sorted(keys)}
    return table


def evaluate(model, tok, sets: dict[str, list[Segment]], langs: dict[str, dict], *, template: str,
             reasoning_budget: int, max_new_tokens: dict, batch_size: int, client: RewardClient) -> dict:
    """sets: split name -> segments (all directions mixed). Returns {split: summary table}."""
    out = {}
    for split, segs in sets.items():
        if not segs:
            continue
        outs = translate_greedy(model, tok, segs, [langs[s.direction] for s in segs], template=template,
                                reasoning_budget=reasoning_budget, max_new_tokens=max_new_tokens[split],
                                batch_size=batch_size)
        out[split] = summarise(outs, score_outputs(client, outs))
    return out
