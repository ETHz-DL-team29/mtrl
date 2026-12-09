"""CSV files for the 2026-12-09 results report. Run from the mtrl repo root with PYTHONPATH=src:
    python <this> <out_dir>
Reads runs/ (synced from the server) and data/processed/. Paired bootstrap as scripts/summarize_evals.py."""
import csv, json, sys
from pathlib import Path
sys.path.insert(0, "scripts")
from summarize_evals import load_run
from mtrl.analysis.paired import make_system, mean_metric, paired_bootstrap

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
GRPO = ["rlfix_lr5e-6_v2", "v1_grpo_from_sft_seed1", "v1_grpo_from_sft_seed2"]
C = ["exp2_downsample4", "exp2_downsample4_seed1", "exp2_downsample4_seed2"]
AC = ["exp2_ppo1_downsample4", "exp2_ppo1_downsample4_seed1", "exp2_ppo1_downsample4_seed2"]
B = ["exp2_shared_prefix", "exp2_shared_prefix_seed1", "exp2_shared_prefix_seed2"]
SYS = {  # key: (label, eval runs)
    "base": ("原始模型", ["exp1_base"]),
    "sft": ("SFT（起点）", ["exp1_sft_s11576"]),
    "sft10": ("SFT 多训 10 PF", ["v1_sft_cont_s12599"]),
    "sft29": ("SFT 多训 29 PF", ["v1_sft_cont_s14399"]),
    "grpo": ("GRPO", ["rlfix_lr5e-6_v2_s799", "v1_grpo_from_sft_seed1_s599", "v1_grpo_from_sft_seed2_s899"]),
    "c": ("C：只更新一半样本", ["exp2_downsample4_s899", "exp2_downsample4_seed1_s899", "exp2_downsample4_seed2_s599"]),
    "ac": ("A+C：再减为一轮更新", ["exp2_ppo1_downsample4_s699", "exp2_ppo1_downsample4_seed1_s399", "exp2_ppo1_downsample4_seed2_s999"]),
    "b": ("B：题目只算一次", ["exp2_shared_prefix_s999", "exp2_shared_prefix_seed1_s899", "exp2_shared_prefix_seed2_s699"]),
    "ref": ("奖励=参考译文 MetricX", ["reward_ref_s999"]),
    "refchrf": ("奖励=参考 MetricX + chrF++", ["reward_ref_chrf_s399"]),
    "grpo0": ("奖励=QE（基线，seed 0）", ["rlfix_lr5e-6_v2_s799"]),
}

def refs_for(split):
    out = {}
    for d in ["en-be", "en-cs", "en-hy", "en-is", "en-kk"]:
        for line in open(f"data/processed/{d}/{split.removesuffix('_sent')}.jsonl"):
            s = json.loads(line); out[s["seg_id"]] = s["ref"]
    return out

def systems(split, keys):
    refs = refs_for(split)
    return {k: make_system(k, [load_run(r, split) for r in SYS[k][1]], refs) for k in keys}

def cum(run):
    per = {r["step"]: r for r in map(json.loads, open(f"runs/{run}/train_log.jsonl"))}
    pf, h, out = 0.0, 0.0, {}
    for s in sorted(per):
        pf += (per[s].get("B_back_flops", 0) + per[s].get("B_test_flops", 0)) / 1e15
        h += per[s].get("sec", 0) / 3600
        out[s] = (pf, h)
    return out

