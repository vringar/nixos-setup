---
name: stacked-prs
description: Use when planning a change that is bigger than one review, splitting a big or mixed change into reviewable pull requests, opening several PRs that depend on each other, or updating, landing or closing a stack of PRs. Covers what a reviewable PR is, how to slice before and after writing the code, and our rules for the jjack CLI.
---

# /stacked-prs — small, reviewable PRs

A reviewer can check one idea properly. Given five at once, they skim. Slice
the work so that each PR can be read, tested and reverted by itself.

A change that already is one idea is one PR. Skip the rest and open it.

## What a reviewable PR is

- **One idea**, stated in one sentence without "and".
- **It stands alone.** It builds and passes the tests without the PRs above it,
  because they may land days later or never.
- **Refactoring is separate from behaviour.** Moves, renames and restructuring
  go first in their own PR: make the change easy, then make the easy change. In
  a mixed diff, the one line that changes behaviour hides among the moved ones.
- **Mechanical churn has its own PR** (formatting, bulk regeneration). Say which
  command produced it, so the reviewer can check the command. Generated files
  that must match a source change stay with that change, or the build breaks.
- **A bug fix has two commits in one PR:** the failing test, then the fix. The
  first commit shows that the test catches the bug.
- **Size is a smell, not a limit.** Past roughly 400 changed non-generated
  lines, look for a seam. If there is none, leave it whole and say why.

## Whittle first

Remove before you split. For each hunk ask whether the goal needs it.

- Work you did on the way (q, r, s and t while going for x) is dropped, or
  becomes an independent PR off main. It is not a layer: a stack makes every PR
  wait for the ones below it.
- A test or build that was already red is still ours to fix, in its own PR. It
  goes below the others only if they can't pass without it.
- Changes that don't need each other are separate PRs off main. Stack only when
  one uses what the other adds.
- Don't over-split. A PR that makes no sense without the next one, such as a
  helper nobody calls yet, belongs with it.
- Prefer short stacks. A change to the bottom layer reaches every layer above.

## Plan the slices before writing code

List them bottom first, one sentence each, and show the user the list:

```
1. Move the retry loop out of the HTTP client (no behaviour change)
2. Retry on 429, honouring Retry-After
off main: fix the typo in the timeout docs
```

If a sentence needs "and", split it. If you can't say what the reviewer would
check in a slice, merge it into its neighbour. When the code shows that the plan
was wrong, change the plan and tell the user.

## Carving up an existing change

Put a bookmark on each PR's top commit and refer to it by that. Change IDs
mislead here: after a plain `jj split`, the part split off *below* keeps the old
ID, while the bookmark stays on the rest. In the examples, `feat` is the bookmark
on the big change. Note its commit ID first, which stays readable after rewrites:

```bash
jj log --no-graph -r feat -T commit_id      # <original>
```

**Whole files** (always pass `-m` and the files, or an editor opens):

```bash
jj split -r feat -m "refactor: ..." path/a path/b         # new layer below feat
jj split -r feat --onto 'trunk()' -m "docs: ..." path/c   # independent, off main
```

**One file with two ideas.** Without an interactive editor, `jj split` can't
divide a file. Insert the lower layer and write its version of the file:

```bash
jj log --no-graph -r feat -T commit_id      # <before>: take it again, after any split
jj new --insert-before feat -m "refactor: ..."
# edit the file to the state it should have after this layer only
jj bookmark create refactor -r @
jj restore --from <before> --to feat        # feat has its full content again
```

After the edit `feat` may show a conflict. That is expected, and the restore
clears it. If the commits are too tangled for this, use "History rewrite by
snapshot" in the `/jj` skill's `references/commands.md`.

**Then check both:**

1. Nothing was lost. This is empty, or shows only what you deliberately removed:
   `jj diff --from <original> --to feat`
2. Every layer builds and passes its tests, not just the top. Go through the PR
   tips, not every commit, since a failing-test commit is red on purpose:
   ```bash
   BACK=$(jj log --no-graph -r @ -T 'change_id.short()')
   for tip in refactor feat; do
     jj new "$tip" && <build and test> || { echo "$tip FAILED"; break; }
   done
   jj edit "$BACK"
   ```

## PR descriptions

Each one says why this layer exists, what the reviewer should check, and where it
sits ("2 of 3, builds on #12"). It can be read by itself, and the set reads as one
argument. No jj terms and no AI attribution.

## Pushing a stack with jjack

`jjack` opens one PR per layer and updates them by adding commits instead of
force-pushing, so reviewers see what changed since they last looked. Commands,
file format and error codes: [references/jjack.md](references/jjack.md).
Configuration: [references/jjack-readme.md](references/jjack-readme.md).

jjack is new, and by its author's account vibe-coded and unread. Look at the dry
run before every submit.

**Our rules override those two files:**

- Run `submit`, `land`, `close` and `adopt` only when the user asked for it:
  others see the result.
- Run `sync` without asking, but only once `jjack status <file>` says "No local
  changes since the last submit" for the merged PRs. jjack's own check has a gap:
  if you pushed two edits and then took one back locally, it still drops the
  change, and the take-back is lost. The same goes for the sync inside `land`. If
  there are local changes, move them into a new change on top first. With `-r`
  there is no status, so compare the change with the merged PR yourself.
- Never `jj push` or `jj git push` changes that jjack manages. Their branches on
  GitHub hold different commits from the local ones.
- Never pass `--discard-remote-changes` or `--overwrite-github` without approval.
  They override commits or text that someone else may have written.

**Which source:** a stack file by default. With `-r <rev>` every commit becomes
its own PR, which separates a failing test from its fix, and jjack writes a
`Pull Request:` line into each commit message. Use `-r` only if every layer is
exactly one commit. Keep the stack file and PR bodies outside the repo or in an
ignored directory, since jjack rewrites the file. A WIP commit stays above the
top tip.

**The loop:**

1. `jjack status <file>`, then `jjack submit <file> --dry-run`. Show the user the
   plan: which PRs are created or updated, their titles and bases.
2. `jjack submit <file>` once they agree. Our wrapper first runs the checks that
   `jj push` runs (pre-commit, AC markers, WIP). If they fail, fix the cause.
3. Review feedback goes into the layer it is about, not into a fix on top, or the
   lower PR lands with the flaw. Edit at the top of the stack, then
   `jj squash --from @ --into <layer> --use-destination-message <files>`.
   Test that layer and every one above it, then dry-run and submit again with
   `-m "<what changed>"`.
4. `jjack land <file>` when the user says to land. It merges from the bottom up;
   `--upto <tip>` stops earlier. If PRs were merged on GitHub instead, run
   `jjack sync <file>`.

## When not to use jjack

- **A single PR:** `jj push` and the `/gh` skill.
- **Contributing from a fork:** jjack can't. It expects the branches and the PRs
  in the same repository. Open the bottom PR alone, keep the rest local, and open
  the next one when it merges. Mention the follow-ups in the description, so the
  reviewer knows where it is going.
- **Repos where the user lands directly on main** (e.g. nixos-setup): same
  slicing, as commits instead of PRs.

**Squash merges:** each PR becomes one commit on main, so the PR is the unit that
gets reverted and bisected, and its title and description are the history. Commits
inside it only help the reviewer. `jjack land` always squashes. If the repo keeps
the individual commits, ask the user how to land.
