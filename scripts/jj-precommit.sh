#!/usr/bin/env bash
# jj-precommit: Run pre-commit on files changed in a jj workspace.
#
# Problem: pre-commit traverses up looking for .git, which in a jj workspace
# points to the REPO root rather than the workspace. Hooks then run against the
# repo root's working copy, not the workspace's files.
#
# Solution: point GIT_DIR at the repo's backing git store (`jj git root`, which
# also covers non-colocated repos) and let git default the work tree to cwd,
# i.e. the workspace root. Changed files are passed explicitly via --files.
# The store's own index belongs to the repo root checkout, so hooks that run
# `git ls-files`/`git diff` themselves would see the wrong tree. GIT_INDEX_FILE
# therefore points at a temporary index filled from @ (jj snapshots the working
# copy into @ first), so the shared index is never read or written.
# Deliberately NOT setting GIT_WORK_TREE: it's process-wide and leaks into hook
# subprocesses (e.g. a hook's env-install step doing its own unrelated
# `git clone`), where git misinterprets it as "destination already checked
# out" and fails. GIT_DIR alone doesn't have that problem.
#
# Usage:
#   jj-precommit                     # diff vs trunk (all branch changes + working copy)
#   jj-precommit --working           # working copy changes only
#   jj-precommit --revset <revset>   # diff against an explicit revset
#   jj-precommit -- <hook>           # run a specific hook
set -euo pipefail

WORKING_ONLY=0
REVSET="trunk()..@"
EXTRA_ARGS=()

while [[ $# -gt 0 ]]; do
  case "$1" in
    --working) WORKING_ONLY=1; shift ;;
    --revset) REVSET="$2"; shift 2 ;;
    --) shift; EXTRA_ARGS+=("$@"); break ;;
    *) EXTRA_ARGS+=("$1"); shift ;;
  esac
done

# Workspace root (where .jj lives for this workspace). Everything below runs
# from there: jj prints paths relative to cwd, and pre-commit wants them
# relative to the work tree.
WORKSPACE_ROOT=$(jj root 2>/dev/null) || { echo "Not in a jj repo" >&2; exit 1; }
cd "$WORKSPACE_ROOT"

# --working overrides any --revset
if [[ $WORKING_ONLY -eq 1 ]]; then
  REVSET="@"
fi

# Captured first (not via process substitution) so a bad revset fails loudly
# instead of reading as "no changed files". --name-only is one path per line
# and keeps names with spaces intact; renames list the new path.
CHANGED_OUT=$(jj diff --no-pager --name-only -r "$REVSET")

# Deleted files have nothing to check; pre-commit would reject the missing path.
CHANGED=()
while IFS= read -r f; do
  [[ -n "$f" && ( -e "$f" || -L "$f" ) ]] && CHANGED+=("$f")
done <<<"$CHANGED_OUT"

if [[ ${#CHANGED[@]} -eq 0 ]]; then
  echo "jj-precommit: no changed files in ${REVSET}" >&2
  exit 0
fi

echo "jj-precommit: checking ${#CHANGED[@]} file(s) from ${REVSET}" >&2

_tmpdir=$(mktemp -d)
trap 'rm -rf "$_tmpdir"' EXIT

# Backing git store; absolute so it survives hooks that change directory.
_head=
if GIT_DIR=$(jj git root 2>/dev/null) && [[ -n "$GIT_DIR" ]]; then
  GIT_DIR=$(cd "$GIT_DIR" && pwd -P)
  _head=$(jj log --no-pager -r @ --no-graph -T commit_id)
else
  # No usable git store: a throwaway one satisfies pre-commit's need for a git
  # root. It has no commits, so the index below stays empty.
  git init -q "$_tmpdir/repo"
  GIT_DIR="$_tmpdir/repo/.git"
fi

# Index = @'s tree, which jj just snapshotted from the workspace. A read-tree
# failure must not be swallowed: hooks would silently see an empty tree. @'s id
# is read before GIT_DIR is exported so jj itself never sees it.
export GIT_DIR GIT_INDEX_FILE="$_tmpdir/index"
if [[ -n "$_head" ]]; then
  git read-tree "$_head"
fi

# Not exec: the EXIT trap must run to remove the temporary index.
pre-commit run --files "${CHANGED[@]}" "${EXTRA_ARGS[@]}"
