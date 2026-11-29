#!/bin/bash
# Fetch the DevBench Python projects used by the benchmark (pinned commit) into projects/devbench/.
# Not vendored in git: run this once per machine.
set -euo pipefail
COMMIT=bb593c1f9c535ff0dde0c9f4807d58c9566c3a6c
PROJECTS="hone readtime particle-swarm-optimization"
cd "$(dirname "$0")"
[ -d devbench ] && { echo "projects/devbench exists"; exit 0; }
tmp=$(mktemp -d)
git clone -q --filter=blob:none --no-checkout https://github.com/open-compass/DevBench "$tmp"
git -C "$tmp" sparse-checkout set --no-cone $(for p in $PROJECTS; do echo "/benchmark_data/python/$p/"; done)
git -C "$tmp" checkout -q "$COMMIT"
mkdir devbench
for p in $PROJECTS; do cp -r "$tmp/benchmark_data/python/$p" devbench/; done
rm -rf "$tmp"
echo "fetched: $PROJECTS (DevBench $COMMIT)"
