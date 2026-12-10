"""Qwen3.5 text policy update: share identical prompt and translation prefixes.

Sampling and the behaviour/reference passes stay independent. Full attention
and MLPs operate on the tree. GatedDeltaNet runs on separate right-padded paths
so siblings never share a convolution or recurrent state after a fork.
"""

import torch
from torch.utils.checkpoint import checkpoint


def check_model(model):
    base = model.get_base_model() if hasattr(model, "peft_config") else model
    if base.config.model_type != "qwen3_5_text":
        raise ValueError("translation_prefix requires the Qwen3.5 text causal LM")
    if base.config._attn_implementation not in {"sdpa", "eager"}:
        raise ValueError("translation_prefix requires SDPA or eager attention")
    if base.config.attention_dropout or any(isinstance(m, torch.nn.Dropout) and m.p for m in model.modules()):
        raise ValueError("translation_prefix requires zero attention and adapter dropout")
    return base


def _linear_layer(layer, hidden, branches, owner):
    inputs = layer.input_layernorm(hidden)[0][branches]
    mixed = layer.linear_attn(hidden_states=inputs, cache_params=None, attention_mask=None)
    hidden = hidden + mixed.flatten(0, 1)[owner].unsqueeze(0)
    return hidden + layer.mlp(layer.post_attention_layernorm(hidden))


def translation_logprobs(base, input_ids, attention_mask, tokens):
    """Return main's untempered log-probs, entropies, and packed decoder positions."""
    device = input_ids.device
    prompt_len = input_ids.size(1) - tokens.size(1)
    lengths = attention_mask.sum(1).tolist()
    rows = input_ids.tolist()
    prompt = rows[0][:prompt_len]
    if not prompt or any(row[:prompt_len] != prompt for row in rows):
        raise ValueError("Expected a microbatch of rollouts with the same unpadded prompt")
    ids = list(prompt)
    parent = list(range(-1, prompt_len - 1))
    depth = list(range(prompt_len))
    edges = {}
    paths = []
    for row, length in zip(rows, lengths):
        path = list(range(prompt_len))
        # A completion of length T needs its first T-1 tokens as inputs.
        for token in row[prompt_len:length - 1]:
            key = (path[-1], token)
            if key not in edges:
                edges[key] = len(ids)
                ids.append(token)
                parent.append(path[-1])
                depth.append(len(path))
            path.append(edges[key])
        paths.append(path)

    width = max(map(len, paths))
    owner = [-1] * len(ids)
    branches = []
    predictors = []
    for i, path in enumerate(paths):
        branches.append(path + [0] * (width - len(path)))
        for j, node in enumerate(path):
            if owner[node] == -1:
                owner[node] = i * width + j
        pred = path[prompt_len - 1:]
        predictors.append(pred + [pred[-1]] * (tokens.size(1) - len(pred)))
    mask = torch.eye(len(ids), dtype=torch.bool)
    for child, par in enumerate(parent[1:], 1):
        mask[child] |= mask[par]
    decoder = base.model
    hidden = decoder.embed_tokens(torch.tensor([ids], device=device))
    bias = torch.zeros_like(mask, dtype=hidden.dtype).masked_fill_(~mask, float("-inf")).to(device)[None, None]
    pos = torch.tensor([depth], device=device)
    rotary = decoder.rotary_emb(hidden, pos[None].expand(3, -1, -1))
    branches = torch.tensor(branches, device=device)
    owner = torch.tensor(owner, device=device)
    for layer in decoder.layers:
        if layer.block_type == "full_attention":
            hidden = layer(hidden, position_embeddings=rotary, position_ids=pos,
                           attention_mask=bias, use_cache=False)
        elif layer.block_type == "linear_attention":
            if layer.gradient_checkpointing and layer.training:
                hidden = checkpoint(_linear_layer, layer, hidden, branches, owner, use_reentrant=False)
            else:
                hidden = _linear_layer(layer, hidden, branches, owner)
        else:
            raise ValueError(f"Unsupported decoder layer: {layer.block_type}")

    nodes, slots = torch.unique(torch.tensor(predictors, device=device), return_inverse=True)
    log_dist = base.lm_head(decoder.norm(hidden[0, nodes])).float().log_softmax(-1)
    entropy = -(log_dist.exp() * log_dist).sum(-1)
    return log_dist[slots, tokens], entropy[slots], len(ids)
