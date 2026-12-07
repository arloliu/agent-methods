# Worktree checks

Read this file before judging any linked worktree.
`git worktree remove <path>` deletes the whole directory, the worktree's own reflog, and its administrative directory.
Git refuses only when `git status` shows something, and several kinds of local data never show there.
These checks decide whether anything would be lost; a worktree passes only when every query succeeds and finds nothing.

`G` stands for `git --no-optional-locks --no-replace-objects -c core.fsmonitor=false`.
`<admin>` is the worktree's administrative directory.
Find it by matching the path stored in each `<common dir>/worktrees/*/gitdir` file against `<worktree path>/.git`;
its name need not equal the worktree directory's name.
`G --git-dir=<admin> ...` reads a worktree's private data whether or not its directory still exists.

Apply the sections in this order; the first finding is the result.
A query that fails is a finding of the section it belongs to.

## 1. Locked

The record from `G worktree list --porcelain -z` contains `locked`: Kept, `locked`.
Report the lock reason.

## 2. Operation in progress

`<admin>` cannot be read: Not assessed, `unreadable`.

`<admin>` contains any of `rebase-merge`, `rebase-apply`, `MERGE_HEAD`, `CHERRY_PICK_HEAD`, `REVERT_HEAD`, `BISECT_LOG`,
`sequencer`: Kept, `in-progress`.

## 3. Private state

Every finding here is Kept, `private-state`; report which item caused it.
This is an allowlist: anything it does not explain is kept, without further analysis.

- The entries of `<admin>` may only be
  `HEAD`, `ORIG_HEAD`, `FETCH_HEAD`, `COMMIT_EDITMSG`, `AUTO_MERGE`, `commondir`, `gitdir`, `index`, `logs`, `refs`.
  `<admin>/logs` may only contain `HEAD`, and `<admin>/refs` may only contain directories:
  Git 2.44 and later create it empty, and a per-worktree ref is a file inside it.
  That covers per-worktree refs, their reflogs, per-worktree configuration (`config.worktree`), and files a user put there.
- Staged changes: the index differs from HEAD.
  When the directory exists, the status scan shows them too, and `dirty` is an equally correct code.
- `COMMIT_EDITMSG`: its bytes must equal the raw message of HEAD or of a commit in this worktree's HEAD reflog.
  Otherwise it may be the message of a commit that never completed.
  A commit made through an editor leaves template comments in this file, so such a worktree is kept;
  that is known over-retention.

Run this block for every linked worktree, whether or not its directory exists, and go by what it prints.
Each `FINDING` line keeps the worktree; do not compare the message texts by reading them.

```sh
A=<admin>
ls -A "$A" | grep -vxE 'HEAD|ORIG_HEAD|FETCH_HEAD|COMMIT_EDITMSG|AUTO_MERGE|commondir|gitdir|index|logs|refs' |
  sed 's/^/FINDING unexpected entry: /'
find "$A/logs" "$A/refs" ! -type d 2>/dev/null | grep -vxF "$A/logs/HEAD" | sed 's/^/FINDING unexpected file: /'
G --git-dir="$A" diff-index --cached --quiet HEAD || echo "FINDING staged changes"
if [ -e "$A/COMMIT_EDITMSG" ]; then
  message="FINDING COMMIT_EDITMSG equals no commit message"
  for c in $(G --git-dir="$A" rev-parse HEAD; G --git-dir="$A" reflog show --format=%H HEAD); do
    G cat-file commit "$c" | sed '1,/^$/d' | cmp -s - "$A/COMMIT_EDITMSG" && message="COMMIT_EDITMSG equals a commit message"
  done
  echo "$message"
fi
echo "private-state block done"
```

Three further checks are decided later:

- Resolve-undo records: `G --git-dir=<admin> ls-files --resolve-undo` lists blobs,
  and each must be reachable from this worktree's HEAD or a [surviving ref](#surviving-refs-and-the-reflog-only-set).
- `AUTO_MERGE`: `G --git-dir=<admin> cat-file -t AUTO_MERGE` must print `tree`,
  and that tree must be reachable the same way.
- `FETCH_HEAD`: every commit ID in it must be reachable from this worktree's HEAD or a surviving ref:
  `G rev-list <ids> --not <HEAD> <surviving refs>` prints nothing.

Reachability of blobs and trees is tested against `G rev-list --objects --no-object-names <HEAD> <surviving refs>`.

The resolve-undo, `AUTO_MERGE`, and `FETCH_HEAD` tests need the surviving refs, which are fixed only after the branches are judged.
Collect the IDs on the first pass and decide these three tests then.
Testing against every ref would count the very branches about to be proposed for deletion.

## 4. Broken link

The path exists, and any of these holds: the record contains `prunable`;
`<worktree path>/.git` is not a file reading `gitdir: <admin>`; the path cannot be read.
Not assessed, `broken-link`.

