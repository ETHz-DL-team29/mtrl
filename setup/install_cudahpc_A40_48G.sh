#!/usr/bin/env bash
# Install mtrl on cudahpc25 (A40, 48 GB). Same two conda envs as install_local_4070S_12G.sh:
#   mtrl        generation (vLLM; transformers 5.x, needed by Qwen3.5)
#   mtrl-score  everything else: download, prepare, score, analyze, tests
#               (COMET needs transformers<5, numpy<2, so it cannot share the vLLM env)
# Difference: home is a small NFS share, so the envs are created by prefix on the data
# disk and the pip cache goes there too. Paths match configs/env/cudahpc_A40_48G.yaml.
# Models and data are downloaded later by scripts/run.py, not here.
# Usage (from the repo root): bash setup/install_cudahpc_A40_48G.sh
set -euo pipefail

STORE="/data/116-1/users/xuyao/mtrl"
GEN_ENV="$STORE/envs/mtrl"
SCORE_ENV="$STORE/envs/mtrl-score"
GEN_PY="3.12"
SCORE_PY="3.11"
VLLM_VERSION="0.32.0"      # same as setup/requirements-generate.lock.txt
TORCH_VERSION="2.13.0"     # required by vLLM 0.32.0; also used for the scoring env
TORCHCODEC_VERSION="0.16.0"
TORCH_INDEX="https://download.pytorch.org/whl/cu129"
VLLM_WHEEL="https://github.com/vllm-project/vllm/releases/download/v${VLLM_VERSION}/vllm-${VLLM_VERSION}+cu129-cp38-abi3-manylinux_2_28_x86_64.whl"
REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

export PIP_CACHE_DIR="$STORE/pip-cache"
export CONDA_PKGS_DIRS="$STORE/conda-pkgs"
mkdir -p "$STORE/envs" "$PIP_CACHE_DIR" "$CONDA_PKGS_DIRS"

eval "$(conda shell.bash hook)"

make_env() {   # make_env <prefix> <python version>
  if [ -x "$1/bin/python" ]; then
    echo "[install] reusing conda env '$1'"
  else
    conda create -y -p "$1" "python=$2"
  fi
}

# 1) generation env: vLLM first, so that it decides torch / transformers.
# The PyPI wheel of vLLM is built for CUDA 13 (needs driver >= 580); this server has
# driver 555.42 (CUDA 12.x), so install the +cu129 release wheel and cu129 torch instead.
make_env "$GEN_ENV" "$GEN_PY"
conda activate "$GEN_ENV"
pip install "$VLLM_WHEEL" --extra-index-url "$TORCH_INDEX"
# vLLM imports torchcodec; pip resolves it to the PyPI build (CUDA 13), which cannot be
# loaded here. 0.16.0 is the newest cu129 build and works with torch 2.13.0.
pip install --no-deps --force-reinstall "torchcodec==$TORCHCODEC_VERSION" --index-url "$TORCH_INDEX"
# vLLM samples through flashinfer, which needs prebuilt kernels for the GPU architecture
# (the A40 and L40S are covered by sm80 / sm89); without them it tries to compile with
# the system nvcc, which is too old. Versions must equal the installed flashinfer-python.
FI_VERSION="$(pip show flashinfer-python | awk '/^Version:/ {print $2}')"
pip install --no-deps "flashinfer-jit-cache==$FI_VERSION" "flashinfer-jit-cache-sm80==$FI_VERSION" \
    "flashinfer-jit-cache-sm89==$FI_VERSION" --index-url "https://flashinfer.ai/whl/cu129"
pip install -r "$REPO_ROOT/setup/requirements-generate.txt"
pip install -e "$REPO_ROOT"
python -c "import torch; assert torch.cuda.is_available(), 'gen env: torch ' + torch.__version__ + ' (CUDA ' + str(torch.version.cuda) + ') cannot use the GPU; driver 555.42 supports CUDA 12.x only'"
python -c "import torch, vllm, transformers; from vllm import LLM; print('[install] gen env: torch', torch.__version__, 'cuda', torch.cuda.is_available(), 'vllm', vllm.__version__, 'transformers', transformers.__version__)"
conda deactivate

# 2) scoring env: COMET pulls a compatible torch / transformers 4.x / numpy 1.x
make_env "$SCORE_ENV" "$SCORE_PY"
conda activate "$SCORE_ENV"
pip install "torch==$TORCH_VERSION" --index-url "$TORCH_INDEX"   # CUDA 12.9 build; PyPI's default is CUDA 13
pip install -r "$REPO_ROOT/setup/requirements-score.txt"
pip install -e "$REPO_ROOT"
python -c "import torch; assert torch.cuda.is_available(), 'score env: torch ' + torch.__version__ + ' (CUDA ' + str(torch.version.cuda) + ') cannot use the GPU; driver 555.42 supports CUDA 12.x only'"
python -c "import torch, transformers, comet; print('[install] score env: torch', torch.__version__, 'cuda', torch.cuda.is_available(), 'transformers', transformers.__version__)"
conda deactivate

# The lock files in setup/ record the 4070S install and are left untouched; this
# machine's versions go next to the envs for reference.
"$GEN_ENV/bin/pip" freeze --exclude-editable > "$STORE/envs/requirements-generate.freeze.txt"
"$SCORE_ENV/bin/pip" freeze --exclude-editable > "$STORE/envs/requirements-score.freeze.txt"

echo "[install] done. Interpreters (must match 'python:' in configs/env/cudahpc_A40_48G.yaml):"
echo "          $GEN_ENV/bin/python"
echo "          $SCORE_ENV/bin/python"
echo "[install] next: cp .env.example .env, set HF_TOKEN, MTRL_ENV=cudahpc_A40_48G, CUDA_VISIBLE_DEVICES=0, then:"
echo "          conda activate $SCORE_ENV && python scripts/run.py configs/quick.yaml"
