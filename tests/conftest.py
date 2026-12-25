import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


import pytest


@pytest.fixture
def qwen_cpu_kernels(monkeypatch):
    """Force Torch references for CPU tests on hosts with optional CUDA wheels."""
    import inspect

    pytest.importorskip("transformers", minversion="5.0")
    from transformers.models.qwen3_5 import modeling_qwen3_5 as q

    for name in ("causal_conv1d_fn", "causal_conv1d_update", "torch_chunk_gated_delta_rule",
                 "torch_recurrent_gated_delta_rule"):
        if hasattr(q, name):
            monkeypatch.setattr(q, name, inspect.unwrap(getattr(q, name)))
