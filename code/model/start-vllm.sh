#!/usr/bin/env bash
set -euo pipefail
ROOT=/mnt/f/_JavaProject/yunlandaojia/code
VENV="$HOME/.venvs/yunlan-vllm"
export VLLM_USE_V1=0 OMP_NUM_THREADS=2 HF_HUB_OFFLINE=1
export OTEL_SERVICE_NAME=yunlan-model
cd "$ROOT"
INFRA_HOST=$("$VENV/bin/python" -c 'import json; print(json.load(open(".runtime/runtime.json"))["INFRA_HOST"])')
echo "$$" > "$ROOT/.runtime/vllm-linux.pid"
if [[ "${1:-lora}" = awq* ]]; then
 MODEL_ARGS=(--model "$ROOT/model-output/${1}" --served-model-name yunlan-diagnostic --quantization awq)
else
 MODEL_ARGS=(--model "$ROOT/models/Qwen2.5-0.5B-Instruct" --served-model-name qwen-base --enable-lora --lora-modules "yunlan-diagnostic=$ROOT/model-output/lora/adapter" --max-lora-rank 8 --max-loras 1)
fi
exec "$VENV/bin/python" -m vllm.entrypoints.openai.api_server "${MODEL_ARGS[@]}" \
 --dtype half --enforce-eager \
 --max-model-len "${MODEL_CONTEXT_LENGTH:-1536}" --max-num-seqs 1 --gpu-memory-utilization 0.55 \
 --swap-space 0 --host 127.0.0.1 --port 11524 --disable-log-requests --otlp-traces-endpoint "http://$INFRA_HOST:4317"
