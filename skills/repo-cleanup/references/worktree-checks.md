# Worktree checks

Read this file before writing the proposal for a repository that has a linked worktree.
`git worktree remove <path>` deletes the whole directory, the worktree's own reflog, and its administrative directory.
Git refuses only when `git status` shows something, and several kinds of local data never show there.

[`scripts/worktree-check.sh`](../scripts/worktree-check.sh) runs every check below and prints the result.
Do not run them by hand and do not second-guess a result by reading files:
in trials, sessions that wrote their own checks proposed worktrees that hold private state.
This file says what each reason code means, so the proposal can explain it.

A worktree is a candidate only when every query succeeds and finds nothing.
The checks run in the order of the table and the first finding is the result;
a query that fails counts as a finding of its row.

| Order | Finding | Result |
| --- | --- | --- |
| 1 | The worktree is locked | Kept, `locked` |
| 2 | No single administrative directory records the path, or it cannot be read | Not assessed, `unreadable` |
| 2 | A rebase, merge, cherry-pick, revert, or bisect is in progress | Kept, `in-progress` |
| 3 | Private state the allowlist does not explain | Kept, `private-state` |
| 4 | The path exists but its link to the repository is broken | Not assessed, `broken-link` |
| 5 | The path can be neither read nor confirmed absent | Not assessed, `unreadable` |
| 5 | The path is confirmed absent | Candidate with evidence `missing` |
| 6 | Submodule, nested repository, other device, `core.fileMode=false`, sparse checkout | Kept, `unsupported-structure` |
| 6 | A tracked file sets `ident`, `filter`, or `working-tree-encoding` | Kept, `conversion-attributes` |
| 7 | Modified, staged, or untracked files, or bytes that differ from what a checkout would write | Kept, `dirty` |
| 7 | Ignored files only | Kept, `ignored-files` |
| 7 | Assume-unchanged or skip-worktree entries | Kept, `hidden-index-flags` |
| 8 | Its branch was not given as having merge evidence | Kept, `branch-kept` |
| 8 | Its detached HEAD is in no surviving ref | Kept, `no-surviving-ref` |
| | Nothing found | Candidate with evidence `clean` |

A private-state finding outranks every finding from row 4 on.
Background use is the one check the script cannot make;
[SKILL.md](../SKILL.md#2-worktrees-branches-in-use-and-reflog-only-sets) gives it.

## Private state

This is an allowlist: anything it does not explain keeps the worktree, without further analysis.

- The administrative directory may only hold
  `HEAD`, `ORIG_HEAD`, `FETCH_HEAD`, `COMMIT_EDITMSG`, `AUTO_MERGE`, `commondir`, `gitdir`, `index`, `logs`, `refs`.
  Its `logs` may only hold `HEAD`, and its `refs` may only hold directories:
  Git 2.44 and later create it empty, and a per-worktree ref is a file inside it.
  That covers per-worktree refs, their reflogs, per-worktree configuration (`config.worktree`), and files a user put there.
- Staged changes: the index differs from HEAD.
  When the directory exists, the status scan shows them too, and `dirty` is an equally correct code.
- `COMMIT_EDITMSG`: its bytes must equal the raw message of HEAD or of a commit in this worktree's HEAD reflog.
  Otherwise it may be the message of a commit that never completed.
  A commit made through an editor leaves template comments in this file, so such a worktree is kept;
  that is known over-retention.
- Resolve-undo records and `AUTO_MERGE` name blobs and a tree.
  Each must be reachable from this worktree's HEAD or a [surviving ref](#surviving-refs-and-the-reflog-only-set).
- `FETCH_HEAD`: every commit ID in it must be reachable the same way.

## Broken link and missing directory

A path that exists is linked when its `.git` is a file naming the administrative directory,
Git does not report the worktree as prunable, and the directory can be listed.
A path is confirmed absent when its nearest existing ancestor is a directory that can be listed and does not hold it.
A parent that cannot be read, a permission error, or a dangling symlink is not confirmed absence.
A missing worktree still has to pass the private-state checks and the index part of the structure check.

## Unsupported structure

- The index holds a gitlink or tracks `.gitmodules`.
- A `.git` entry exists anywhere below the worktree root.
- A directory below the root is on another device, or cannot be read.
- `core.fileMode` is `false`, or sparse checkout is configured.

The conversion attributes rewrite file content on checkout,
which hides edits from Git's comparison and can run external programs.
A worktree with one of them is kept before any command that would run such a program.

## Loss check

- The status scan includes untracked and ignored files.
  Ignored files are deleted with the directory and Git does not warn.
  When `core.ignoreCase` is `true`, the scan runs a second time with it off.
- Git stops comparing files that carry the assume-unchanged or skip-worktree flag,
  so an edit to one is invisible to `status`.
- Every tracked regular file is compared byte for byte with what a checkout would write.
  This catches what the stat cache hides, such as an edit that keeps the file's size and time,
  or a line-ending change that normalization masks.

## Branch and surviving ref

**HEAD on a branch.**
The worktree is a candidate only when its branch was given to the script as having merge evidence.
The ref that preserves its commit is its branch, which must still point at the worktree's HEAD when the removal runs.

**Detached HEAD.**
The worktree is a candidate only when a surviving ref contains its HEAD.
The `Details:` line of the operation names one such ref and its commit ID; the proposal repeats both.

## Surviving refs and the reflog-only set

A surviving ref is any ref under `refs/heads/`, `refs/tags/`, or `refs/remotes/` that is not a branch candidate.
A branch that the request's scope leaves out is not a candidate, whatever its evidence, so it survives.
So does a given branch that a staying worktree uses.
A branch that turns out to be kept after the set is fixed is not added back;
conclusions drawn from the smaller set still hold.

The reflog-only set of a worktree is every commit that only its HEAD reflog or `ORIG_HEAD` can still reach.
For a branch it is every commit that only the branch's reflog can still reach.
Commits from an amend or a rebase usually land here; so can work that was reset away.
A non-empty set does not make the item Kept, but the proposal lists every commit ID in it
and the operation needs approval by name.
The script sets the approval class on each operation line: `group` only for a `clean` worktree
or an `ancestor` branch whose set is empty, and `named` for everything else.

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
- The script needs Bash, Git 2.36 or later, and the standard POSIX tools.
  Where it cannot run, the worktrees are Not assessed.
