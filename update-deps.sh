#!/usr/bin/env bash
set -euo pipefail

repo_root=$(git rev-parse --show-toplevel)
cd "$repo_root"

# update-pins.py streams colmena output to the terminal but keeps no copy. When
# a bump breaks the build, that output is the only record of what failed, so
# keep it on disk: a stop leaves the log of the round that broke.
log_dir="${TMPDIR:-/tmp}/update-pins-logs/$(date +%Y%m%dT%H%M%S)"
mkdir -p "$log_dir"
echo "==> Build logs: $log_dir"

scripts/update-pins.py --capture-logs "$log_dir"
# c8ctl publishes alpha-only tags, so the default "stable" lookup finds nothing.
nixpkgs=$(nix eval --raw --impure --expr "(import ./npins).nixpkgs")
nix shell --impure --expr "(import $nixpkgs {}).nix-update" -c \
  nix-update -f packages.nix c8ctl --version=unstable --version-regex '^v(.*)$'
apps/claude-code/update.sh
