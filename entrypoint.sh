#!/bin/bash
set -euo pipefail

PORT="${PORT:-7860}"
export VLM_BACKEND=http
api=(python -m uvicorn api.app:app --host 0.0.0.0 --port "$PORT")

# A configured HTTP backend owns its own model startup and readiness.
if [[ -n "${VLM_API_URL:-}" ]]; then
    exec "${api[@]}"
fi

VLM_PORT="${VLM_PORT:-8080}"
VLM_START_TIMEOUT="${VLM_START_TIMEOUT:-300}"
if [[ ! "$VLM_START_TIMEOUT" =~ ^[1-9][0-9]*$ ]]; then
    echo "VLM_START_TIMEOUT must be a positive number of seconds." >&2
    exit 2
fi

export MODEL_DIR="${MODEL_DIR:-/app/models}"
MODEL_PATH="$MODEL_DIR/gemma-4-E2B_q4_0-it.gguf"
MMPROJ_PATH="$MODEL_DIR/gemma-4-E2B-it-mmproj.gguf"
mkdir -p "$MODEL_DIR"
if [[ ! -s "$MODEL_PATH" || ! -s "$MMPROJ_PATH" ]]; then
    python - <<'PY'
import os
from huggingface_hub import hf_hub_download

for filename in ("gemma-4-E2B_q4_0-it.gguf", "gemma-4-E2B-it-mmproj.gguf"):
    hf_hub_download(
        repo_id="google/gemma-4-E2B-it-qat-q4_0-gguf",
        revision="675cff42a74c774d6cb76f76d8eacb49b48c9b93",
        filename=filename, local_dir=os.environ["MODEL_DIR"],
    )
PY
fi

# Only signal children launched by this container.
children=()
cleanup() {
    if (( ${#children[@]} )); then
        kill "${children[@]}" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

llama-server --model "$MODEL_PATH" --mmproj "$MMPROJ_PATH" \
    --port "$VLM_PORT" --host 127.0.0.1 --n-gpu-layers "${GPU_LAYERS:-0}" \
    --ctx-size 8192 --parallel 1 --threads 4 --reasoning off --reasoning-budget 0 &
LLAMA_PID=$!
children+=("$LLAMA_PID")

deadline=$((SECONDS + VLM_START_TIMEOUT))
while true; do
    if ! kill -0 "$LLAMA_PID" 2>/dev/null; then
        echo "llama-server exited during startup." >&2
        exit 1
    fi
    if (( SECONDS >= deadline )); then
        echo "Timed out waiting for llama-server readiness." >&2
        exit 1
    fi
    if [[ "$(curl -s --max-time 2 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$VLM_PORT/health")" == 200 ]] && kill -0 "$LLAMA_PID" 2>/dev/null; then
        break
    fi
    sleep 1
done

export VLM_API_URL="http://127.0.0.1:$VLM_PORT/v1/chat/completions"
"${api[@]}" &
API_PID=$!
children+=("$API_PID")
# A backend lost after startup also requires a container restart.
wait -n -p stopped_pid "$LLAMA_PID" "$API_PID" || exit $?
[[ "$stopped_pid" == "$API_PID" ]]
