#!/bin/sh
# Creates the Python environment. On an exFAT drive macOS writes ._* files next to
# extracted files, which makes uv fail to install ruff. This keeps the environment in
# ~/.cache and links .venv to it, so every "uv run ..." command works unchanged.
set -eu
cd "$(dirname "$0")/.."
target="${UMAMAP_VENV:-$HOME/.cache/umamap/venv}"
if [ -d .venv ] && [ ! -L .venv ]; then rm -rf .venv; fi
UV_PROJECT_ENVIRONMENT="$target" uv sync
ln -sfn "$target" .venv
uv run python -c "import umamap; print('umamap', umamap.__version__, 'ready')"
