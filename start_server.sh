#!/usr/bin/env bash
# Start a local llama-server in the foreground, or stop the one started here.
# Override LLAMA_SERVER (binary), MODELS (base directory), VLM_PORT, GPU_LAYERS.
set -euo pipefail

usage() { echo "Usage: $0 {gemma|qwen|uitars|stop}" >&2; exit 2; }
[[ $# == 1 ]] || usage
PORT="${VLM_PORT:-8080}"
[[ "$PORT" =~ ^[1-9][0-9]{0,4}$ && "$PORT" -le 65535 ]] || usage
MODELS="${MODELS:-$HOME/AI/models}"
LLAMA_SERVER="${LLAMA_SERVER:-$(command -v llama-server || echo "$HOME/llama-fork/build/bin/llama-server")}"
runtime="${XDG_RUNTIME_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}}/doc-oc"
pidfile="$runtime/llama-$PORT.pid"

case "$1" in
    stop)
        if [[ ! -f "$pidfile" ]]; then
            echo "No managed server on port $PORT."
            exit 0
        fi
        read -r pid < "$pidfile"
        # Reject stale PID files instead of matching arbitrary running services.
        if [[ "$pid" =~ ^[1-9][0-9]*$ && -r "/proc/$pid/cmdline" ]]; then
            mapfile -d '' -t args < "/proc/$pid/cmdline"
            if [[ "${args[0]:-}" == "$LLAMA_SERVER" && "${args[5]:-}" == "--port" && "${args[6]:-}" == "$PORT" ]]; then
                kill "$pid"
                exit 0
            fi
        fi
        echo "Cannot verify managed server on port $PORT." >&2
        exit 1
        ;;
    gemma)
        MODEL="$MODELS/Gemma-4-E2B/gemma-4-E2B_q4_0-it.gguf"
        MMPROJ="$MODELS/Gemma-4-E2B/gemma-4-E2B-it-mmproj.gguf"
        layers=35
        ;;
    qwen)
        MODEL="$MODELS/Qwen2.5-VL-3B-Instruct-GGUF/Qwen2.5-VL-3B-Instruct-Q4_K_M.gguf"
        MMPROJ="$MODELS/Qwen2.5-VL-3B-Instruct-GGUF/mmproj-Qwen2.5-VL-3B-Instruct-f16.gguf"
        layers=36
        ;;
    uitars)
        MODEL="$MODELS/UI-TARS-7B-DPO/UI-TARS-7B-DPO-Q4_K_M.gguf"
        MMPROJ="$MODELS/UI-TARS-7B-DPO/mmproj-UI-TARS-7B-DPO-f16.gguf"
        layers=20
        ;;
    *) usage ;;
esac

if [[ ! -x "$LLAMA_SERVER" ]]; then
    echo "Set LLAMA_SERVER to the llama-server executable." >&2
    exit 1
fi
for file in "$MODEL" "$MMPROJ"; do
    if [[ ! -s "$file" ]]; then
        echo "Missing model file: $file" >&2
        exit 1
    fi
done

umask 077
mkdir -p "$runtime"
exec 9>"$pidfile.lock"
flock -n 9 || { echo "Stop the managed server on port $PORT first." >&2; exit 1; }
echo "Starting $1 on 127.0.0.1:$PORT with ${GPU_LAYERS:-$layers} GPU layers requested."
"$LLAMA_SERVER" --model "$MODEL" --mmproj "$MMPROJ" --port "$PORT" \
    --host 127.0.0.1 --n-gpu-layers "${GPU_LAYERS:-$layers}" \
    --ctx-size 8192 --parallel 1 --threads 4 --flash-attn on \
    --reasoning off --reasoning-budget 0 &
pid=$!
echo "$pid" > "$pidfile"
trap 'rm -f -- "$pidfile"' EXIT
trap 'kill "$pid" 2>/dev/null || true' INT TERM
wait "$pid"
