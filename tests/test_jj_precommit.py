"""Tests for scripts/jj-precommit.py against real jj repos and a stub pre-commit.

The stub records what pre-commit would have seen (args, cwd, git env, and the
tree `git ls-files` reports) so the tests assert on behaviour, not on the
script's text.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "jj-precommit.py"

pytestmark = pytest.mark.skipif(
    not (shutil.which("jj") and shutil.which("git")), reason="needs jj and git"
)

STUB = """#!/usr/bin/env bash
python3 - "$@" <<'PY'
import json, os, subprocess, sys
ls = subprocess.run(["git", "ls-files"], capture_output=True, text=True)
json.dump({
    "args": sys.argv[1:],
    "cwd": os.getcwd(),
    "git_dir": os.environ.get("GIT_DIR"),
    "index": os.environ.get("GIT_INDEX_FILE"),
    "work_tree": os.environ.get("GIT_WORK_TREE"),
    "ls_files": ls.stdout.splitlines(),
}, open(os.environ["STUB_OUT"], "w"))
PY
exit "${STUB_EXIT:-0}"
"""


@pytest.fixture
def env(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    stub = bindir / "pre-commit"
    stub.write_text(STUB)
    stub.chmod(0o755)
    e = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    e["PATH"] = f"{bindir}:{e['PATH']}"
    e["STUB_OUT"] = str(tmp_path / "out.json")
    e["JJ_CONFIG"] = str(tmp_path / "jjconfig.toml")
    (tmp_path / "jjconfig.toml").write_text(
        '[user]\nname = "t"\nemail = "t@example.com"\n'
    )
    return e


def run(cmd, cwd, env, **kw):
    return subprocess.run(
        cmd, check=False, cwd=cwd, env=env, text=True, capture_output=True, **kw
    )


def jj(cwd, env, *args):
    r = run(["jj", *args], cwd, env)
    assert r.returncode == 0, r.stderr
    return r.stdout


def precommit(cwd, env, *args, **extra):
    return run([sys.executable, str(SCRIPT), *args], cwd, {**env, **extra})


def seen(env):
    return json.loads(Path(env["STUB_OUT"]).read_text())


def write(root, rel, text="x\n"):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


@pytest.fixture
def repo(tmp_path, env):
    r = tmp_path / "repo"
    jj(tmp_path, env, "git", "init", "--colocate", str(r))
    write(r, "base.txt")
    jj(r, env, "commit", "-m", "base")
    return r


def test_checks_changed_file_and_exports_index_of_at(repo, env):
    write(repo, "new.txt")
    r = precommit(repo, env, "--working")
    assert r.returncode == 0, r.stderr
    s = seen(env)
    assert s["args"] == ["run", "--files", "new.txt"]
    assert s["ls_files"] == ["base.txt", "new.txt"]
    assert s["work_tree"] is None
    assert not os.path.exists(s["index"]), "temporary index must be cleaned up"


def test_workspace_sees_its_own_tree_not_the_root_checkout(repo, env, tmp_path):
    # The reported bug: file exists only in the secondary workspace.
    ws = tmp_path / "ws"
    jj(repo, env, "workspace", "add", str(ws))
    write(ws, "only-in-ws.txt")
    root_index = repo / ".git" / "index"
    before = root_index.read_bytes() if root_index.exists() else None
    r = precommit(ws, env, "--working")
    assert r.returncode == 0, r.stderr
    s = seen(env)
    assert "only-in-ws.txt" in s["ls_files"]
    assert Path(s["cwd"]).resolve() == ws.resolve()
    after = root_index.read_bytes() if root_index.exists() else None
    assert before == after, "shared index must not be touched"


def test_workspace_nested_inside_repo_dir(repo, env):
    ws = repo / ".workspace" / "feat"
    ws.parent.mkdir()
    jj(repo, env, "workspace", "add", str(ws))
    write(ws, "nested.txt")
    r = precommit(ws, env, "--working")
    assert r.returncode == 0, r.stderr
    s = seen(env)
    assert s["args"][-1] == "nested.txt"
    assert "nested.txt" in s["ls_files"]
    assert Path(s["cwd"]).resolve() == ws.resolve()


def test_non_colocated_repo_gets_real_tree(tmp_path, env):
    r0 = tmp_path / "nc"
    jj(tmp_path, env, "git", "init", str(r0))
    write(r0, "a.txt")
    jj(r0, env, "commit", "-m", "a")
    write(r0, "b.txt")
    r = precommit(r0, env, "--working")
    assert r.returncode == 0, r.stderr
    assert seen(env)["ls_files"] == ["a.txt", "b.txt"]


def test_names_with_spaces_stay_one_argument(repo, env):
    write(repo, "dir/sp ace.txt")
    r = precommit(repo, env, "--working")
    assert r.returncode == 0, r.stderr
    assert seen(env)["args"] == ["run", "--files", "dir/sp ace.txt"]


def test_subdirectory_invocation_uses_root_relative_paths(repo, env):
    write(repo, "sub/f.txt")
    r = precommit(repo / "sub", env, "--working")
    assert r.returncode == 0, r.stderr
    s = seen(env)
    assert s["args"] == ["run", "--files", "sub/f.txt"]
    assert Path(s["cwd"]).resolve() == repo.resolve()


def test_deleted_files_are_skipped(repo, env):
    write(repo, "keep.txt")
    (repo / "base.txt").unlink()
    r = precommit(repo, env, "--working")
    assert r.returncode == 0, r.stderr
    assert seen(env)["args"] == ["run", "--files", "keep.txt"]


def test_only_deletions_means_nothing_to_check(repo, env):
    (repo / "base.txt").unlink()
    r = precommit(repo, env, "--working")
    assert r.returncode == 0
    assert "no changed files" in r.stderr
    assert not Path(env["STUB_OUT"]).exists()


def test_rename_checks_new_path(repo, env):
    (repo / "base.txt").rename(repo / "renamed.txt")
    r = precommit(repo, env, "--working")
    assert r.returncode == 0, r.stderr
    assert seen(env)["args"] == ["run", "--files", "renamed.txt"]


def test_default_revset_covers_branch_commits(repo, env):
    jj(repo, env, "bookmark", "create", "main", "-r", "@-")
    with open(env["JJ_CONFIG"], "a") as f:
        f.write('[revset-aliases]\n"trunk()" = "main"\n')
    write(repo, "c1.txt")
    jj(repo, env, "commit", "-m", "c1")
    write(repo, "c2.txt")
    r = precommit(repo, env)
    assert r.returncode == 0, r.stderr
    assert sorted(seen(env)["args"][2:]) == ["c1.txt", "c2.txt"]


def test_bad_revset_fails_loudly(repo, env):
    r = precommit(repo, env, "--revset", "no_such_thing_xyz")
    assert r.returncode != 0
    assert not Path(env["STUB_OUT"]).exists()


def test_extra_args_pass_through(repo, env):
    write(repo, "n.txt")
    r = precommit(repo, env, "--working", "--", "some-hook")
    assert r.returncode == 0, r.stderr
    assert seen(env)["args"] == ["run", "--files", "n.txt", "some-hook"]


def test_pre_commit_failure_status_propagates(repo, env):
    write(repo, "n.txt")
    r = precommit(repo, env, "--working", STUB_EXIT="3")
    assert r.returncode == 3


def test_outside_a_jj_repo(tmp_path, env):
    r = precommit(tmp_path, env, "--working")
    assert r.returncode != 0
    assert "Not in a jj repo" in r.stderr


def test_ambient_git_env_does_not_leak_in(repo, env, tmp_path):
    write(repo, "n.txt")
    bogus = {"GIT_DIR": str(tmp_path / "nope"), "GIT_INDEX_FILE": str(tmp_path / "x")}
    r = precommit(repo, env, "--working", **bogus)
    assert r.returncode == 0, r.stderr
    assert seen(env)["ls_files"] == ["base.txt", "n.txt"]


def test_inherited_git_work_tree_is_removed(repo, env, tmp_path):
    write(repo, "n.txt")
    r = precommit(repo, env, "--working", GIT_WORK_TREE=str(tmp_path))
    assert r.returncode == 0, r.stderr
    assert seen(env)["work_tree"] is None


def test_revset_without_value_is_an_error(repo, env):
    r = precommit(repo, env, "--revset")
    assert r.returncode != 0
    assert "--revset needs a value" in r.stderr


def test_missing_pre_commit_is_reported(repo, env, tmp_path):
    write(repo, "n.txt")
    bare = tmp_path / "bare-bin"
    bare.mkdir()
    for tool in ("jj", "git"):
        (bare / tool).symlink_to(shutil.which(tool))
    r = precommit(repo, env, "--working", PATH=str(bare))
    assert r.returncode != 0
    assert "pre-commit: command not found" in r.stderr
