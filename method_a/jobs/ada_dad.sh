#!/bin/bash
# DAD pipeline on Ada. Default stage: SLM detectors only. Full run: sbatch --export=ALL,DAD_STAGE=all
# Gemini credentials (stage all/check) come from ~/dad_run/gemini.env (chmod 600), never echoed.
# Vertex on/off: GOOGLE_GENAI_USE_VERTEXAI=true|false in that file (see run_dad.py docstring).
#SBATCH -A research
#SBATCH -p u22
#SBATCH --qos=medium
#SBATCH -c 10
#SBATCH --gres=gpu:1
#SBATCH --mem-per-cpu=2900M
#SBATCH --time=08:00:00
#SBATCH --job-name=dad
#SBATCH --output=logs/%x-%j.out

set -euo pipefail
cd ~/dad_run/repo/method_a
export PYTHONPATH=~/dad_run/pylib HF_HUB_OFFLINE=1 PYTHONUNBUFFERED=1
export DAD_STAGE=${DAD_STAGE:-detect} DAD_ART=${DAD_ART:-$HOME/dad_run/artifacts}
if [ -f ~/dad_run/gemini.env ]; then set -a; . ~/dad_run/gemini.env; set +a; fi
nvidia-smi --query-gpu=name,driver_version --format=csv,noheader || echo "no GPU (fine for DAD_STAGE=all once DET_slm.json exists)"
curl -s -o /dev/null -m 10 -w "gemini endpoint HTTP %{http_code}\n" https://generativelanguage.googleapis.com/ || echo "gemini endpoint unreachable from $(hostname)"
~/ANLP/A2/.venv/bin/python -u run_dad.py
