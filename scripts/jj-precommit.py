#!/usr/bin/env python3
"""jj-precommit: run pre-commit on the files changed in a jj workspace.

Problem: pre-commit looks for .git by walking up from cwd, which in a jj
workspace leads to the repo root rather than the workspace. Hooks then see the
root checkout's files and index, not the workspace's.

Solution: point GIT_DIR at the repo's backing git store (`jj git root`, which
also covers non-colocated repos) and let git default the work tree to cwd, the
workspace root. Changed files are passed explicitly via --files. The store's
own index belongs to the root checkout, so hooks that run `git ls-files` or
`git diff` themselves would see the wrong tree; GIT_INDEX_FILE therefore
points at a temporary index filled from @ (jj snapshots the working copy into
@ first), and the shared index is never read or written.

GIT_WORK_TREE is deliberately never set (and removed if inherited): it is
process-wide and leaks into hook subprocesses (e.g. a hook's env-install step
doing its own unrelated `git clone`), where git misreads it as "destination
already checked out" and fails. GIT_DIR alone does not have that problem.

If jj reports no git store, a throwaway empty one satisfies pre-commit's need
for a git root; the index is then empty.

Usage:
    jj-precommit                     # diff vs trunk (branch changes + working copy)
    jj-precommit --working           # working copy changes only
    jj-precommit --revset <revset>   # diff against an explicit revset
    jj-precommit -- <hook>           # run a specific hook
Any other argument is passed through to `pre-commit run`.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_REVSET = "trunk()..@"


class Fatal(Exception):
    """A failure to report on stderr and exit non-zero."""


@dataclass
class Options:
    revset: str = DEFAULT_REVSET
    working_only: bool = False
    extra_args: list[str] = field(default_factory=list)


def parse_args(argv: list[str]) -> Options:
    opts = Options()
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--working":
            opts.working_only = True
        elif arg == "--revset":
            if i + 1 >= len(argv):
                raise Fatal("--revset needs a value")
            opts.revset = argv[i + 1]
            i += 1
        elif arg == "--":
            opts.extra_args += argv[i + 1 :]
            break
        else:
            opts.extra_args.append(arg)
        i += 1
    if opts.working_only:  # --working overrides any --revset
        opts.revset = "@"
    return opts


def capture(cmd: list[str], *, env: dict[str, str] | None = None) -> str:
    """Run cmd and return stdout; raise Fatal carrying stderr on failure."""
    try:
        r = subprocess.run(cmd, check=False, capture_output=True, text=True, env=env)
    except FileNotFoundError:
        raise Fatal(f"{cmd[0]}: command not found") from None
    if r.returncode != 0:
        raise Fatal(r.stderr.strip() or f"{' '.join(cmd)} failed ({r.returncode})")
    return r.stdout


def changed_files(revset: str) -> list[str]:
    """Existing files touched by revset, relative to the cwd (the workspace root).

    --name-only prints one path per line, keeps names with spaces intact and
    lists the new path for renames. A bad revset raises instead of reading as
    "no changes". Deleted files are dropped: pre-commit rejects missing paths.
    """
    out = capture(["jj", "diff", "--no-pager", "--name-only", "-r", revset])
    paths = [line for line in out.splitlines() if line]
    return [p for p in paths if os.path.lexists(p)]


def git_environment(scratch: Path) -> dict[str, str]:
    """Environment giving git/pre-commit the workspace's tree, not the root's."""
    env = {k: v for k, v in os.environ.items() if k != "GIT_WORK_TREE"}
    env["GIT_INDEX_FILE"] = str(scratch / "index")
    try:
        git_dir = Path(capture(["jj", "git", "root"]).strip()).resolve()
    except Fatal:
        # No usable git store: no commits, so the index stays empty.
        git_dir = scratch / "repo" / ".git"
        capture(["git", "init", "-q", str(scratch / "repo")])
        env["GIT_DIR"] = str(git_dir)
        return env
    env["GIT_DIR"] = str(git_dir)
    # @ is jj's snapshot of the workspace. A read-tree failure must surface:
    # hooks would otherwise silently see an empty tree.
    head = capture(
        ["jj", "log", "--no-pager", "-r", "@", "--no-graph", "-T", "commit_id"]
    )
    capture(["git", "read-tree", head.strip()], env=env)
    return env


def run(argv: list[str]) -> int:
    opts = parse_args(argv)
    try:
        root = capture(["jj", "root"]).strip()
    except Fatal:
        raise Fatal("Not in a jj repo") from None
    # jj prints paths relative to cwd and pre-commit wants them relative to the
    # work tree, so everything runs from the workspace root.
    os.chdir(root)

    files = changed_files(opts.revset)
    if not files:
        print(f"jj-precommit: no changed files in {opts.revset}", file=sys.stderr)
        return 0
    print(
        f"jj-precommit: checking {len(files)} file(s) from {opts.revset}",
        file=sys.stderr,
    )

    with tempfile.TemporaryDirectory(prefix="jj-precommit-") as scratch:
        env = git_environment(Path(scratch))
        try:
            return subprocess.run(
                ["pre-commit", "run", "--files", *files, *opts.extra_args],
                check=False,
                env=env,
            ).returncode
        except FileNotFoundError:
            raise Fatal("pre-commit: command not found") from None


def main() -> int:
    try:
        return run(sys.argv[1:])
    except Fatal as e:
        print(f"jj-precommit: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
