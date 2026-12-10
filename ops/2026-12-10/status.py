import json, glob, os, collections, subprocess
O = "runs/_ops/2026-12-10"
for q in sorted(glob.glob(f"{O}/q*.log")):
    L = [l.rstrip() for l in open(q, errors="ignore") if l.startswith("===")]
    err = sum(1 for l in open(q, errors="ignore") if any(k in l for k in ("Traceback", "OutOfMemory", "Killed", "rc=1")))
    print(os.path.basename(q), "errors", err, "|", L[-1][:150] if L else "-")
print(subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,temperature.gpu", "--format=csv,noheader"], capture_output=True, text=True).stdout.strip())
logs = sorted(glob.glob("runs/*/train_log.jsonl"), key=os.path.getmtime)[-1]
run = logs.split("/")[1]
rs = [json.loads(l) for l in open(logs)]
last = rs[-50:]
m = lambda k: round(sum(r.get(k, 0) for r in last) / len(last), 3)
c = collections.Counter()
for r in last:
    c.update(r.get("gate_reasons", {}))
print(run, "step", rs[-1]["step"], "gate_pass50", m("gate_pass"), "ent50", m("entropy"), "len50", m("len_mean"), "loss50", m("loss"), dict(c) if c else "")
vp = f"runs/{run}/val_log.jsonl"
if os.path.exists(vp):
    print("val", [(v["step"], round(v["val_chrf"], 2)) for v in map(json.loads, open(vp))])
