#!/usr/bin/env bash
# Run the recipe tests for every package built into this directory.
set -euo pipefail

shopt -s nullglob
packages=(skia-python-*.conda)
if [ ${#packages[@]} -eq 0 ]; then
    echo "no skia-python-*.conda found; run 'pixi run build <platform>' first" >&2
    exit 1
fi

for package in "${packages[@]}"; do
    echo "==> testing ${package}"
    rattler-build test -p "${package}" -c conda-forge
done