def write(name, rows):
    with open(OUT / name, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def mean(s, m):
    ids = sorted(s.bleu_stats[0] if m == "bleu" else s.values[m])
    return mean_metric(s, m, ids)

# 1. ntrex_dev systems
nt = systems("ntrex_dev", ["sft", "sft10", "sft29", "grpo", "c", "ac", "b", "ref", "refchrf", "grpo0"])
sft_cum = cum("v1_sft_cont")
def runcost(runs):
    v = [list(cum(r).values())[-1] for r in runs]
    return sum(x[0] for x in v) / len(v), sum(x[1] for x in v) / len(v)
cost = {"sft": (0.0, 0.0), "sft10": sft_cum[12599], "sft29": sft_cum[14399], "grpo": runcost(GRPO), "c": runcost(C),
        "ac": runcost(AC), "b": runcost(B), "ref": runcost(["reward_ref"]), "refchrf": runcost(["reward_ref_chrf"]),
        "grpo0": runcost(["rlfix_lr5e-6_v2"])}
write("ntrex_systems.csv", [{"key": k, "system": SYS[k][0], "seeds": len(SYS[k][1]),
      "comet22": round(mean(s, "comet22"), 4), "chrf": round(mean(s, "chrf"), 2), "bleu": round(mean(s, "bleu"), 2),
      "compute_pf": round(cost[k][0], 1), "train_hours": round(cost[k][1], 2)} for k, s in nt.items()])

# 2. paired differences
def diff(sysd, a, b, m, section, split):
    d, lo, hi = paired_bootstrap(sysd[a], sysd[b], m)
    k = 100 if m in ("comet22", "cometkiwi22") else 1
    return {"section": section, "split": split, "a": a, "b": b, "label": f"{SYS[a][0]} − {SYS[b][0]}", "metric": m,
            "delta": round(k * d, 2), "lo": round(k * lo, 2), "hi": round(k * hi, 2)}
D = []
for a, b in [("sft29", "sft"), ("grpo", "sft29"), ("c", "sft29"), ("ac", "sft10")]:
    D.append(diff(nt, a, b, "comet22", "equal_compute", "ntrex_dev"))
for a in ["b", "c", "ac"]:
    D.append(diff(nt, a, "grpo", "comet22", "cheaper", "ntrex_dev"))
for a in ["ref", "refchrf"]:
    for m in ["comet22", "chrf", "bleu"]:
        D.append(diff(nt, a, "grpo0", m, "reward", "ntrex_dev"))
wm = systems("wmt26_test_sent", ["base", "sft", "sft29", "grpo", "c"])
for a in ["base", "sft29", "grpo", "c"]:
    D.append(diff(wm, a, "sft", "comet22", "wmt26_vs_sft", "wmt26"))
D.append(diff(wm, "grpo", "sft29", "comet22", "wmt26_pairs", "wmt26"))
D.append(diff(wm, "c", "grpo", "comet22", "wmt26_pairs", "wmt26"))
write("paired_differences.csv", D)

# 3. WMT26 systems
write("wmt26_systems.csv", [{"key": k, "system": SYS[k][0], "seeds": len(SYS[k][1]), "comet22": round(mean(s, "comet22"), 4),
      "cometkiwi22": round(mean(s, "cometkiwi22"), 4), "chrf": round(mean(s, "chrf"), 2), "bleu": round(mean(s, "bleu"), 2)}
      for k, s in wm.items()])

# 4. compute curve: every evaluated checkpoint
rows = [{"series": "SFT 多训", "run": "v1_sft_cont", "step": 11576, "compute_pf": 0.0,
         "comet22": round(mean(nt["sft"], "comet22"), 4)}]
for s, (pf, _) in sorted(sft_cum.items()):
    p = Path(f"runs/v1_sft_cont_s{s}/eval/ntrex_dev/scores.jsonl")
    if p.exists():
        v = [r["metrics"]["comet22"] for r in map(json.loads, open(p))]
        rows.append({"series": "SFT 多训", "run": "v1_sft_cont", "step": s, "compute_pf": round(pf, 2), "comet22": round(sum(v) / len(v), 4)})
for series, runs in [("GRPO", GRPO), ("C", C), ("A+C", AC), ("B", B)]:
    for r in runs:
        c = cum(r)
        for s in [199, 399, 599, 699, 799, 899, 999]:
            p = Path(f"runs/{r}_s{s}/eval/ntrex_dev/scores.jsonl")
            if p.exists():
                v = [x["metrics"]["comet22"] for x in map(json.loads, open(p))]
                rows.append({"series": series, "run": r, "step": s, "compute_pf": round(c[s][0], 2), "comet22": round(sum(v) / len(v), 4)})
write("compute_curve.csv", rows)

# 5. WMT26 leaderboard per direction
OURS = {"c": "我们：C", "grpo": "我们：GRPO", "sft": "我们：SFT", "base": "我们：原始模型"}
board = []
for d in ["en-hy", "en-kk", "en-be", "en-is", "en-cs"]:
    m = "cometkiwi22" if d in ("en-hy", "en-kk", "en-be") else "comet22"
    ent = []
    for p in sorted(Path("runs/wmt26_systems").glob("*/eval/wmt26_test/scores.jsonl")):
        v = [r["metrics"][m] for r in map(json.loads, open(p)) if r["seg_id"].startswith(d + "/")]
        if v:
            ent.append((sum(v) / len(v), p.parts[2].replace("_", " "), 0))
    for k, lab in OURS.items():
        vals = []
        for r in SYS[k][1]:
            v = [x["metrics"][m] for x in map(json.loads, open(f"runs/{r}/eval/wmt26_test_sent/scores.jsonl")) if x["seg_id"].startswith(d + "/")]
            vals.append(sum(v) / len(v))
        ent.append((sum(vals) / len(vals), lab, 1))
    part = [e for e in ent if not e[2]]
    for s, name, ours in sorted(ent, reverse=True):   # rank among the participants of this direction plus this one system
        board.append({"direction": d, "metric": m, "rank": 1 + sum(p[0] > s for p in part), "n": len(part) + ours,
                      "system": name, "ours": ours, "score": round(s, 4)})
write("wmt26_leaderboard.csv", board)

# 6. ParIce (en-is only)
pr = []
for lab, run in [("ParIce R（只用 en-is 数据，2500 步）", "parice_R_s2499"), ("SFT（5 个方向一起训）", "exp1_sft_s11576"), ("原始模型", "exp1_base")]:
    v = [r for r in map(json.loads, open(f"runs/{run}/eval/ntrex_dev/scores.jsonl")) if r["seg_id"].startswith("en-is/")]
    pr.append({"system": lab, "comet22": round(sum(r["metrics"]["comet22"] for r in v) / len(v), 4),
               "chrf": round(sum(r["metrics"]["chrf"] for r in v) / len(v), 2)})
write("parice_en_is.csv", pr)
print("ok", OUT)
