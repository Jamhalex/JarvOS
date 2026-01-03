#!/usr/bin/env bash
set -euo pipefail

branch=$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo "unknown")
tag=$(git describe --tags --abbrev=0 2>/dev/null || echo "none")

printf "Branch: %s\n" "$branch"
printf "Last tag: %s\n" "$tag"

if [[ "$branch" == "release/mvp-openhouse" ]]; then
  printf "WARNING: frozen branch (MVP). Use hotfix/<name> for changes.\n"
fi
