"""Summarize the short 4070 SUPER runs on the machine that wrote the logs."""
import argparse
import csv
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, median


def summarize(rows):
    return dict(n=len(rows), policy_s=mean(r["sec_policy"] for r in rows),
                total_PF=sum(r["B_test_flops"] + r["B_back_flops"] for r in rows) / 1e15,
                update_PF=sum(r["B_back_flops"] for r in rows) / 1e15,
                generated_tokens=sum(r["n_gen_tokens"] for r in rows),
                widened_steps=sum(r.get("update_micro_batch", 2) == 4 for r in rows))


def display(name, metrics):
    print(name, json.dumps({k: round(v, 5) if isinstance(v, float) else v for k, v in metrics.items()}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=Path("runs"))
    root = parser.parse_args().runs
    # Optional 250 ms nvidia-smi traces include the co-resident scorer and desktop.
    samples = []
    for path in (root / "card.csv", root / "adaptive_card.csv"):
        if path.exists():
            with path.open() as f:
                for stamp, mib, *_ in csv.reader(f):
                    samples.append((datetime.strptime(stamp, "%Y/%m/%d %H:%M:%S.%f").timestamp(), int(mib)))
    for method in ("standard", "shared_prompt"):
        for suffix in ("", "_reuse", "_adaptive"):
            folder = root / f"benchmark_{method}{suffix}"
            log = folder / "train_log.jsonl"
            rows = [json.loads(line) for line in log.read_text().splitlines()]
            if [r["step"] for r in rows] != list(range(14)) or any(r.get("skipped") or r["attempts"] != 1 for r in rows):
                raise ValueError(f"{folder} needs 14 consecutive steps with no skips or retries")
            start = (folder / "config.resolved.yaml").stat().st_mtime
            end = log.stat().st_mtime
            peak = max((m for t, m in samples if start <= t <= end), default=None)
            timed = rows[2:]
            display(folder.name, dict(**summarize(timed), step_s=mean(r["sec"] for r in timed),
                    median_s=median(r["sec"] for r in timed), generation_s=mean(r["sec_gen"] for r in timed),
                    policy_peak_GiB=max(r["vram_gb"] for r in rows), sampled_card_peak_MiB=peak))

    if (root / "replay.log").exists():
        replay = defaultdict(list)
        for line in (root / "replay.log").read_text().splitlines():
            if line.startswith("REPLAY "):
                r = json.loads(line.removeprefix("REPLAY "))
                if r["source_step"] > 0:
                    replay[r["name"]].append(r)
        if len(replay) != 4 or any([r["source_step"] for r in rows] != list(range(1, 7))
                                   for rows in replay.values()):
            raise ValueError("incomplete fixed-input replay")
        for name, rows in replay.items():
            display("replay_" + name, summarize(rows))


if __name__ == "__main__":
    main()
