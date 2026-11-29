#!/bin/bash
# Benchmark on Ada. BENCH_STAGE=dad: Method A's SLM on every diagram (1 GPU, minutes).
# BENCH_STAGE=run (default): all writers + Method B's 7b judge, one Ollama server per allocated GPU.
# Extra run.py arguments go in BENCH_ARGS, e.g. "--pilot --repeats 1".
# Keys: ~/dad_run/gemini.env (Vertex) and ~/bench/keys.env (NVIDIA_API_KEY, MISTRAL_API_KEY), chmod 600, never echoed.
#SBATCH -A research
#SBATCH -p u22
#SBATCH --qos=medium
#SBATCH -c 20
#SBATCH --gres=gpu:2
#SBATCH --mem-per-cpu=2900M
#SBATCH --time=12:00:00
#SBATCH --job-name=bench
#SBATCH --output=logs/%x-%j.out

set -euo pipefail
cd ~/bench/repo
export PYTHONPATH=~/dad_run/pylib HF_HUB_OFFLINE=1 PYTHONUNBUFFERED=1
PY=~/ANLP/A2/.venv/bin/python
set -a; . ~/dad_run/gemini.env; if [ -f ~/bench/keys.env ]; then . ~/bench/keys.env; fi; set +a
STAGE=${BENCH_STAGE:-run}
ARGS=${BENCH_ARGS:-}
nvidia-smi --query-gpu=index,name --format=csv,noheader
if [ "$STAGE" = dad ]; then exec $PY -u bench/run.py dad $ARGS; fi

# Method B's judge: pinned Ollama in node-local scratch (home quota is nearly full), one server per GPU
OLL=/scratch/$USER/ollama
VER=v0.40.19
if [ ! -x $OLL/bin/ollama ]; then
  mkdir -p $OLL
  curl -fsSL https://github.com/ollama/ollama/releases/download/$VER/ollama-linux-amd64.tar.zst | tar --zstd -x -C $OLL
fi
export OLLAMA_MODELS=$OLL/models OLLAMA_CONTEXT_LENGTH=8192 OLLAMA_NUM_PARALLEL=1 OLLAMA_KEEP_ALIVE=-1
NG=$(nvidia-smi -L | wc -l)
URLS=""
for i in $(seq 0 $((NG - 1))); do
  CUDA_VISIBLE_DEVICES=$i OLLAMA_HOST=127.0.0.1:$((11434 + i)) nohup $OLL/bin/ollama serve > logs/ollama-${SLURM_JOB_ID}-$i.log 2>&1 &
  URLS="$URLS${URLS:+,}http://127.0.0.1:$((11434 + i))/v1"
done
trap 'kill $(jobs -p) 2>/dev/null || true' EXIT
sleep 5
OLLAMA_HOST=127.0.0.1:11434 $OLL/bin/ollama pull qwen2.5-coder:7b > /dev/null
echo "judge model: $(OLLAMA_HOST=127.0.0.1:11434 $OLL/bin/ollama list | grep qwen2.5-coder)"
export BENCH_JUDGE_URLS=$URLS
$PY -u bench/run.py run $ARGS
