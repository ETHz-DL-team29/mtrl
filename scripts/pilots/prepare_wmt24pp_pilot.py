"""First language-selection pilot (docs/language_selection.md, section 4): 120 WMT24++
English sources, the same for every direction -> data/processed/en-X/wmt24pp_pilot.jsonl.

    python scripts/pilots/prepare_wmt24pp_pilot.py
    python scripts/run.py configs/pilots/pilot_langs.yaml --stages generate,score,analyze

References where WMT24++ has the language (is, et, arz = ar_EG, cs); lij, lld and sme get
none (QE only).
"""
import json
import random
from collections import Counter

from huggingface_hub import hf_hub_download

from mtrl.common.config import REPO_ROOT

OUT = REPO_ROOT / "data" / "processed"
REF_FILES = {"is": "en-is_IS", "et": "en-et_EE", "arz": "en-ar_EG", "cs": "en-cs_CZ"}
TARGETS = ["is", "et", "arz", "cs", "lij", "lld", "sme"]
N, SEED = 120, 0


def load(lp: str) -> list[dict]:
    path = hf_hub_download("google/wmt24pp", f"{lp}.jsonl", repo_type="dataset")
    return [json.loads(line) for line in open(path, encoding="utf-8")]


def main():
    base = load("en-is_IS")       # every WMT24++ file has the same English sources
    ok = [i for i, r in enumerate(base)
          if not r["is_bad_source"] and r["domain"] != "canary" and 40 <= len(r["source"]) <= 400]
    pick = sorted(random.Random(SEED).sample(ok, N))
    refs = {}
    for tgt, lp in REF_FILES.items():
        by_src = {r["source"]: r["target"] for r in load(lp)}
        refs[tgt] = [by_src.get(base[i]["source"]) for i in pick]
    for tgt in TARGETS:
        d = f"en-{tgt}"
        (OUT / d).mkdir(parents=True, exist_ok=True)
        with open(OUT / d / "wmt24pp_pilot.jsonl", "w", encoding="utf-8") as f:
            for k, i in enumerate(pick):
                r = base[i]
                row = {"seg_id": f"{d}/wmt24pp_pilot/{k:06d}", "direction": d, "src": r["source"],
                       "ref": refs[tgt][k] if tgt in refs else None,
                       "meta": {"domain": r["domain"], "doc": r["document_id"]}}
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(d, sum(x is not None for x in refs.get(tgt, [])), "refs")
    print(Counter(base[i]["domain"] for i in pick))


if __name__ == "__main__":
    main()
