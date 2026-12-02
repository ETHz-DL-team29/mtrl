"""Client for mtrl.scoring.server, plus a helper that starts a server for this process.

Ports: every process that needs MetricX starts its own service on a free port. Reusing
whatever answers on a fixed port is unsafe on shared nodes (another user's or another
job's service, possibly with another model or about to be terminated). A service shared
on purpose (scripts/run_experiments.py starts one for all its steps) is named by the
MTRL_SCORER_PORT environment variable.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from mtrl.common.config import REPO_ROOT

PORT_ENV = "MTRL_SCORER_PORT"


class ScorerClient:
    def __init__(self, port: int, timeout: float = 600):
        self.port = port
        self.url = f"http://127.0.0.1:{port}"
        self.timeout = timeout
        self.n_tokens = 0       # MetricX input tokens scored through this client (B_test)

    def healthy(self) -> bool:
        try:
            with urllib.request.urlopen(self.url + "/health", timeout=5) as r:
                return json.loads(r.read()).get("ok", False)
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def metricx(self, srcs, hyps, refs=None) -> list[float]:
        body = {"srcs": list(srcs), "hyps": list(hyps)}
        if refs is not None:
            body["refs"] = list(refs)
        req = urllib.request.Request(self.url + "/score", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                out = json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"scorer error: {e.read().decode(errors='replace')}") from e
        self.n_tokens += out["n_tokens"]
        return out["scores"]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(env_cfg, log_path: Path | None = None, wait_s: float = 600):
    """Start scripts/scorer_server.py with the env's scoring interpreter on a free port.
    Returns (client, process); the caller terminates the process."""
    port = free_port()
    python = env_cfg.python_for("score", default=sys.executable)
    cmd = [python, str(REPO_ROOT / "scripts" / "scorer_server.py"), "--env", env_cfg.name, "--port", str(port)]
    print(f"[scorer] starting: {' '.join(cmd)}", flush=True)
    if log_path:
        with open(log_path, "a") as log:          # the child keeps its own handle
            proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
    else:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    client = ScorerClient(port)
    t0 = time.time()
    while time.time() - t0 < wait_s:
        if proc.poll() is not None:
            raise RuntimeError(f"scorer server exited with code {proc.returncode} (see {log_path})")
        if client.healthy():
            print(f"[scorer] up on port {port} after {time.time() - t0:.0f}s", flush=True)
            return client, proc
        time.sleep(2)
    stop_server(proc)
    raise TimeoutError(f"scorer server did not come up within {wait_s}s")


def stop_server(proc) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def ensure_server(env_cfg, log_path: Path | None = None):
    """(client, process): the service named by MTRL_SCORER_PORT (process None; it must be
    up), else a new one for this process."""
    if os.environ.get(PORT_ENV):
        client = ScorerClient(int(os.environ[PORT_ENV]))
        if not client.healthy():
            raise RuntimeError(f"{PORT_ENV}={client.port} but no scorer answers there")
        return client, None
    return start_server(env_cfg, log_path)
