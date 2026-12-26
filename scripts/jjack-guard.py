#!/usr/bin/env python3
"""jjack-guard: run the `jj push` checks before `jjack submit` pushes.

`jjack submit` pushes with git directly, so the checks in the `jj push` alias
(home-manager/baseline.nix) never see it. This runs them over what is about to
be pushed and then execs the real jjack:

    jj-precommit, jj-check-ac   when the workspace root has .pre-commit-config.yaml
    jj-check-wip                always: WIP changes must never leave the machine

Every other command, and a `submit` that pushes nothing (--dry-run, --help), is
passed through untouched. A `submit` whose pushed changes can't be worked out
is refused.

Usage: jjack-guard.py REAL_JJACK [ARGS...]

The argument parsing follows jjack's src/cli.ts as commander reads it: first
the global options are taken from anywhere on the line, then the command parses
what is left. So in `submit -m --dry-run f` the message is "--dry-run" and the
submit is real.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

HELP = {"-h", "--help"}
# Option name -> attribute, or None for one whose value the guard ignores.
GLOBAL_VALUES = {"--token": None, "--repository": None, "--branch-prefix": None}
GLOBAL_FLAGS = {"--json": "json", "-V": "version", "--version": "version"}
SUBMIT_VALUES = {
    "-r": "revision",
    "--revision": "revision",
    "--upto": "upto",
    "-m": None,
    "--message": None,
}
SUBMIT_FLAGS = {
    "--dry-run": "dry_run",
    "--draft": None,
    "--overwrite-github": None,
    "--discard-remote-changes": None,
}


class Refused(Exception):
    """A reason not to let jjack push."""


@dataclass
class Parsed:
    opts: dict[str, object] = field(default_factory=dict)
    operands: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)


def parse_options(
    args: list[str], values: dict[str, str | None], flags: dict[str, str | None]
) -> Parsed:
    """One pass of commander's parseOptions for the given options.

    Options of this pass are consumed wherever they are. From the first unknown
    option on, everything else is left in `unknown` for the next pass.
    """
    parsed = Parsed()
    dest = parsed.operands
    pending = list(args)
    while pending:
        arg = pending.pop(0)
        if arg == "--":
            if dest is parsed.unknown:
                dest.append(arg)
            dest.extend(pending)
            break
        if len(arg) > 1 and arg.startswith("-"):
            name, value = arg, None
            short = arg[:2]
            if arg.startswith("--") and "=" in arg:
                head, _, tail = arg.partition("=")
                if head in values:
                    name, value = head, tail
            elif not arg.startswith("--") and len(arg) > 2:
                if short in values:  # -rREV; note that -r=x means the revision "=x"
                    name, value = short, arg[2:]
                elif short in flags:
                    name = short
                    pending.insert(0, "-" + arg[2:])
            if name in values:
                if value is None:
                    # A missing value is a usage error: jjack runs nothing.
                    if not pending:
                        parsed.opts["usage_error"] = True
                        break
                    value = pending.pop(0)
                if values[name]:
                    parsed.opts[values[name]] = value
                continue
            if name in flags:
                if flags[name]:
                    parsed.opts[flags[name]] = True
                continue
            dest = parsed.unknown
        dest.append(arg)
    return parsed


@dataclass
class Submit:
    """A `submit` that would push."""

    path: str | None
    revision: str | None
    upto: str | None


def parse_submit(argv: list[str]) -> Submit | None:
    """The pushing submit that argv asks for, or None if it pushes nothing."""
    program = parse_options(argv, GLOBAL_VALUES, GLOBAL_FLAGS)
    if "usage_error" in program.opts or "version" in program.opts:
        return None
    if not program.operands:
        # jjack rejects an option it doesn't know before the command. A newer
        # one might not, so don't let a submit slip through behind one.
        if "submit" in program.unknown and not HELP & set(program.unknown):
            raise Refused(f"unknown option before the command: {program.unknown[0]}")
        return None
    command, *operands = program.operands
    if command != "submit":
        return None
    sub = parse_options(program.unknown, SUBMIT_VALUES, SUBMIT_FLAGS)
    if "usage_error" in sub.opts or "dry_run" in sub.opts or HELP & set(sub.unknown):
        return None
    if sub.unknown:
        raise Refused(f"unknown submit option: {sub.unknown[0]}")
    paths = operands + sub.operands
    revision = sub.opts.get("revision")
    if len(paths) + (revision is not None) != 1:
        raise Refused("pass exactly one of a stack file or -r <revision>")
    return Submit(
        path=paths[0] if paths else None,
        revision=revision,
        upto=sub.opts.get("upto"),
    )


def jj(*args: str) -> str:
    try:
        r = subprocess.run(
            ["jj", "--no-pager", "--color=never", *args],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        raise Refused("jj: command not found") from None
    if r.returncode != 0:
        raise Refused(r.stderr.strip() or f"jj {args[0]} failed ({r.returncode})")
    return r.stdout


def commits(revset: str) -> list[str]:
    return jj("log", "--no-graph", "-r", revset, "-T", 'commit_id ++ "\\n"').split()


def top_tip(path: str, upto: str | None) -> str | None:
    """The tip of the topmost entry that submit would push, or None."""
    try:
        entries = json.loads(Path(path).read_text())["prs"]
        tips = [entry["tip"] for entry in entries]
        if upto is not None:
            entries = entries[: tips.index(upto) + 1]
            if entries[-1].get("merged"):
                raise Refused(f"the entry '{upto}' has merged already")
        active = [entry["tip"] for entry in entries if not entry.get("merged")]
        if active and not isinstance(active[-1], str):
            raise TypeError("`tip` is not a string")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise Refused(f"can't read the stack file {path}: {e!r}") from None
    return active[-1] if active else None


def resolve_tip(tip: str) -> str:
    """The one commit a stack file's tip names, looked up as jjack does: a
    local bookmark, else a change ID. Never evaluated as a revset."""
    if "@" in tip:
        raise Refused(f"the tip '{tip}' is not a local bookmark or a change ID")
    quoted = tip.replace("\\", "\\\\").replace('"', '\\"')
    found = commits(f'bookmarks(exact:"{quoted}")')
    if not found and re.fullmatch("[k-z]+", tip):
        found = commits(f"change_id({tip})")
    if len(found) != 1:
        raise Refused(f"the tip '{tip}' names {len(found)} commits, not one")
    return found[0]


def check(submit: Submit) -> None:
    """Run the push checks over trunk()..<top of what submit pushes>."""
    root = Path(jj("root").strip())
    if submit.revision is not None:
        top = submit.revision
    else:
        tip = top_tip(submit.path, submit.upto)
        if tip is None:  # every entry has merged: nothing is pushed
            return
        top = resolve_tip(tip)
    revset = f"trunk()..({top})"
    # jj-check-wip reads a failing `jj log` as "nothing found".
    commits(revset)

    checks = [["jj-check-wip", revset]]
    if (root / ".pre-commit-config.yaml").is_file():
        checks = [
            ["jj-precommit", "--revset", revset],
            ["jj-check-ac", "--revset", revset],
            *checks,
        ]
    print(f"jjack-guard: checking {revset} before pushing", file=sys.stderr)
    for cmd in checks:
        try:
            # stdout is jjack's: with --json it holds one JSON document.
            code = subprocess.run(
                cmd, check=False, cwd=root, stdout=sys.stderr
            ).returncode
        except FileNotFoundError:
            raise Refused(f"{cmd[0]}: command not found") from None
        if code != 0:
            raise Refused(f"{cmd[0]} failed")


def main(argv: list[str]) -> int:
    real, *args = argv
    try:
        submit = parse_submit(args)
        if submit is not None:
            check(submit)
    except Refused as e:
        message = f"Not submitting: {e}"
        print(f"jjack-guard: {message}", file=sys.stderr)
        if "json" in parse_options(args, GLOBAL_VALUES, GLOBAL_FLAGS).opts:
            error = {"code": "guard", "message": message}
            document = {"ok": False, "command": "submit", "error": error}
            print(json.dumps({**document, "warnings": []}, indent=2))
        return 1
    except KeyboardInterrupt:
        return 130
    sys.stderr.flush()
    os.execv(real, [real, *args])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
