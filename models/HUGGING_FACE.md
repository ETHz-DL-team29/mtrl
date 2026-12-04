# Public English-to-Icelandic model releases

Use P96 for the full DAPO comparator and the 3B SFT R0 as its baseline. P88 is the direct parent for a matched last-eight-update experiment. The earlier technical-retention step 96 is a separate experiment.

| Registry ID | Public adapter | Pinned commit |
|---|---|---|
| `qwen25-3b-dapo-prefix-b18` | [huaq99/mtrl-qwen25-3b-en-is-dapo-prefix-b18](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-prefix-b18) | [`1f54f489335e`](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-prefix-b18/tree/1f54f489335eb7926fbba4645a3f48138d109a81) |
| `qwen25-3b-dapo-random75-b15` | [huaq99/mtrl-qwen25-3b-en-is-dapo-random75-b15](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-random75-b15) | [`a6810b829775`](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-random75-b15/tree/a6810b8297756fbe28f74f8a4e2407735b3f119f) |
| `qwen25-3b-dapo-prefix-replay96` | [huaq99/mtrl-qwen25-3b-en-is-dapo-prefix-replay96](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-prefix-replay96) | [`63dfb7910ec1`](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-prefix-replay96/tree/63dfb7910ec1f3a55faeeb69e8a7e69d297352be) |
| `qwen25-3b-dapo-p96` | [huaq99/mtrl-qwen25-3b-en-is-dapo-p96](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-p96) | [`cc865ba84dc3`](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-p96/tree/cc865ba84dc3bde0639960aff4f3df9a02150f22) |
| `qwen25-3b-sft-r0` | [huaq99/mtrl-qwen25-3b-en-is-sft-r0](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-sft-r0) | [`ae660dd4ea27`](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-sft-r0/tree/ae660dd4ea272fff7caf840d2c9ccc76401e6780) |
| `qwen25-3b-dapo-p88` | [huaq99/mtrl-qwen25-3b-en-is-dapo-p88](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-p88) | [`89a23ea9d6f7`](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-p88/tree/89a23ea9d6f7b2c129cabd5ebfa9d3a7ed6faa23) |
| `qwen25-3b-dapo-p64` | [huaq99/mtrl-qwen25-3b-en-is-dapo-p64](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-p64) | [`1a7e3aa2d555`](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-p64/tree/1a7e3aa2d5557c372c613b3efdde9323cd9aa1a3) |
| `qwen25-3b-dapo-g64-step32` | [huaq99/mtrl-qwen25-3b-en-is-dapo-g64-step32](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-g64-step32) | [`da3ffb68a396`](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-g64-step32/tree/da3ffb68a39637f88c6d144242bb8d20d36b15c8) |
| `qwen25-3b-dapo-kl60` | [huaq99/mtrl-qwen25-3b-en-is-dapo-kl60](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-kl60) | [`4ca2d50b8a92`](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-kl60/tree/4ca2d50b8a92c6cb83f227288abf6f6e975dcb48) |
| `qwen25-3b-dapo-shortmid` | [huaq99/mtrl-qwen25-3b-en-is-dapo-shortmid-v1](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-shortmid-v1) | [`1ec9cfaa8135`](https://huggingface.co/huaq99/mtrl-qwen25-3b-en-is-dapo-shortmid-v1/tree/1ec9cfaa813582bda509676497da2ffb2e69e6bc) |
| `qwen35-08b-sft-r0` | [huaq99/mtrl-qwen35-08b-en-is-sft-r0](https://huggingface.co/huaq99/mtrl-qwen35-08b-en-is-sft-r0) | [`c95800cbefea`](https://huggingface.co/huaq99/mtrl-qwen35-08b-en-is-sft-r0/tree/c95800cbefea66cbe449a482c7515a74a6984564) |

## December 4 efficiency adapters

The online prefix batch 18 is shared by both rounds. The random-75% batch 15 is the pilot control. The replay-96 adapter reproduces updates on archived trajectories and has a separate development comparison. See the [two-round results](../results/efficiency_2026-12-04/README.md).

```bash
python scripts/download_models.py --model qwen25-3b-dapo-prefix-b18
python scripts/download_models.py --model qwen25-3b-dapo-random75-b15
python scripts/download_models.py --model qwen25-3b-dapo-prefix-replay96
python scripts/models.py generate --model qwen25-3b-dapo-prefix-b18 --text "The meeting starts on Friday."
```

## Download and translate with P96

From the repository root after installing the checkpoint dependencies:

```bash
python scripts/download_models.py --model qwen25-3b-dapo-p96
python scripts/models.py verify --model qwen25-3b-dapo-p96
python scripts/models.py generate --model qwen25-3b-dapo-p96 --text "The meeting starts on Friday."
```

[Results, evaluation protocol and training history](../LATEST_RESULTS.md)
These are LoRA adapters, not full Qwen bases. Recipients may perform inference or continue SFT/RL under the applicable licenses without using the owner's HF login or token. The 3B base uses qwen-research and the 0.8B base uses Apache-2.0. Public download does not waive licensing or data terms.

## Download using this repository

```bash
pip install huggingface_hub
python scripts/download_models.py --model all-hosted
python scripts/models.py verify --model qwen35-08b-sft-r0
python scripts/models.py verify --model qwen25-3b-sft-r0
python scripts/models.py verify --model qwen25-3b-dapo-shortmid
```

The downloader fetches the registered hosted adapters and verifies pinned commits and SHA256 hashes. Other historical versions require the complete local ZIP. Git-ignored weights are not included in a Git clone.

In a GPU environment, install compatible PyTorch and `setup/requirements-checkpoint-use.txt`, then run:

```bash
python scripts/models.py generate --model qwen25-3b-sft-r0 --text "Put the book on the table."
python scripts/models.py generate --model qwen25-3b-dapo-shortmid --text "Put the book on the table."
```

The default FP32 path requires substantial GPU memory. Ordinary inference can explicitly use `--precision float16` or supported `bfloat16`; this does not guarantee reproduction of FP32 benchmark scores.

Standalone Colab notebook: [use_hf_models.ipynb](../notebooks/use_hf_models.ipynb). Upload the local notebook to Colab. Packaging did not start GPU training or execute this notebook.

HF's standard `adapter_config.json` uses a portable base-model ID and revision;`original_adapter_config.json` retains the original configuration. Weight bytes are unchanged. The repository downloader restores the original configuration to match frozen local hashes, while the loader explicitly selects the correct base.

The [verification record](hf_publication.json) includes anonymous Hub metadata and original weight checksums. The November 24 recipient bundle contains the original 14 adapters. The registry now lists 19 adapters, including eight public downloads. Historical private-upload preparation in `scripts/hf_models.py` describes the November release.

[Latest experiment results](../LATEST_RESULTS.md)
