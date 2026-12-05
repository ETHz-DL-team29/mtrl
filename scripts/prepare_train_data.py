"""Build the training and development data (run once, in the scoring env).

    python scripts/prepare_train_data.py [--config configs/train_data.yaml] [--env NAME]

For every direction in the config:
  1. download the listed parallel corpora with MTData into data/raw/mtdata/{direction}/
     (MTData's own cache goes to data/raw/mtdata_cache/);
  2. filter (length, length ratio, exact duplicates, fastText language id on both sides),
     shuffle, cap, and write Segment rows:
       data/processed/{direction}/sent_dev.jsonl   held-out sentence pairs (have references)
       data/processed/{direction}/train.jsonl      the rest, in a fixed shuffled order
  3. split the WMT26 documents (data/processed/{direction}/test.jsonl, made by the
     zero-shot `prepare` stage) into wmt26_dev.jsonl and wmt26_heldout.jsonl. The split is
     by document position, identical in every direction; only wmt26_heldout is for final
     results, so tuning on wmt26_dev does not touch it.
Existing outputs are kept unless --force is given.
"""
import argparse
import os
import random
import subprocess
import sys
from pathlib import Path

import yaml

from mtrl.common.config import REPO_ROOT, load_env, resolve_env_name
from mtrl.common.jsonl_io import read_jsonl, write_jsonl
from mtrl.data.segment_loader import segments_path
from mtrl.scoring.rule_gate import load_lid, predict_lang

ISO3 = {"is": "isl", "hy": "hye", "be": "bel", "kk": "kaz", "et": "est"}


def download(direction: str, ids: list[str], out: Path, cache: Path) -> None:
    tgt3 = ISO3[direction.split("-")[1]]
    cmd = [sys.executable, "-m", "mtdata", "get", "-l", f"eng-{tgt3}", "-tr", *ids, "--no-merge",
           "--no-fail", "-o", str(out)]
    print("[data]", " ".join(cmd[1:]), flush=True)
    subprocess.run(cmd, check=True, env={**os.environ, "MTDATA": str(cache)})


def read_pairs(out: Path, ds_id: str, tgt3: str) -> list[tuple[str, str]]:
    src, tgt = out / "train-parts" / f"{ds_id}.eng", out / "train-parts" / f"{ds_id}.{tgt3}"
    if not (src.exists() and tgt.exists()):
        print(f"[data] WARNING: {ds_id} missing in {out / 'train-parts'} (download failed?)")
        return []
    with open(src, encoding="utf-8") as fs, open(tgt, encoding="utf-8") as ft:
        return [(a.strip(), b.strip()) for a, b in zip(fs, ft)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(REPO_ROOT / "configs" / "train_data.yaml"))
    ap.add_argument("--env")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    env = load_env(resolve_env_name(args.env))
    with open(args.config, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(REPO_ROOT / "configs" / "languages.yaml", encoding="utf-8") as f:
        languages = yaml.safe_load(f)
    data_dir = env.path("data_dir")
    lid = load_lid(env.path("fasttext_lid"))
    flt = cfg["filters"]

    for direction, ids in cfg["datasets"].items():
        tgt = direction.split("-")[1]
        train_path = segments_path(data_dir, direction, "train")
        if train_path.exists() and not args.force:
            print(f"[data] {train_path} exists, skipping")
        else:
            out = data_dir / "raw" / "mtdata" / direction
            download(direction, ids, out, data_dir / "raw" / "mtdata_cache")
            rng = random.Random(cfg["seed"])
            pairs, seen, stats = [], set(), {}
            for ds_id in ids:
                rows = read_pairs(out, ds_id, ISO3[tgt])
                rng.shuffle(rows)
                kept = []
                for s, t in rows:
                    if len(kept) >= cfg["max_pairs_per_dataset"]:
                        break
                    if not flt["min_chars"] <= len(s) <= flt["max_chars"] or not t or (s, t) in seen:
                        continue
                    if not flt["len_ratio"][0] <= len(t) / len(s) <= flt["len_ratio"][1]:
                        continue
                    if flt["lang_id"] and (predict_lang(lid, s) != "en"
                                           or predict_lang(lid, t) != languages[tgt]["fasttext"]):
                        continue
                    seen.add((s, t))
                    kept.append((s, t, ds_id))
                stats[ds_id] = (len(rows), len(kept))
                pairs += kept
            rng.shuffle(pairs)
            pairs = pairs[:cfg["max_pairs_per_direction"]]
            if len(pairs) <= cfg["n_sent_dev"]:
                raise SystemExit(f"[data] {direction}: only {len(pairs)} pairs after filtering")
            for split, part in (("sent_dev", pairs[:cfg["n_sent_dev"]]), ("train", pairs[cfg["n_sent_dev"]:])):
                write_jsonl(segments_path(data_dir, direction, split),
                            [{"seg_id": f"{direction}/{split}/{i:06d}", "direction": direction, "src": s,
                              "ref": t, "meta": {"source": ds}} for i, (s, t, ds) in enumerate(part)])
            print(f"[data] {direction}: {len(pairs)} pairs kept; per dataset (read, kept): {stats}")

        test_path = segments_path(data_dir, direction, "test")
        if not test_path.exists():
            print(f"[data] {test_path} missing: run the zero-shot `prepare` stage for {direction} first "
                  f"(python scripts/run.py configs/zeroshot.yaml --stages download,prepare)")
            continue
        docs = read_jsonl(test_path)
        order = list(range(len(docs)))
        random.Random(cfg["seed"]).shuffle(order)          # same permutation in every direction
        dev_idx = set(order[:cfg["n_wmt26_dev_docs"]])
        write_jsonl(segments_path(data_dir, direction, "wmt26_dev"),
                    [d for i, d in enumerate(docs) if i in dev_idx])
        write_jsonl(segments_path(data_dir, direction, "wmt26_heldout"),
                    [d for i, d in enumerate(docs) if i not in dev_idx])
        print(f"[data] {direction}: WMT26 split {len(dev_idx)} dev / {len(docs) - len(dev_idx)} held-out documents")


if __name__ == "__main__":
    main()
