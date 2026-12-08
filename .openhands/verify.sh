#!/usr/bin/env bash
set -euo pipefail

echo "==> [verify] uv run ruff check ."
uv run ruff check .

echo "==> [verify] uv run pytest -q"
uv run pytest -q
