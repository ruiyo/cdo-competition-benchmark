#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python3 tools/prepare.py
python3 tools/audit.py
python3 tools/build.py
python3 tools/run_validation.py "$@"
