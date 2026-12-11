#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# The one quality check for this repo. blockhead's pre-deliver gate runs exactly this
# ([gate.full] in blockhead.toml), so green here means green at the gate.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> ruff check"
uv run --locked ruff check .

echo "==> ruff format --check"
uv run --locked ruff format --check .

echo "==> pytest"
# Exit 5 means no tests were collected: fine until the first test lands.
status=0
uv run --locked pytest -q || status=$?
if [ "$status" -ne 0 ] && [ "$status" -ne 5 ]; then
  exit "$status"
fi
