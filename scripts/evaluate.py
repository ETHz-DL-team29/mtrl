"""Final evaluation of a trained run (or an untuned model) on a WMT26 split.

    python scripts/evaluate.py --run exp1/grpo_full                 # runs/exp1/grpo_full/checkpoint
    python scripts/evaluate.py --model Qwen/Qwen3.5-0.8B --name zeroshot/qwen0.8b

Run it with the scoring env active; like scripts/run.py it starts each step with the
right interpreter. Steps:
  1. greedy decoding with the run's own reasoning budget (generation env) ->
     runs/{name}/eval_{split}/rollouts.jsonl, in the Rollout format of the zero-shot stage;
  2. scripts/score.py on those rollouts (scoring env): gate, MetricX-QE, CometKiwi22 and,
     where references exist, chrF++, COMET-22 and reference-based MetricX ->
     runs/{name}/eval_{split}/scores.jsonl.
The default split is wmt26_heldout (the WMT26 documents not used for development).

--samples N draws N sampled translations per segment instead of one greedy one (thinking off
only; outputs in eval_{split}_bo{N}/, sample_idx 0..N-1). scripts/analysis/best_of_n.py then
picks the sample with the highest reward (MetricX-QE behind the gate) for best-of-N reranking.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

import yaml

from mtrl.common.config import load_env, resolve_env_name
from mtrl.train.config import DEFAULTS, lang_cfg

METRICS = ["metricx24_qe", "cometkiwi22", "chrf", "comet22", "metricx24_ref"]


def generate(args, env, spec, out_dir):
    """Runs inside the generation env (called through --_generate)."""
    from mtrl.common.env_setup import setup_env

    setup_env(env)
    from mtrl.common.jsonl_io import append_jsonl, done_keys
    from mtrl.common.records import KEY_FIELDS, Rollout
    from mtrl.data.segment_loader import load_segments
    from mtrl.train.policy import load_policy
    from mtrl.train.rollout import translate_greedy

    with open(Path(__file__).resolve().parents[1] / "configs" / "languages.yaml", encoding="utf-8") as f:
        languages = yaml.safe_load(f)
    ro_path = out_dir / "rollouts.jsonl"
    done = done_keys(ro_path, KEY_FIELDS)
    thinking = spec["reasoning_budget"] > 0
    model = tok = None
    for d in spec["directions"]:
        segs = load_segments(d, args.split, None, 0, data_dir=env.path("data_dir"))[:args.limit]
        first = 0 if args.samples else -1
        segs = [s for s in segs if (s.seg_id, first, spec["name"], thinking) not in done]
        print(f"[evaluate] {spec['name']} {d}: {len(segs)} segments to translate", flush=True)
        if not segs:
            continue
        if model is None:
            model, tok = load_policy(spec["weights"])
        for c in range(0, len(segs), 32):
            chunk = segs[c:c + 32]
            if args.samples:
                append_jsonl(ro_path, sample_n(model, tok, chunk, lang_cfg(languages, d), spec, args))
                continue
            if args.line_split:
                outs = translate_by_line(model, tok, chunk, lang_cfg(languages, d), spec, args, translate_greedy)
            else:
                outs = translate_greedy(model, tok, chunk, [lang_cfg(languages, d)] * len(chunk),
                                        template=spec["prompt_template"], reasoning_budget=spec["reasoning_budget"],
                                        max_new_tokens=args.max_new_tokens, batch_size=args.batch_size)
            append_jsonl(ro_path, [Rollout(
                seg_id=o.seg.seg_id, sample_idx=-1, model=spec["name"], thinking=thinking, temperature=0.0,
                raw_output=o.reasoning + ("</think>" if thinking else "") + o.translation,
                reasoning=o.reasoning, translation=o.translation, n_prompt_tokens=len(o.prompt_ids),
                n_reasoning_tokens=max(len(o.reason_ids) - 1, 0), n_translation_tokens=len(o.trans_ids),
                finish_reason="stop" if o.finished else "length", parse_ok=o.parse_ok).to_dict() for o in outs])


def sample_n(model, tok, segs, lang, spec, args):
    """args.samples sampled translations per segment (thinking off), as Rollout dicts."""
    from mtrl.common.records import Rollout
    from mtrl.train.policy import decode_translation, encode_prompt, generate

    prompts = [encode_prompt(tok, s, lang, spec["prompt_template"], False) for s in segs]
    ctx = [p for p in prompts for _ in range(args.samples)]
    outs = generate(model, tok, ctx, max_new_tokens=args.max_new_tokens, sample=True, temperature=args.temperature,
                    top_p=1.0, stop_ids=(tok.eos_token_id,), batch_size=args.batch_size)
    recs = []
    for k, (trans, finished) in enumerate(outs):
        seg, i = segs[k // args.samples], k % args.samples
        text, ok = decode_translation(tok, trans)
        recs.append(Rollout(
            seg_id=seg.seg_id, sample_idx=i, model=spec["name"], thinking=False, temperature=args.temperature,
            raw_output=text, reasoning="", translation=text, n_prompt_tokens=len(prompts[k // args.samples]),
            n_reasoning_tokens=0, n_translation_tokens=len(trans), finish_reason="stop" if finished else "length",
            parse_ok=ok).to_dict())
    return recs


def translate_by_line(model, tok, docs, lang, spec, args, translate_greedy):
    """Sentence-level decoding of documents: translate every non-empty line on its own (the
    granularity the models were trained on), then rejoin the lines with the original line
    breaks. Returns one TrainRollout-like record per document for scoring at document level."""
    from types import SimpleNamespace

    from mtrl.common.records import Segment

    lines, where = [], []
    for i, doc in enumerate(docs):
        for j, text in enumerate(doc.src.split("\n")):
            if text.strip():
                lines.append(Segment(seg_id=f"{doc.seg_id}#{j}", direction=doc.direction, src=text, ref=None))
                where.append((i, j))
    outs = translate_greedy(model, tok, lines, [lang] * len(lines), template=spec["prompt_template"],
                            reasoning_budget=spec["reasoning_budget"], max_new_tokens=args.max_new_tokens,
                            batch_size=args.batch_size)
    parts = [[""] * len(doc.src.split("\n")) for doc in docs]
    agg = [SimpleNamespace(seg=doc, prompt_ids=[], reason_ids=[], trans_ids=[], reasoning="", finished=True,
                           parse_ok=True) for doc in docs]
    for (i, j), o in zip(where, outs):
        parts[i][j] = o.translation.replace("\n", " ").strip()
        a = agg[i]
        a.prompt_ids += o.prompt_ids
        a.reason_ids += o.reason_ids
        a.trans_ids += o.trans_ids
        a.reasoning += (o.reasoning + "\n") if o.reasoning else ""
        a.finished &= o.finished
        a.parse_ok &= o.parse_ok
    for a, p in zip(agg, parts):
        a.translation = "\n".join(p)
    return agg


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", help="trained run name (uses its checkpoint, directions, prompt, reasoning budget)")
    ap.add_argument("--model", help="HF model name or path, for an untuned system")
    ap.add_argument("--name", help="output name under runs/ (default: the run name)")
    ap.add_argument("--reasoning-budget", type=int, default=0, help="with --model: kappa (0 = thinking off)")
    ap.add_argument("--n-params", type=float, default=0.8e9, help="with --model: parameter count")
    ap.add_argument("--split", default="wmt26_heldout")
    ap.add_argument("--limit", type=int, help="first N segments per direction")
    ap.add_argument("--max-new-tokens", type=int, default=3072)
    ap.add_argument("--batch-size", type=int, default=48)
    ap.add_argument("--line-split", action="store_true",
                    help="translate documents line by line and rejoin them (outputs in eval_{split}_lines/)")
    ap.add_argument("--samples", type=int, help="N sampled translations per segment (best-of-N; thinking off)")
    ap.add_argument("--temperature", type=float, default=1.0, help="with --samples")
    ap.add_argument("--env")
    ap.add_argument("--_generate", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if bool(args.run) == bool(args.model):
        ap.error("give exactly one of --run and --model")
    env = load_env(resolve_env_name(args.env))
    runs_dir = env.path("runs_dir")

    if args.run:
        with open(runs_dir / args.run / "config.resolved.yaml", encoding="utf-8") as f:
            t = yaml.safe_load(f)["train"]
        spec = {"name": args.name or args.run, "weights": str(runs_dir / args.run / "checkpoint"),
                "directions": t["directions"], "prompt_template": t["prompt_template"],
                "reasoning_budget": 0 if t["algo"] == "sft" else int(t["rl"]["reasoning_budget"]),
                "n_params": t["model"]["n_params"]}
    else:
        if not args.name:
            ap.error("--model needs --name")
        spec = {"name": args.name, "weights": args.model, "directions": DEFAULTS["directions"],
                "prompt_template": DEFAULTS["prompt_template"], "reasoning_budget": args.reasoning_budget,
                "n_params": args.n_params}
    if args.samples and (args.line_split or spec["reasoning_budget"] > 0):
        ap.error("--samples works with sentence splits and thinking off only")
    tag = f"eval_{args.split}" + ("_lines" if args.line_split else "") + (f"_bo{args.samples}" if args.samples else "")
    out_dir = runs_dir / spec["name"] / tag
    out_dir.mkdir(parents=True, exist_ok=True)

    if args._generate:
        if args.samples:
            import torch
            torch.manual_seed(0)
        generate(args, env, spec, out_dir)
        return

    here = Path(__file__).resolve()
    gen_py = env.python_for("generate", default=sys.executable)
    score_py = env.python_for("score", default=sys.executable)
    passthrough = [a for a in sys.argv[1:] if a != "--_generate"]
    subprocess.run([gen_py, str(here), *passthrough, "--_generate"], check=True)

    # an ExpConfig for scripts/score.py: same record formats and metrics as the zero-shot stage
    exp = {"run_name": f"{spec['name']}/{tag}", "seed": 0, "directions": spec["directions"],
           "split": args.split, "n_per_direction": None, "limit": None,
           "models": [{"name": spec["name"], "n_params": spec["n_params"]}],
           "thinking": [spec["reasoning_budget"] > 0], "greedy": not args.samples,
           "sampling": ({"n": args.samples, "temperature": args.temperature, "top_p": 1.0} if args.samples
                        else {"n": 1, "temperature": 0.0, "top_p": 1.0}),
           "max_tokens": {"thinking_off": args.max_new_tokens, "thinking_on": args.max_new_tokens},
           "chunk_size": 50, "prompt_template": spec["prompt_template"], "metrics": METRICS,
           "scorer_params": {"metricx24_qe": 1.2e9, "metricx24_ref": 1.2e9, "cometkiwi22": 0.56e9, "comet22": 0.56e9},
           "gate": {"copy_ratio_max": 0.8}, "analysis": {"low_variance_eps": 0.02}}
    cfg_path = out_dir / "eval_config.yaml"
    cfg_path.write_text(yaml.safe_dump(exp, sort_keys=False, allow_unicode=True), encoding="utf-8")
    subprocess.run([score_py, str(here.parent / "score.py"), "--config", str(cfg_path), "--env", env.name], check=True)
    print(json.dumps({"scores": str(out_dir / "scores.jsonl")}))


if __name__ == "__main__":
    main()
