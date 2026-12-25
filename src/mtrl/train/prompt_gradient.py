"""Differentiable reuse of Qwen3.5's hybrid prompt cache across PPO micro-batches."""
from __future__ import annotations

import copy


class PromptGradient:
    """Separate each suffix graph from the prompt graph, then chain their derivatives once.

    The single-row cache is read-only. Each suffix gets fresh indexed tensors
    because HF writes to its convolution cache in place. No retain_graph needed.
    """

    def __init__(self, cache):
        self.cache = copy.copy(cache)
        self.cache.layers = [copy.copy(layer) for layer in cache.layers]
        self.edges = []
        for i, layer in enumerate(self.cache.layers):
            found = set()
            for name in ("keys", "values"):
                x = getattr(layer, name, None)
                if x is not None:
                    setattr(layer, name, self._leaf(x, i, name))
                    found.add(name)
            for name in ("conv_states", "recurrent_states"):
                states = getattr(layer, name, None)
                if states is not None:
                    if not isinstance(states, dict) or set(states) != {0}:
                        raise TypeError(f"Unexpected {name} layout in layer {i}")
                    setattr(layer, name, {0: self._leaf(states[0], i, name)})
                    found.add(name)
            if found not in ({"keys", "values"}, {"conv_states", "recurrent_states"}):
                raise TypeError(f"Unsupported cache layer {type(layer).__name__}")
        if not self.edges:
            raise ValueError("Prompt cache has no differentiable states")

    def _leaf(self, x, i, name):
        if x.shape[0] != 1:
            raise ValueError("Cache must hold a single prompt")
        if not x.requires_grad:
            raise ValueError(f"Detached prefix state in layer {i} {name}")
        leaf = x.detach().requires_grad_(True)
        self.edges.append((i, name, x, leaf))
        return leaf

    def fork(self):
        result = copy.copy(self.cache)
        result.layers = [copy.copy(layer) for layer in self.cache.layers]
        for layer in result.layers:
            for name in ("conv_states", "recurrent_states"):
                if getattr(layer, name, None) is not None:
                    setattr(layer, name, getattr(layer, name).copy())
        return result

    def backward(self):
        import torch

        outputs, grads = [], []
        for i, name, x, leaf in self.edges:
            if leaf.grad is None:
                raise RuntimeError(f"Missing suffix gradient for layer {i} {name}")
            outputs.append(x)
            grads.append(leaf.grad)
        # The suffix losses have already been scaled. Do not apply the scaler twice.
        torch.autograd.backward(outputs, grads)
