"""Client side of mtrl.scoring.reward_server: starts the scoring process and queries it."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from mtrl.common.config import EnvConfig


class RewardClient:
    def __init__(self, env: EnvConfig, log_path: Path, *, copy_ratio_max: float, batch_size: int):
        self.copy_ratio_max, self.batch_size = copy_ratio_max, batch_size
        python = env.python_for("score", default=sys.executable)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log = open(log_path, "a", encoding="utf-8")
        self.proc = subprocess.Popen([python, "-m", "mtrl.scoring.reward_server", "--env", env.name],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._log,
                                     text=True, encoding="utf-8", bufsize=1)
        if not self._read().get("ready"):
            raise RuntimeError("reward server did not start")

    def _read(self) -> dict:
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError(f"reward server exited (code {self.proc.poll()}); see {self._log.name}")
        return json.loads(line)

    def score(self, items: list[dict], metrics=("metricx24_qe",), all_valid: bool = False) -> dict:
        """items: [{"src", "hyp", "parse_ok", "direction", "ref"?}]; see reward_server for the reply."""
        req = {"items": items, "metrics": list(metrics), "all_valid": all_valid,
               "copy_ratio_max": self.copy_ratio_max, "batch_size": self.batch_size}
        self.proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        return self._read()

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self._log.close()
