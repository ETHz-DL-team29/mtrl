"""Queue status for the overnight check-ins: run from ~/mtrl on the server.
Prints the queue's START/END lines, errors, and for each started run its last step, the entropy
of the last 50 steps, and the val curve (step:chrF++/MetricX-ref)."""
import json
import re
import time
from pathlib import Path

LOG = Path("runs/_ops/2026-12-04_v1/queue.log")
text = LOG.read_text(errors="replace")
print(time.strftime("%H:%M"), "|", " / ".join(
    f"{m[0]} {m[1].split('/')[-1]}{' rc=' + m[2] if m[2] else ''}"
    for m in re.findall(r"=== \S+ (\d\d:\d\d):\d\d (?:START|END rc=(\d+)) .*?(\S+\.yaml)", text)
    for m in [(m[0], m[2], m[1])]))
errs = [l for l in text.splitlines() if re.search(r"Traceback|OutOfMemory|Error:|Killed", l)]
if errs:
    print("ERRORS:", *errs[-5:], sep="\n  ")
for run in re.findall(r"run_name: (\S+)", "\n".join(p.read_text() for p in Path("configs/train").rglob("*.yaml")
                                                   if "exp1_v1" in str(p) or "exp2" in str(p))):
    d = Path("runs") / run
    if not (d / "train_log.jsonl").exists():
        continue
    tr = [r for r in map(json.loads, open(d / "train_log.jsonl")) if not r.get("skipped")]
    val = [json.loads(l) for l in open(d / "val_log.jsonl")] if (d / "val_log.jsonl").exists() else []
    ent = sum(r["entropy"] for r in tr[-50:]) / max(1, len(tr[-50:]))
    print(f"{run}: step {tr[-1]['step'] if tr else '-'}, ent50 {ent:.2f}, val "
          + " ".join(f"{v['step']}:{v['val_chrf']:.1f}/{v['val_metricx_ref']:.2f}" for v in val))