## 5. Missing directory

The path is confirmed absent: its parent directory can be listed and the path is not in it.
The worktree stays pending as `missing`, and still has to pass section 6's index checks.
A parent that cannot be read, a permission error, or a dangling symlink is not confirmed absence:
Not assessed, `unreadable`.

## 6. Unsupported structure

Kept, `unsupported-structure`, when any of these holds:

- The index holds a gitlink or tracks `.gitmodules`:
  `G --git-dir=<admin> ls-files -s` has a mode `160000` entry or the path `.gitmodules`.
  This is the only item checked for a missing directory.
- A `.git` entry exists anywhere below the worktree root.
- A path below the root is on another device.
- `core.fileMode` is `false`, or sparse checkout is configured.

Kept, `conversion-attributes`, when any tracked file sets `ident`, `filter`, or `working-tree-encoding`:

```sh
G ls-files -z | G check-attr --stdin -z ident filter working-tree-encoding
```

Any value other than `unspecified` or `unset` counts, and so does a failed query.
These attributes rewrite file content on checkout,
which hides edits from Git's comparison and can run external programs.

## 7. Loss check

Run in the worktree directory.

```sh
G status --porcelain=v1 -z --untracked-files=all --ignored
```

- Only `!!` entries: Kept, `ignored-files`.
  Ignored files are deleted with the directory and Git does not warn.
- Any other output: Kept, `dirty`.
- When `core.ignoreCase` is `true`, repeat the scan with `-c core.ignoreCase=false`; both must print nothing.

```sh
G ls-files -v
```

A lowercase tag (assume-unchanged) or `S` (skip-worktree): Kept, `hidden-index-flags`.
Git stops comparing those files, so an edit to one is invisible to `status`.

Byte comparison, for every index entry of mode `100644` or `100755`:

```sh
G cat-file --filters :0:<path>   # must equal the file's bytes exactly
```

A difference, or a file that cannot be read: Kept, `dirty`.
This catches what the stat cache hides, such as an edit that keeps the file's size and time,
or a line-ending change that normalization masks.
Pass each path as one literal argument; `--batch` forms are fine when the result is the same.

## 8. Background use

A worktree that the user or this session's records say is in use by background work: Kept, `background-use`.
This skill does not decide whether a process should stop.

## 9. Branch and surviving ref

Run this after the branch candidates are known.

**HEAD on a branch.**
The branch is a backup branch, protected, Not assessed, or has no merge evidence: Kept, `branch-kept`.
Otherwise the worktree is a candidate, evidence `clean`, or `missing` when its directory is absent.
The ref that preserves its commit is its branch, which must still point at the worktree's HEAD when the removal runs.

**Detached HEAD.**

```sh
G for-each-ref --contains <HEAD> --format='%(refname)%00%(objectname)' refs/heads refs/tags refs/remotes
```

Drop the branch candidates from the result.
Nothing left: Kept, `no-surviving-ref`.
Otherwise the worktree is a candidate, and the proposal names one remaining ref and its commit ID.

## Surviving refs and the reflog-only set

A surviving ref is any ref under `refs/heads/`, `refs/tags/`, or `refs/remotes/` that is not a branch candidate.
A branch that the request's scope leaves out is not a candidate, whatever its evidence, so it survives.
Record each with its commit ID once the branch candidates are known, and do not recompute the set afterwards.
A branch that later turns out to be kept is not added back; conclusions drawn from the smaller set still hold.

The reflog-only set of a worktree is every commit that only its HEAD reflog or `ORIG_HEAD` can still reach:

```sh
G --git-dir=<admin> reflog show --format=%H HEAD
G --git-dir=<admin> rev-parse -q --verify ORIG_HEAD
G rev-list <those ids> --not <surviving refs>
```

For a branch, use `G reflog show --format=%H <full ref>` in place of the first two commands.
Commits from an amend or a rebase usually land here; so can work that was reset away.
A non-empty set does not make the item Kept, but the proposal lists every commit ID in it
and the operation needs approval by name.
Compare the set itself, not its size, when revalidating.

## What removal does not preserve

State this on every worktree operation.
Only the content of tracked files can be rebuilt from the named ref.
File metadata Git does not record is gone: extended attributes, ACLs, ownership, timestamps,
and permissions other than the executable bit.
The worktree's HEAD reflog and the commits in its reflog-only set lose their record.

For a missing directory, add:
if this path is on a disk that is not mounted right now,
the directory is not touched but loses its link to the repository.

## Not covered

- A background process that only reads a clean worktree cannot be detected.
- Empty directories, bind mounts on the same device, and symlink or permission changes are outside the loss check.
- Data stored by hand in Git's internal locations is kept when these rules see it; they do not see every form.
