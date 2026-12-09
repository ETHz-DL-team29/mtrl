"""WMT26 per-direction means: participants (runs/wmt26_systems/*/eval/wmt26_test) and ours (eval/wmt26_test_sent)."""
import json, sys
from collections import defaultdict
from pathlib import Path
OURS = {"base": ["exp1_base"], "SFT s11576": ["exp1_sft_s11576"], "SFT +29 PF": ["v1_sft_cont_s14399"],
        "GRPO (3 seeds)": ["rlfix_lr5e-6_v2_s799", "v1_grpo_from_sft_seed1_s599", "v1_grpo_from_sft_seed2_s899"],
        "C (3 seeds)": ["exp2_downsample4_s899", "exp2_downsample4_seed1_s899", "exp2_downsample4_seed2_s599"]}
M = ["comet22", "cometkiwi22", "metricx24_qe", "metricx24_ref", "chrf"]
def load(p):
    d = defaultdict(lambda: defaultdict(list))
    for r in map(json.loads, open(p)):
        for m in M:
            d[r["seg_id"].split("/")[0]][m].append(r["metrics"][m])
    return d
rows = {}
for p in sorted(Path("runs/wmt26_systems").glob("*/eval/wmt26_test/scores.jsonl")):
    rows[p.parts[2]] = [load(p)]
for k, names in OURS.items():
    rows["*" + k] = [load(f"runs/{n}/eval/wmt26_test_sent/scores.jsonl") for n in names]
out = {}
for k, ds in rows.items():
    out[k] = {dr: {m: sum(sum(d[dr][m]) / len(d[dr][m]) for d in ds) / len(ds) for m in M} for dr in ds[0]}
json.dump(out, sys.stdout)
