"""Morning summary for 2026-12-04: ntrex_dev means of every val-best evaluation of the night, plus
paired bootstrap (1000 resamples, 95 %) against SFT s11576 and against GRPO from SFT seed 0.
Run from ~/mtrl on the server (or locally after syncing runs/*/eval/ntrex_dev/scores.jsonl)."""
import json
import random
import re
from pathlib import Path

REFS = ["exp1_sft_s11576", "rlfix_lr5e-6_v2_s799"]          # SFT start, GRPO from SFT seed 0
PREFIXES = ("v1_", "exp2_")


def load(name):
    return {x["seg_id"]: x for x in map(json.loads, open(f"runs/{name}/eval/ntrex_dev/scores.jsonl"))}


def mean(v):
    return sum(v) / len(v)


def paired(a, b, key, scale):
    ids = [i for i in a if i in b and a[i]["metrics"].get(key) is not None and b[i]["metrics"].get(key) is not None]
    d = [a[i]["metrics"][key] - b[i]["metrics"][key] for i in ids]
    rng = random.Random(0)
    bs = sorted(mean(rng.choices(d, k=len(d))) for _ in range(1000))
    return f"{scale * mean(d):+.2f} [{scale * bs[25]:+.2f}, {scale * bs[975]:+.2f}]"


names = REFS + sorted(p.parent.parent.parent.name for p in Path("runs").glob("*/eval/ntrex_dev/scores.jsonl")
                      if p.parent.parent.parent.name.startswith(PREFIXES)
                      and re.search(r"_s\d+$", p.parent.parent.parent.name))
data = {n: load(n) for n in names}
print("| System | COMET-22 | COMETKiwi22 | MetricX-ref | chrF++ | Gate | vs SFT: COMET-22 | vs GRPO s0: COMET-22 |")
print("|---|---|---|---|---|---|---|---|")
for n, S in data.items():
    m = lambda k: mean([x["metrics"][k] for x in S.values() if x["metrics"].get(k) is not None])   # noqa: E731
    row = [f"{m('comet22'):.4f}", f"{m('cometkiwi22'):.4f}", f"{m('metricx24_ref'):.2f}", f"{m('chrf'):.2f}",
           f"{mean([x['gate_ok'] for x in S.values()]):.3f}"]
    row += [paired(S, data[r], "comet22", 100) if n != r else "–" for r in REFS]
    print(f"| `{n}` | " + " | ".join(row) + " |")
