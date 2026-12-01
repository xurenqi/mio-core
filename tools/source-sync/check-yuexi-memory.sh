#!/usr/bin/env bash
set -euo pipefail
# Run from a checkout with Python 3.12, tiktoken and AgentScope 2.0.4.post1.
repo=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
rev=$(git -C "$repo" rev-parse --verify "${1:-HEAD}^{commit}")
python_bin=$(command -v "${PYTHON_BIN:-python3}")
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
base=deployment/yuexi-production-20261128
delta=deployment/tencent-yuexi-20261201
git -C "$repo" archive "$rev" "$base" "$delta" tests/integration/l32_planner_contract.py | tar -xf - -C "$temp"
(cd "$temp/$delta" && sha256sum -c SHA256SUMS)
mkdir -p "$temp/tencent/reme"
cp -R "$temp/$base/." "$temp/tencent/reme"
cp -R "$temp/$delta/reme/." "$temp/tencent/reme"
cp "$temp/$delta/service.py" "$temp/tencent/"
test_file=$temp/tests/integration/l32_planner_contract.py
cd "$temp"
export PYTHONDONTWRITEBYTECODE=1
PYTHONPATH="$temp/$base" "$python_bin" "$test_file" sites
PYTHONPATH="$temp/tencent/reme" "$python_bin" "$test_file" tencent
PYTHONPATH="$temp/tencent/reme" "$python_bin" "$temp/tencent/reme/test_long_action_budget.py"
printf 'Verified Git source %s\n' "$rev"
