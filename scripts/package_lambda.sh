#!/usr/bin/env bash
set -euo pipefail

OUT="${1:-lambda_deployment.zip}"
rm -f "$OUT"
zip -r "$OUT" lambda_function.py climate.py data/climate_baselines.csv
echo "Created $OUT (Python 3.12 stdlib-only AWS Lambda package)."
