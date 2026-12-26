"""Tests for scripts/jjack-guard.py against real jj repos.

The real jjack and the three checks are stubs that record their arguments, so
the tests assert on what would have run. jj-check-wip is the repo's script.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parent.parent / "scripts"
SCRIPT = SCRIPTS / "jjack-guard.py"

pytestmark = pytest.mark.skipif(
    not (shutil.which("jj") and shutil.which("git")), reason="needs jj and git"
)

# Writes to stdout, which the guard must keep away from jjack's.
CHECK = """#!/usr/bin/env bash
echo "noise from {name}"
echo "{name} $*" >>"$LOG"
[[ "$FAIL" != "{name}" ]]
"""

JJACK = """#!/usr/bin/env bash
echo "jjack $*" >>"$LOG"
echo '{"real": true}'
exit "${JJACK_EXIT:-0}"
"""


def executable(path, text):
    path.write_text(text)
    path.chmod(0o755)


class Repo:
    """main@origin, then changes `one` and `two`, each with a bookmark."""

    def __init__(self, tmp_path):
        bindir = tmp_path / "bin"
        bindir.mkdir()
        for name in ["jj-precommit", "jj-check-ac"]:
            executable(bindir / name, CHECK.replace("{name}", name))
        # The real WIP check, behind the same logging.
        executable(
            bindir / "jj-check-wip",
            CHECK.replace("{name}", "jj-check-wip").replace(
                '[[ "$FAIL" != "jj-check-wip" ]]',
                f'exec bash {SCRIPTS / "jj-check-wip.sh"} "$@"',
            ),
        )
        self.jjack = bindir / "real-jjack"
        executable(self.jjack, JJACK)
        self.log = tmp_path / "log"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(
            PATH=f"{bindir}:{self.env['PATH']}",
            LOG=str(self.log),
            FAIL="",
            JJ_CONFIG=str(tmp_path / "jjconfig.toml"),
        )
        (tmp_path / "jjconfig.toml").write_text(
            '[user]\nname = "t"\nemail = "t@example.com"\n'
        )
        remote = tmp_path / "remote.git"
        self.root = tmp_path / "work"
        self.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], tmp_path)
        self.run(["jj", "git", "clone", "--no-colocate", str(remote), str(self.root)], tmp_path)
        self.commit("base")
        self.jj("bookmark", "create", "main", "-r", "@-")
        self.jj("git", "push", "--bookmark", "main")
        self.jj(
            "config", "set", "--repo", 'revset-aliases."trunk()"', "main@origin"
        )
        self.commit("one")
        self.commit("two")

    def run(self, cmd, cwd):
        r = subprocess.run(
            cmd, check=False, cwd=cwd, env=self.env, text=True, capture_output=True
        )
        assert r.returncode == 0, r.stderr
        return r.stdout

    def jj(self, *args):
        return self.run(["jj", *args], self.root)

    def commit(self, name):
        (self.root / name).write_text(name)
        self.jj("commit", "-m", name)
        self.jj("bookmark", "create", name, "-r", "@-")

    def commit_id(self, rev):
        return self.jj("log", "--no-graph", "-r", rev, "-T", "commit_id")

    def stack(self, *entries):
        (self.root / "stack.json").write_text(json.dumps({"prs": list(entries)}))
        return "stack.json"

    def use_precommit(self):
        (self.root / ".pre-commit-config.yaml").write_text("repos: []\n")

    def guard(self, *args, cwd=None, **env):
        self.log.write_text("")
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(self.jjack), *args],
            check=False,
            cwd=cwd or self.root,
            env={**self.env, **env},
            text=True,
            capture_output=True,
        )

    def calls(self):
        return self.log.read_text().splitlines()


@pytest.fixture
def repo(tmp_path):
    return Repo(tmp_path)


def pushed(repo):
    return any(call.startswith("jjack ") for call in repo.calls())


@pytest.mark.parametrize("precommit", [False, True])
def test_wip_in_the_stack_is_refused(repo, precommit):
    if precommit:
        repo.use_precommit()
    repo.jj("describe", "-r", "one", "-m", "WIP: debugging")
    for source in [["-r", "two"], [repo.stack({"tip": "one"}, {"tip": "two"})]]:
        r = repo.guard("submit", *source)
        assert r.returncode == 1, r.stderr
        assert "WIP commit" in r.stderr
        assert not pushed(repo)


def test_wip_above_the_pushed_changes_is_fine(repo):
    repo.commit("three")
    repo.jj("describe", "-r", "three", "-m", "WIP: debugging")
    path = repo.stack({"tip": "one"}, {"tip": "two"})
    assert repo.guard("submit", path).returncode == 0
    assert pushed(repo)


def test_revision_is_checked_from_trunk(repo):
    repo.use_precommit()
    assert repo.guard("submit", "-r", "two").returncode == 0
    assert repo.calls() == [
        "jj-precommit --revset trunk()..(two)",
        "jj-check-ac --revset trunk()..(two)",
        "jj-check-wip trunk()..(two)",
        "jjack submit -r two",
    ]


def test_without_precommit_config_only_wip_is_checked(repo):
    assert repo.guard("submit", "-r", "two").returncode == 0
    assert repo.calls() == ["jj-check-wip trunk()..(two)", "jjack submit -r two"]


@pytest.mark.parametrize(
    "args",
    [
        ["submit", "--revision", "one"],
        ["submit", "--revision=one"],
        ["submit", "-rone"],
        ["--json", "--token", "submit", "submit", "-r", "one"],
        ["--repository=o/r", "submit", "--draft", "-r", "two", "-r", "one"],
        ["submit", "-m", "-r", "-r", "one", "--branch-prefix", "x/"],
    ],
)
def test_spellings_of_the_revision(repo, args):
    r = repo.guard(*args)
    assert r.returncode == 0, r.stderr
    assert repo.calls()[0] == "jj-check-wip trunk()..(one)"


def test_stack_file_uses_the_topmost_unmerged_entry(repo):
    path = repo.stack({"tip": "one"}, {"tip": "two", "merged": True})
    assert repo.guard("submit", path).returncode == 0
    assert repo.calls()[0] == f"jj-check-wip trunk()..({repo.commit_id('one')})"


def test_upto_ends_the_checked_changes(repo):
    path = repo.stack({"tip": "one"}, {"tip": "two"})
    assert repo.guard("submit", path, "--upto", "one").returncode == 0
    assert repo.calls()[0] == f"jj-check-wip trunk()..({repo.commit_id('one')})"


def test_change_id_tip_and_relative_path(repo):
    change = repo.jj("log", "--no-graph", "-r", "two", "-T", "change_id.short()")
    repo.stack({"tip": change})
    sub = repo.root / "sub"
    sub.mkdir()
    r = repo.guard("submit", "../stack.json", cwd=sub)
    assert r.returncode == 0, r.stderr
    assert repo.calls()[0] == f"jj-check-wip trunk()..({repo.commit_id('two')})"


def test_in_a_second_workspace(repo, tmp_path):
    other = tmp_path / "other"
    repo.jj("workspace", "add", "--name", "other", str(other))
    assert not (other / ".git").exists()
    (other / ".pre-commit-config.yaml").write_text("repos: []\n")
    assert repo.guard("submit", "-r", "two", cwd=other).returncode == 0
    assert repo.calls()[0] == "jj-precommit --revset trunk()..(two)"


@pytest.mark.parametrize("name", ["jj-precommit", "jj-check-ac"])
def test_failing_check_blocks_the_push(repo, name):
    repo.use_precommit()
    r = repo.guard("submit", "-r", "two", FAIL=name)
    assert r.returncode == 1
    assert f"{name} failed" in r.stderr
    assert not pushed(repo)


def test_stdout_is_only_jjacks(repo):
    repo.use_precommit()
    r = repo.guard("--json", "submit", "-r", "two")
    assert json.loads(r.stdout) == {"real": True}
    assert "noise from jj-precommit" in r.stderr


def test_refusal_with_json_is_one_document(repo):
    repo.use_precommit()
    r = repo.guard("submit", "-r", "two", "--json", FAIL="jj-check-ac")
    assert r.returncode == 1
    assert json.loads(r.stdout)["error"]["code"] == "guard"


@pytest.mark.parametrize(
    "args",
    [
        ["submit"],
        ["submit", "stack.json", "-r", "two"],
        ["submit", "missing.json"],
        ["submit", "-r", "no-such-bookmark"],
        ["submit", "-r=two"],  # commander reads the revision "=two"
        ["submit", "--new-option", "-r", "two"],
        ["--new-option", "x", "submit", "-r", "two"],
    ],
)
def test_refuses_when_the_revset_is_unclear(repo, args):
    repo.stack({"tip": "two"})
    r = repo.guard(*args)
    assert r.returncode == 1, r.stderr
    assert not pushed(repo)


@pytest.mark.parametrize("tip", ["nope", "all()", "one@origin", "@"])
def test_refuses_a_tip_that_is_not_a_bookmark_or_change(repo, tip):
    r = repo.guard("submit", repo.stack({"tip": tip}))
    assert r.returncode == 1
    assert not pushed(repo)


@pytest.mark.parametrize(
    "args",
    [
        ["submit", "-r", "two", "--dry-run"],
        ["submit", "--dry-run", "stack.json"],
        ["submit", "--help"],
        ["submit", "-r", "two", "-h"],
        ["help", "submit"],
        ["--version"],
        ["status", "stack.json"],
        ["land", "-r", "two"],
        ["sync", "--dry-run", "-r", "two"],
    ],
)
def test_passes_through_without_checks(repo, args):
    repo.use_precommit()
    r = repo.guard(*args, JJACK_EXIT="2")
    assert r.returncode == 2
    assert repo.calls() == ["jjack " + " ".join(args)]


@pytest.mark.parametrize("flag", ["--dry-run", "--help"])
def test_a_message_that_looks_like_a_flag_is_a_real_submit(repo, flag):
    assert repo.guard("submit", "-m", flag, "-r", "two").returncode == 0
    assert repo.calls()[0] == "jj-check-wip trunk()..(two)"
