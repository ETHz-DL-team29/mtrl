"""Index-Translate (bilibili, Qwen3.5-based) on the same 5 x 200 ntrex_dev segments as exp1_base.
Prompt and decoding as in the model card: Chinese instruction, greedy, thinking off.
Writes runs/{name}/eval/ntrex_dev/{rollouts.jsonl, score.yaml} for scripts/score.py.
Reads ~/mtrl/data/processed (LinuxServer layout). Results: docs/experiments_2026-12-02.md, section 8."""
import argparse, json
from pathlib import Path
import yaml

ZH = {"hy": "亚美尼亚语", "kk": "哈萨克语", "be": "白俄罗斯语", "is": "冰岛语", "cs": "捷克语"}
DIRS = ["en-hy", "en-kk", "en-be", "en-is", "en-cs"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="IndexTeam/Index-Translate-2B")
    ap.add_argument("--name", default="index_translate_2b")
    ap.add_argument("--n-params", type=float, default=2.0e9)
    ap.add_argument("--limit", type=int, default=200)
    ap.add_argument("--gpu-mem", type=float, default=0.6)
    args = ap.parse_args()
    from vllm import LLM, SamplingParams
    root = Path.home() / "mtrl"
    segs = []
    for d in DIRS:
        rows = [json.loads(l) for l in open(root / "data/processed" / d / "ntrex_dev.jsonl")]
        segs += rows[:args.limit]
    llm = LLM(args.model, max_model_len=4096, gpu_memory_utilization=args.gpu_mem, enforce_eager=True, limit_mm_per_prompt={"image": 0, "video": 0})
    tok = llm.get_tokenizer()
    prompts = [tok.apply_chat_template([{"role": "user", "content":
               f"请将以下英语文本翻译为{ZH[s['direction'].split('-')[1]]}，直接输出翻译结果，不要进行任何解释。\n\n{s['src']}"}],
               tokenize=False, add_generation_prompt=True, enable_thinking=False) for s in segs]
    res = llm.generate(prompts, SamplingParams(temperature=0.0, max_tokens=1024))
    out = []
    for s, p, r in zip(segs, prompts, res):
        o = r.outputs[0]
        text = o.text.split("</think>")[-1].strip()
        out.append({"seg_id": s["seg_id"], "sample_idx": -1, "model": args.model, "thinking": False, "temperature": 0.0,
                    "raw_output": o.text, "reasoning": "", "translation": text, "n_prompt_tokens": len(r.prompt_token_ids),
                    "n_reasoning_tokens": 0, "n_translation_tokens": len(o.token_ids),
                    "finish_reason": "length" if o.finish_reason == "length" else "stop", "parse_ok": True,
                    "reasoning_capped": False, "prefix_id": None})
    run_name = f"{args.name}/eval/ntrex_dev"
    od = root / "runs" / run_name
    od.mkdir(parents=True, exist_ok=True)
    with open(od / "rollouts.jsonl", "w") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    cfg = {"run_name": run_name, "seed": 0, "directions": DIRS, "split": "ntrex_dev", "n_per_direction": None, "limit": None,
           "models": [{"name": args.model, "n_params": args.n_params}], "thinking": [False], "greedy": True,
           "sampling": {"n": 0, "temperature": 0.0, "top_p": 1.0}, "max_tokens": {"thinking_off": 1024, "thinking_on": 1024},
           "chunk_size": 50, "prompt_template": "{src}", "metrics": ["metricx24_qe", "metricx24_ref", "cometkiwi22", "comet22", "chrf", "bleu"],
           "scorer_params": {"metricx24_qe": 1.2e9, "metricx24_ref": 1.2e9, "cometkiwi22": 0.56e9, "comet22": 0.56e9},
           "gate": {"copy_ratio_max": 0.8}, "analysis": {"low_variance_eps": 0.02}}
    (od / "score.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    print("done", od)


if __name__ == "__main__":
    main()
