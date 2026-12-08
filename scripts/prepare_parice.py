"""ParIce 21.10 English-Icelandic training splits for the #26 data comparison (en-is SFT only).

    python scripts/prepare_parice.py                  # all three splits
    python scripts/prepare_parice.py --force          # rebuild

Reads data/raw/parice/ParIce-train.21.10.zip (CC BY 4.0, http://hdl.handle.net/20.500.12537/145;
checked against PARICE_SHA256) and writes data/processed/en-is/{split}.jsonl with the cleaning
of the main training data (mtrl.data.parallel_corpus.build_pairs: 4-80 English words, English
LID, the reward gate on the Icelandic side, dedup, decontamination against NTREX-128, FLORES+
and WMT26), plus {split}.stats.json:

  parice_strict  the ParIce parts our data rule (docs/data.md) admits: human-translated prose,
                 EEA regulations, EMA package leaflets, ESO and Norden press releases,
                 Statistics Iceland; 20k pairs
  parice_huaq    parice_strict + OpenSubtitles (Huaqing's en-is data); 20k pairs
  wmt_parice     every clean pair of the existing wmt_train corpora of en-is (read first, so they
                 win deduplication, and all kept), filled up to 200k with a seeded sample of
                 parice_strict

Bible, KDE4, Ubuntu, Tatoeba and TED2020 are left out: excluded by the rule (religious text,
software strings) or already in wmt_train from OPUS (Tatoeba, TED2020).
"""
import argparse
import hashlib
import json
import zipfile
from collections import Counter
from pathlib import Path

import yaml
from prepare_train_data import DEFAULT_DATA_CONFIG, blocked_texts, write_split

from mtrl.common.config import REPO_ROOT, load_env, resolve_env_name
from mtrl.common.env_setup import setup_env
from mtrl.data.parallel_corpus import blocklist, build_pairs, read_mtdata_parts
from mtrl.data.segment_loader import segments_path

PARICE_SHA256 = "160ace03532e5aa5b96f77d27e09de1852ffa9721b71e7fa7d2885bcea75b9dc"
STRICT = ["eea", "ema", "eso", "norden", "statisl"]
SPLITS = {"parice_strict": (False, STRICT, 20_000), "parice_huaq": (False, STRICT + ["opensubtitles"], 20_000),
          "wmt_parice": (True, STRICT, 200_000)}   # split: (wmt_train corpora first, ParIce parts, cap)


def read_parice(zip_path: Path, parts: list[str]) -> dict[str, list[tuple[str, str]]]:
    """{"ParIce-<part>": [(english, icelandic)]} from the tsv/ folder (unique pairs, ParIce dev/test removed)."""
    out = {}
    with zipfile.ZipFile(zip_path) as z:
        for p in parts:
            lines = z.read(f"ParIce-train.21.10/tsv/{p}.tsv").decode("utf-8").split("\n")
            out[f"ParIce-{p}"] = [tuple(x.strip() for x in line.split("\t", 1)) for line in lines if "\t" in line]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--env")
    ap.add_argument("--splits", nargs="*", default=list(SPLITS))
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    env = load_env(resolve_env_name(args.env))
    setup_env(env)
    data_dir = env.path("data_dir")
    zip_path = data_dir / "raw" / "parice" / "ParIce-train.21.10.zip"
    h = hashlib.sha256()
    with open(zip_path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    if h.hexdigest() != PARICE_SHA256:
        raise SystemExit(f"{zip_path}: sha256 {h.hexdigest()} != {PARICE_SHA256}")

    cfg = yaml.safe_load(Path(DEFAULT_DATA_CONFIG).read_text(encoding="utf-8"))
    lang = {"code": "is", **yaml.safe_load((REPO_ROOT / "configs" / "languages.yaml").read_text(encoding="utf-8"))["is"]}
    blocked = blocklist(blocked_texts(data_dir, cfg["decontaminate"]))
    from mtrl.scoring.rule_gate import load_lid

    lid = load_lid(env.path("fasttext_lid"))
    f = cfg["train"]["filter"]
    for split in args.splits:
        if segments_path(data_dir, "en-is", split).exists() and not args.force:
            print(f"[parice] en-is {split} exists, skipping (--force rebuilds)")
            continue
        with_wmt, parts, cap = SPLITS[split]
        pairs = {}
        if with_wmt:
            corpora = cfg["train"]["corpora"]["en-is"]
            pairs |= read_mtdata_parts(data_dir / "raw" / "mtdata" / "en-is" / "train-parts", corpora)
        pairs |= read_parice(zip_path, parts)
        rows, stats = build_pairs(pairs, lang, lid_model=lid, blocked=blocked, cap=None if with_wmt else cap,
                                  seed=cfg["train"]["seed"], min_words=f["min_words"], max_words=f["max_words"],
                                  copy_ratio_max=f["copy_ratio_max"])
        if with_wmt:                      # all wmt_train pairs, ParIce fills the rest (order stays shuffled)
            wmt = [r for r in rows if not r["meta"]["dataset"].startswith("ParIce-")]
            par = [r for r in rows if r["meta"]["dataset"].startswith("ParIce-")][:cap - len(wmt)]
            keep = {id(r) for r in wmt + par}
            rows = [r for r in rows if id(r) in keep]
            stats["kept"] = dict(Counter(r["meta"]["dataset"] for r in rows))
        write_split(data_dir, "en-is", split, rows, True)
        segments_path(data_dir, "en-is", split).with_suffix(".stats.json").write_text(json.dumps(stats, indent=1))
        print(f"[parice] {split}: read {sum(stats['read'].values())}, kept before cap "
              f"{sum(stats['kept_before_cap'].values())}, kept {len(rows)} {stats['kept']}", flush=True)


if __name__ == "__main__":
    main()
