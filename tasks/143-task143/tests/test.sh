#!/bin/sh
set -eu
APP="${APP:-/app}"
TESTS="${TESTS:-/tests}"
export CCB_CASE_ID="case-06-path-identity"
set +e
python3 "$TESTS/verify.py" "$APP/final"
code=$?
set -e
# Numeric ENV_INVALID/infra stays unscored; PASS/FAIL get dual rewards.
if [ "$code" -eq 2 ]; then
  exit 2
fi
exec python3 "$TESTS/dual_overlay.py"
