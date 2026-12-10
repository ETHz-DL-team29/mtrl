"""Gate probe set: synthetic outputs of known type on ntrex_dev, in the eval layout scripts/score.py reads.

Run from the repo root: PYTHONPATH=src python gate_probe.py. Writes runs/gate_probe_<type>/eval/ntrex_dev/.
NTREX is multi-parallel, so the reference of another target language for the same source line is a
translation with the right meaning in the wrong language.
"""
import json
from pathlib import Path

import yaml

DIRS = ["en-hy", "en-kk", "en-be", "en-is", "en-cs"]
OTHER = {"en-hy": "en-be", "en-kk": "en-be", "en-be": "en-kk", "en-is": "en-cs", "en-cs": "en-is"}
N = 200

rows = {d: [json.loads(l) for l in open(f"data/processed/{d}/ntrex_dev.jsonl")][:N] for d in DIRS}
by_line = {d: {r["meta"]["line"]: r for r in rows[d]} for d in DIRS}


def half(t):
    w = t.split()
    return " ".join(w[: max(1, len(w) // 2)])


TYPES = {
    "ref": lambda r, d: r["ref"],
    "copy": lambda r, d: r["src"],
    "otherlang": lambda r, d: by_line[OTHER[d]][r["meta"]["line"]]["ref"],
    "trunc": lambda r, d: half(r["ref"]),
    "double": lambda r, d: r["ref"] + " " + r["ref"],
    "mixed": lambda r, d: half(r["ref"]) + " " + " ".join(r["src"].split()[len(r["src"].split()) // 2:]),
}

for name, fn in TYPES.items():
    out = Path(f"runs/gate_probe_{name}/eval/ntrex_dev")
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "rollouts.jsonl", "w") as f:
        for d in DIRS:
            for r in rows[d]:
                assert by_line[OTHER[d]][r["meta"]["line"]]["src"] == r["src"]
                hyp = fn(r, d)
                f.write(json.dumps(dict(seg_id=r["seg_id"], sample_idx=-1, model=f"probe:{name}", thinking=False,
                                        temperature=0.0, raw_output=hyp, reasoning="", translation=hyp,
                                        n_prompt_tokens=0, n_reasoning_tokens=0, n_translation_tokens=0,
                                        finish_reason="stop", parse_ok=True), ensure_ascii=False) + "\n")
    cfg = yaml.safe_load(open("runs/nllb_600m/eval/ntrex_dev/score.yaml"))
    cfg["run_name"] = f"gate_probe_{name}/eval/ntrex_dev"
    cfg["models"] = [{"name": f"probe:{name}", "n_params": 0}]
    (out / "score.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True))
    print(out)
