"""Compute-quality report over training runs (scoring env; CPU only).

    python scripts/report.py configs/suites/main.yaml [--metric sent_dev.avg.chrf] [--out NAME]

Reads curve.jsonl / summary.json / train_log.jsonl of every run in the suite and writes
to runs/reports/{out}/:
  frontier.csv / frontier.md   per run: final P, B_test, B_back, B, GPU hours, peak memory,
                               Delta P against SFT at equal budget, eta against the anchor
  frontier.png                 P against cumulative B for all runs (the frontier)
  heldout.csv / heldout.md     final-evaluation metrics per run and direction (if evaluated)
  failure_gain.md              which failures each run fixes or introduces relative to the
                               baseline system, on the held-out split (if evaluated)

Definitions (proposal, Section 2). Suite keys `anchor` (R0, the shared SFT warm-up) and
`sft_baseline` (R, the SFT continuation with the largest budget) name the reference runs:
  Delta P = P_run - P_SFT(B_run)        SFT curve linearly interpolated at the run's budget
  eta     = (P_run - P_R0) / (B_run - B_R0)        reported per 1e15 FLOPs
The metric is a path into a curve row's `dev` entry: {split}.{direction|avg}.{metric}.
For metrics where lower is better (metricx24_qe, metricx24_ref) the sign is flipped, so
that positive Delta P and eta always mean "better".
"""
import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

import yaml

from mtrl.common.config import REPO_ROOT, load_env, resolve_env_name
from mtrl.common.jsonl_io import read_jsonl
from mtrl.train.config import load_train_config

LOWER_IS_BETTER = ("metricx24_qe", "metricx24_ref")


def metric_value(dev: dict, path: str):
    cur = dev
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return -cur if path.endswith(LOWER_IS_BETTER) else cur


def curve(run_dir: Path, metric: str) -> list[tuple[float, float]]:
    pts = [(r["budget"]["total_flops"], metric_value(r["dev"], metric)) for r in read_jsonl(run_dir / "curve.jsonl")]
    return [(b, p) for b, p in pts if p is not None]


def interp(points: list[tuple[float, float]], b: float):
    """Linear interpolation; None outside the covered budget range."""
    points = sorted(points)
    if not points or b < points[0][0] - 1e-6 * abs(b) or b > points[-1][0] * (1 + 1e-6):
        return None
    for (b0, p0), (b1, p1) in zip(points, points[1:]):
        if b0 <= b <= b1:
            return p0 if b1 == b0 else p0 + (p1 - p0) * (b - b0) / (b1 - b0)
    return points[-1][1]


def ne_tokens(text: str) -> set[str]:
    """Numbers and capitalised non-initial words: a cheap proxy for named entities."""
    toks = re.findall(r"\b\d[\d.,]*\b|(?<![.!?]\s)(?<!^)\b[A-Z][a-zA-Z]{2,}\b", text)
    return {t.strip(".,") for t in toks}


