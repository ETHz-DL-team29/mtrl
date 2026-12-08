"""Reference point for the base model: a dedicated MT model on the same eval segments.

    python scripts/pilots/nllb_baseline.py                        # NLLB-200 distilled 600M, ntrex_dev, 200 per direction
    python scripts/score.py --config runs/nllb_600m/eval/ntrex_dev/score.yaml   # scoring env

Segments, directions and limit come from a training config (default exp1/sft.yaml, i.e. the
same 5 x 200 ntrex_dev segments as runs/exp1_base). Beam search (NLLB's usual decoding).
Writes runs/{name}/eval/{split}/rollouts.jsonl and a score.yaml for scripts/score.py, the
same layout eval_adapter.py uses, so per-segment results pair with exp1_base by seg_id.
"""
import argparse

import yaml

from mtrl.common.train_config import load_train_config


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="configs/train/exp1/sft.yaml")
    ap.add_argument("--env")
    ap.add_argument("--model", default="facebook/nllb-200-distilled-600M")
    ap.add_argument("--n-params", type=float, default=0.6e9)
    ap.add_argument("--name", default="nllb_600m")
    ap.add_argument("--split", default="ntrex_dev")
    ap.add_argument("--limit", type=int, help="per direction (default: the config's eval.limit)")
    ap.add_argument("--beams", type=int, default=4)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--max-new-tokens", type=int, default=256)
    args = ap.parse_args()
    run = load_train_config(args.config, args.env)

    from mtrl.common.env_setup import setup_env

    setup_env(run.env)
    import torch
    from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

    from mtrl.common.jsonl_io import write_jsonl
    from mtrl.common.records import Rollout
    from mtrl.train.common import load_split

    t = run.train
    segs = load_split(run, args.split, args.limit or t.eval["limit"])
    print(f"[nllb] {args.model}: {len(segs)} segments of {args.split}", flush=True)
    tok = AutoTokenizer.from_pretrained(args.model, src_lang="eng_Latn")
    model = AutoModelForSeq2SeqLM.from_pretrained(args.model, torch_dtype=torch.bfloat16).to("cuda").eval()
    rolls = []
    for d in t.data["directions"]:
        ds = [s for s in segs if s.direction == d]
        tgt = tok.convert_tokens_to_ids(run.lang(d)["wmt26"])
        for b in range(0, len(ds), args.batch_size):
            bs = ds[b:b + args.batch_size]
            enc = tok([s.src for s in bs], return_tensors="pt", padding=True).to("cuda")
            with torch.inference_mode():
                out = model.generate(**enc, forced_bos_token_id=tgt, num_beams=args.beams,
                                     max_new_tokens=args.max_new_tokens)
            texts = tok.batch_decode(out, skip_special_tokens=True)
            for s, ids, text, n_prompt in zip(bs, out, texts, enc.attention_mask.sum(1).tolist()):
                n = int((ids != tok.pad_token_id).sum()) - 1   # minus the decoder start token
                rolls.append(Rollout(seg_id=s.seg_id, sample_idx=-1, model=args.model, thinking=False,
                                     temperature=0.0, raw_output=text, reasoning="", translation=text,
                                     n_prompt_tokens=n_prompt, n_reasoning_tokens=0, n_translation_tokens=n,
                                     finish_reason="length" if n >= args.max_new_tokens else "stop",
                                     parse_ok=True))
        print(f"[nllb] {d}: {len(ds)} done", flush=True)

    run_name = f"{args.name}/eval/{args.split}"
    out_dir = run.env.path("runs_dir") / run_name
    out_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(out_dir / "rollouts.jsonl", [r.to_dict() for r in rolls])
    cfg = {"run_name": run_name, "seed": t.seed, "directions": t.data["directions"], "split": args.split,
           "n_per_direction": None, "limit": None, "models": [{"name": args.model, "n_params": args.n_params}],
           "thinking": [False], "greedy": True, "sampling": {"n": 0, "temperature": 0.0, "top_p": 1.0},
           "max_tokens": {"thinking_off": args.max_new_tokens, "thinking_on": args.max_new_tokens},
           "chunk_size": 50, "prompt_template": "{src}",
           "metrics": ["metricx24_qe", "metricx24_ref", "cometkiwi22", "comet22", "chrf", "bleu"],
           "scorer_params": {"metricx24_qe": 1.2e9, "metricx24_ref": 1.2e9, "cometkiwi22": 0.56e9, "comet22": 0.56e9},
           "gate": {"copy_ratio_max": t.eval["copy_ratio_max"]}, "analysis": {"low_variance_eps": 0.02}}
    (out_dir / "score.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    print(f"[nllb] wrote {out_dir}; score with: python scripts/score.py --config {out_dir / 'score.yaml'}", flush=True)


if __name__ == "__main__":
    main()
