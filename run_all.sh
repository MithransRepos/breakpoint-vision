#!/bin/sh
# One-command replication. Usage: sh run_all.sh [model ...]
# With no arguments it uses the built-in simulated models (no API keys needed)
# and writes to ./demo_out so the committed real results are left untouched.
set -e
if [ "$#" -eq 0 ]; then
  MODELS="mock:sim-strong mock:sim-weak"; OUT=demo_out
else
  MODELS="$*"; OUT=.
fi
python -m unittest discover -s tests
python -m vtf.mutate --per-family 20
python -m vtf.dataset --out "$OUT/dataset" --seed 2026 --levels 6 --per-level 5
python -m vtf.evaluate --dataset "$OUT/dataset" --runs "$OUT/runs" --models $MODELS
python -m vtf.adaptive --runs "$OUT/runs" --work "$OUT/dataset/adaptive" --models $MODELS
python -m vtf.report --dataset "$OUT/dataset" --runs "$OUT/runs" --out "$OUT/report"