def failure_flags(src: str, score: dict, rollout: dict, len_lo: float) -> dict:
    hyp = rollout["translation"]
    ents = ne_tokens(src)
    return {"source_copying": score["gate_reason"] == "copy_source",
            "off_target_language": score["gate_reason"] == "wrong_lang",
            "omission": bool(hyp.strip()) and len(hyp) / max(len(src), 1) < len_lo,
            "empty_or_unparsable": score["gate_reason"] in ("empty", "parse_fail"),
            "named_entity_or_number_lost": bool(ents) and sum(e in hyp for e in ents) / len(ents) < 0.5}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("suite")
    ap.add_argument("--metric", default="sent_dev.avg.chrf")
    ap.add_argument("--out", help="report name (default: suite file name)")
    ap.add_argument("--env")
    args = ap.parse_args()
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pandas as pd

    env = load_env(resolve_env_name(args.env))
    runs_dir = env.path("runs_dir")
    with open(args.suite, encoding="utf-8") as f:
        suite = yaml.safe_load(f)
    with open(REPO_ROOT / "configs" / "languages.yaml", encoding="utf-8") as f:
        languages = yaml.safe_load(f)
    out_dir = runs_dir / "reports" / (args.out or Path(args.suite).stem)
    out_dir.mkdir(parents=True, exist_ok=True)

    rename = tuple(suite["rename"]) if suite.get("rename") else None
    names = [load_train_config(str(REPO_ROOT / p), env.name, suite.get("overrides"), rename)[0]["run_name"]
             for p in suite.get("train", [])]
    done = [n for n in names if (runs_dir / n / "summary.json").exists()]
    missing = [n for n in names if n not in done]
    if missing:
        print(f"[report] not finished, left out: {missing}")
    summ = {n: json.loads((runs_dir / n / "summary.json").read_text()) for n in done}
    curves = {n: curve(runs_dir / n, args.metric) for n in done}
    anchor, sft_base = suite.get("anchor"), suite.get("sft_baseline")
    # the SFT reference curve: warm-up followed by its continuation
    sft_curve = sorted(set(curves.get(anchor, []) + curves.get(sft_base, [])))
    p0 = curves[anchor][-1] if anchor in curves and curves[anchor] else None

    rows = []
    for n in done:
        s, c = summ[n], curves[n]
        b = s["budget"]
        log = read_jsonl(runs_dir / n / "train_log.jsonl")
        own = {k: b[k] - s["budget_at_init"].get(k, 0.0) for k in ("b_test", "b_back", "total_flops")}
        row = {"run": n, "algo": s["algo"], "steps": s["steps"], "P": c[-1][1] if c else None,
               "B_total": b["total_flops"], "B_test_run": own["b_test"], "B_back_run": own["b_back"],
               "gpu_hours_run": s["gpu_hours"], "peak_mem_gb": max((r["peak_mem_gb"] for r in log), default=None),
               "update_s_per_step": sum(r.get("update_wall_s", 0) for r in log) / max(len(log), 1),
               "rollout_s_per_step": sum(r.get("rollout_wall_s", 0) for r in log) / max(len(log), 1),
               "zero_var_frac": sum(r.get("zero_var_frac", 0) for r in log) / max(len(log), 1) if s["algo"] != "sft" else None,
               "delta_P_vs_sft": None, "eta_per_1e15": None}
        if c and n not in (anchor, sft_base):
            ref = interp(sft_curve, b["total_flops"])
            if ref is not None:
                row["delta_P_vs_sft"] = c[-1][1] - ref
        if c and p0 and n != anchor and b["total_flops"] > p0[0]:
            row["eta_per_1e15"] = (c[-1][1] - p0[1]) / (b["total_flops"] - p0[0]) * 1e15
        rows.append(row)
    df = pd.DataFrame(rows)
    df.to_csv(out_dir / "frontier.csv", index=False)
    (out_dir / "frontier.md").write_text(
        f"Metric: `{args.metric}` (sign flipped if lower is better). Anchor R0: `{anchor}`. "
        f"SFT baseline R: `{sft_base}`.\n\n" + df.to_markdown(index=False, floatfmt=".4g") + "\n", encoding="utf-8")

    fig, ax = plt.subplots(figsize=(8, 5))
    for n in done:
        if curves[n]:
            xs, ys = zip(*curves[n])
            ax.plot(xs, ys, marker="o", ms=3, lw=1.2, label=n.split("/")[-1])
    ax.set_xlabel("cumulative compute B (FLOPs)")
    ax.set_ylabel(args.metric)
    ax.set_xscale("log")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, ncol=2)
    fig.tight_layout()
    fig.savefig(out_dir / "frontier.png", dpi=150)

    # ---- held-out results and failure-gain matrix (only for runs that were evaluated)
    fe = suite.get("final_eval") or {}
    split = fe.get("split", "wmt26_heldout")
    systems = list(fe.get("runs", [])) + [z["name"] for z in suite.get("zeroshot_eval", [])]
    scores, rolls = {}, {}
    for n in systems:
        d = runs_dir / n / f"eval_{split}"
        if (d / "scores.jsonl").exists():
            scores[n] = {r["seg_id"]: r for r in read_jsonl(d / "scores.jsonl")}
            rolls[n] = {r["seg_id"]: r for r in read_jsonl(d / "rollouts.jsonl")}
    if scores:
        hrows = []
        for n, sc in scores.items():
            agg = defaultdict(lambda: defaultdict(list))
            for sid, r in sc.items():
                d = sid.split("/", 1)[0]
                agg[d]["gate_pass"].append(float(r["gate_ok"]))
                if r["reward"] is not None:
                    agg[d]["reward"].append(r["reward"])
                for m, v in r["metrics"].items():
                    agg[d][m].append(v)
            for d, vals in sorted(agg.items()):
                hrows.append({"system": n, "direction": d, "n": len(vals["gate_pass"]),
                              **{k: sum(v) / len(v) for k, v in sorted(vals.items())}})
        hdf = pd.DataFrame(hrows)
        hdf.to_csv(out_dir / "heldout.csv", index=False)
        (out_dir / "heldout.md").write_text(hdf.to_markdown(index=False, floatfmt=".4g") + "\n", encoding="utf-8")

        base = suite.get("failure_baseline") or systems[0]
        if base in scores:
            segs = {}
            for d in {sid.split("/", 1)[0] for sid in scores[base]}:
                for s in read_jsonl(env.path("data_dir") / "processed" / d / f"{split}.jsonl"):
                    segs[s["seg_id"]] = s["src"]
            lines = [f"Failure-gain matrix on `{split}` against baseline `{base}`. Counts of segments: "
                     "`fixed` = failure in the baseline, not in the system; `introduced` = the reverse; "
                     "`both` = in both. Omission = output shorter than the gate's lower length ratio; "
                     "named entities are approximated by numbers and capitalised words copied from the source.\n",
                     "| system | failure | baseline | system | fixed | introduced | both |", "|---|---|---|---|---|---|---|"]
            for n in scores:
                if n == base:
                    continue
                cnt = defaultdict(lambda: [0, 0, 0, 0, 0])
                for sid in set(scores[base]) & set(scores[n]) & set(segs):
                    lo = languages[sid.split("/")[0].split("-")[1]]["len_ratio"][0]
                    fb = failure_flags(segs[sid], scores[base][sid], rolls[base][sid], lo)
                    fs = failure_flags(segs[sid], scores[n][sid], rolls[n][sid], lo)
                    for k in fb:
                        c = cnt[k]
                        c[0] += fb[k]; c[1] += fs[k]; c[2] += fb[k] and not fs[k]   # noqa: E702
                        c[3] += fs[k] and not fb[k]; c[4] += fb[k] and fs[k]        # noqa: E702
                lines += [f"| {n} | {k} | {c[0]} | {c[1]} | {c[2]} | {c[3]} | {c[4]} |" for k, c in cnt.items()]
            (out_dir / "failure_gain.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[report] {len(done)} runs, {len(scores)} evaluated systems -> {out_dir}")
    print(df.to_string(index=False, float_format=lambda v: f"{v:.4g}"))


if __name__ == "__main__":
    main()
