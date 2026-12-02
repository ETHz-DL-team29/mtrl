"""Recompute WMT corpus scores from per-document SacreBLEU 2.6.0 statistics."""
import json
from pathlib import Path

import numpy as np
import sacrebleu
from sacrebleu.metrics import BLEU, CHRF

def main():
    if sacrebleu.__version__ != "2.6.0":
        raise RuntimeError("Install sacrebleu==2.6.0 to match the frozen evaluation.")
    root = Path(__file__).resolve().parents[2]
    directory = root / "results" / "dapo_2026-12-02"
    data = json.loads((directory / "document_statistics.json").read_text())
    report = json.loads((directory / "p96_paired.json").read_text())
    ids = data["document_ids"]
    assert len(set(ids)) == len(ids) == len(data["domain"]) == 198
    print("Model       BLEU    chrF++")
    for name, metrics in data["models"].items():
        expected = report["P88" if name == "P96" else name]["subsets"]["overall"]
        scores = []
        for key, scorer, field in [("BLEU", BLEU(), "bleu"), ("chrF++", CHRF(word_order=2), "chrfpp")]:
            stats = np.asarray(metrics[key], dtype=float)
            assert stats.shape[0] == len(ids)
            score = scorer._compute_score_from_stats(stats.sum(axis=0).tolist()).score
            target = expected[field]["after" if name == "P96" else "before"]
            if abs(score - target) > 1e-8:
                raise ValueError(f"{name} {key} disagrees with archived evaluation")
            scores.append(score)
        print(f"{name:<8} {scores[0]:8.3f} {scores[1]:8.3f}")

if __name__ == "__main__":
    main()
