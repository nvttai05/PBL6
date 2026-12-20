#!/bin/sh
set -eu
root=$1
export ROBONOSE_PRODUCT_CONFIG=$2
release=$(readlink -f "$root/current")
test "$(dirname "$release")" = "$root/releases"
test -s "$release/release.json"
export ROBONOSE_RELEASE_ID=${release##*/}
export ROBONOSE_PRODUCT_SIMULATION=0 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONUNBUFFERED=1
cd "$release"
exec "$release/.venv/bin/python" -m product.backend.cli serve
