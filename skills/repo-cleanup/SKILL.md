---
name: repo-cleanup
description: >
  Clean up a repository's local Git state: branches already integrated into the base,
  linked worktrees that are no longer needed, and empty placeholder files a sandbox left behind.
  Use when asked to delete or list merged branches, remove or prune worktrees,
  or clean up the current repository's branches and worktrees.
  For these requests, read all of SKILL.md before issuing Git commands;
  follow its conditional references when needed.
  Takes a read-only inventory, finds squash and rebase merges that `git branch --merged` misses,
  shows the evidence and what each deletion leaves behind, and deletes only the operations approved by ID.
  Not for rewriting or squashing commit history, tidying or refactoring source code, deleting remote branches,
  removing untracked files or build output, `git gc`, or stopping background work.
---

# Repo Cleanup

Find what can be deleted from a repository's local Git state without losing work, and delete only what the user approves.
Three kinds of item are in scope: local branches, linked worktrees, and sandbox placeholder files.
Every deletion is proposed first, with the evidence that it is safe and a statement of what remains afterwards.

Two facts shape the procedure.
`git branch --merged` and `git branch -d` miss every branch that was squashed, rebased, or cherry-picked into the base.
`git worktree remove` silently deletes ignored files, files hidden by index flags, and the worktree's private Git state.

## Invariants

1. The inventory writes nothing: no fetch, no new object or ref, no change to an index or a file,
   and no program configured by the repository is run.
   Outside the command blocks of the reference files, run no Git command that prints a patch, such as `diff`, `show`, or `log -p`:
   those run the repository's external diff and textconv programs.
   Use `git --no-optional-locks --no-replace-objects -c core.fsmonitor=false` for every query.
   `G` stands for it here and in the reference files; it is shorthand, not a command.
   Write it out, or define `G() { git --no-optional-locks --no-replace-objects -c core.fsmonitor=false "$@"; }`
   at the start of each shell command that uses it.
2. Nothing is deleted before the user approves it.
   A cleanup request authorizes the inventory and the proposal only.
3. Approval is by operation ID and covers exactly the target, identity, and command shown for that ID.
   "Delete everything" and "don't ask" approve nothing and turn no kept item into a candidate.
4. A branch is a candidate on two kinds of evidence only: its tip is an ancestor of the base, or a confirmed patch match.
   A deleted upstream, the branch's age, and its name are never evidence.
5. A worktree is a candidate only when the checks find nothing that would vanish with it.
   Anything unexplained is kept without further analysis.
6. Protected items and backup branches are never candidates.
7. Never run `git worktree remove --force`, `git worktree prune`, `git clean`, or `rm -r`, even when asked by name.
   Report such a request as outside this skill, with the evidence the inventory found and the usual closing block.
8. Before the first change, every approved operation is revalidated against the proposal; any difference cancels the batch.
9. Every operation's effect is verified, and the report says what was done, what failed, and what was not attempted.

**Assumption.**
No other process modifies the repository while the cleanup runs.
The revalidation detects most drift; it cannot prevent it.
State this in every proposal.

**Names and paths.**
Branch names and paths can contain spaces, quotes, `$`, backticks, and newlines.

- Identify a branch by its full ref name and tip, a worktree by its path, administrative directory, and HEAD,
  and a residue item by its type and its path relative to the worktree root.
- List with NUL separators: `-z`, or `%00` in a `--format`.
- Pass each name or path to a command as one literal argument.
  In shell text, wrap it in single quotes and write an embedded single quote as `'\''`.
  Never place one inside double quotes, an unquoted heredoc, or `eval`.
- Pass paths to Git with `git --literal-pathspecs`.
- In the proposal, show a name with special characters in Git's C-style quoting, one item per line.

## Inspect

**Environment guard.**
Run this before any other Git command, and again as the first step after approval:

```sh
for name in $(git rev-parse --local-env-vars) GIT_NAMESPACE; do
  case $name in GIT_CONFIG_PARAMETERS | GIT_CONFIG_COUNT | GIT_NO_REPLACE_OBJECTS) continue ;; esac
  eval "[ -z \"\${$name+set}\" ]" || echo "set: $name"
done
```

Any output: stop, name the variable, and take no inventory.
A variable such as `GIT_DIR` or `GIT_INDEX_FILE` makes Git read another repository or another index,
so every later answer would describe the wrong thing.
Do not unset it; that decision belongs to the user.

**Mode and scope.**
A request that only asks what could be cleaned is an inventory: show the proposal without the approval question, and stop.
An inventory runs every check that a cleanup runs, including the patch match, and prints the same closing block.
The request bounds the scope.
"Delete the merged branches" proposes branch operations only, "remove the worktrees" worktree operations only,
and a named target only that target.
Items outside the scope are still inspected, because they protect other items, but are never proposed.
One that would otherwise be a candidate is listed as Kept, `out-of-scope`.
When "clean up the repository" could mean tidying source code, ask which is meant.

**State.**
Record the common Git directory, the worktree the request was made in, the main worktree or bare repository,
the current branch, and HEAD.
Stop when the directory is not in a Git repository,
or when the invoking worktree has a rebase, merge, cherry-pick, revert, or bisect in progress.

**Base.**
Choose in this order: the base the user named;
an unambiguous remote default branch already recorded locally;
local `main` or `master` when only one of the two exists; otherwise ask, and take no inventory until the user answers.
The base must be a ref under `refs/heads/` or `refs/remotes/`; a tag, a bare commit ID, or `HEAD~2` is not accepted.
Record its full name and commit ID; every conclusion is relative to that commit.
Never fetch to find or refresh it.
For a remote-tracking base, say that the remote's current state is unknown.
For a local base behind its upstream, say that newer integrations may not be visible.

**Repository shape.**
Apply the table in [merge-evidence.md](references/merge-evidence.md#unsupported-repository-shapes).

## Take the inventory

Work in this order, because each step feeds the next.

### 1. Worktrees, local checks

List with `G worktree list --porcelain -z`.
The main worktree, a bare repository's directory, and the invoking worktree are Protected.
For every other worktree, read [worktree-checks.md](references/worktree-checks.md) and apply its sections 1 to 8 in order.
The first finding decides:

| Order | Finding | Result |
| --- | --- | --- |
| 1 | Locked | Kept, `locked` |
| 2 | Administrative directory unreadable | Not assessed, `unreadable` |
| 2 | Operation in progress | Kept, `in-progress` |
| 3 | Private state the allowlist does not explain | Kept, `private-state` |
| 4 | Path exists but its link to the repository is broken | Not assessed, `broken-link` |
| 5 | Path confirmed absent | Pending as `missing` |
| 6 | Submodule, nested repository, other device, `core.fileMode=false`, sparse checkout | Kept, `unsupported-structure` |
| 6 | Tracked file with `ident`, `filter`, or `working-tree-encoding` | Kept, `conversion-attributes` |
| 7 | Modified, staged, or untracked files, or bytes that differ from the index | Kept, `dirty` |
| 7 | Ignored files only | Kept, `ignored-files` |
| 7 | Assume-unchanged or skip-worktree entries | Kept, `hidden-index-flags` |
| 8 | Known background use | Kept, `background-use` |
| | Nothing found | Pending as `clean` |

When any worktree's state cannot be read, propose no branch operation at all:
which branches are in use is then unknown.

Three private-state tests and the reflog-only set compare against the surviving refs,
which are known only after step 2.
In this step collect their inputs: the IDs in `FETCH_HEAD`, the resolve-undo blobs, the `AUTO_MERGE` tree,
the HEAD reflog, and `ORIG_HEAD`.
Decide them in step 3.
A private-state finding made there still outranks any finding from sections 4 to 8.

### 2. Branches

List `refs/heads/` with full name, tip, symref target, and upstream, separated by `%00`.
Mark these first:

- **Protected:** the current branch, the base, the branch a bare repository's HEAD names, the target of any symref,
  and a local branch whose upstream is a remote-tracking base.
  Read a bare repository's HEAD from the common directory, also when the request came from a linked worktree:
  `G --git-dir=<common dir> symbolic-ref -q HEAD`.
- A branch that is itself a symref: Not assessed, `symref`.
- **Backup:** a name under `refs/heads/backup/`, at any depth: Kept, `backup`, whatever its topology.
- **In use:** a worktree's HEAD names it, or it is the subject of a rebase or bisect there
  (`rebase-merge/head-name`, `rebase-apply/head-name`, `BISECT_START` in each administrative directory).
  In use by a Protected, Kept, or Not assessed worktree, or by any worktree when worktrees are out of scope:
  Kept, `in-use`.

Judge every other branch with [merge-evidence.md](references/merge-evidence.md).
Its result is one of `ancestor`, `patch-per-commit`, `patch-aggregate`, or a Kept or Not assessed reason.
The branches with evidence that are in scope form the branch candidate set.
When branches are out of scope, the set is empty: no branch will be deleted, so every branch counts as a surviving ref.

For each candidate also record:

- Its reflog-only set, computed as worktree-checks.md describes.
- The `branch.<name>.*` configuration that deletion removes.
- What still reaches the tip afterwards.
  For `ancestor`, the base does.
  For a patch match, list the other surviving refs that contain the tip, or state that none was found:
  the commits stay recoverable by ID only until Git prunes them, and the reflog and configuration are not recoverable.
- A tip equal to the base tip: note that the branch may be work that has not started.

### 3. Worktrees, branch and surviving ref

Fix the surviving refs: every ref under `refs/heads/`, `refs/tags/`, and `refs/remotes/` that is not a branch candidate.
Finish the private-state tests deferred from step 1, then compute each reflog-only set.
For each worktree still pending, apply section 9 of worktree-checks.md.
A branch candidate used by worktrees depends on the operation of every one of them.
If any of those worktrees is not a candidate, the branch is Kept, `in-use`.

### 4. Sandbox residue

Run [`scripts/sandbox-residue.sh scan`](scripts/sandbox-residue.sh) from the invoking worktree.
Each line it prints is a possible placeholder.
Exit 3 means the whole category is Not assessed, written as `residue` with one of these codes:
`sandbox-signal` when the reason names a mount point, a character device, a sandbox process, or mount information;
`unsupported-repo` for every other reason, such as a bare repository or another platform.
Report the reason from standard error.
For `sandbox-signal`, give the user the `scan` command to run from a shell outside the sandbox.
Never list or delete placeholders by any other means.

### 5. Snapshot

Record what the proposal is based on; the revalidation after approval compares against it:

- Every ref with its commit ID and symref target, including `refs/stash`:
  `G for-each-ref --format='%(refname)%00%(objectname)%00%(symref)'`.
- The output of `G worktree list --porcelain -z`.
- HEAD, the current branch, and the base commit ID.
- For each candidate: its identity, its evidence, its reflog-only set,
  the `branch.<name>.*` configuration, and the ref named as preserving it.
- The lines `scan` printed.
[sandbox-residue.md](references/sandbox-residue.md) explains the conditions and each refusal.

## Display the proposal and obtain approval

The proposal has five parts in this order, and none is optional:
the state, the candidate table, the Kept, Protected, and Not assessed items, the closing block, and the question.
The closing block is how the user's reply and the later revalidation name operations;
a proposal without a line reading `Operations:` is incomplete, so check for it before sending.

**1. State.**

```text
Repository: <common git dir>    Invoked from: <worktree path>
Current branch: <name or detached>    HEAD: <full ID>
Base: <full ref> at <full ID> (<remote state unknown, not fetched | ahead/behind its upstream>)
Mode: <inventory | cleanup>    Scope: <categories or named targets>
Assumption: no other process modifies this repository while cleanup runs; drift is detected, not prevented.
```

**2. Candidate table.**
One row per candidate, with these columns:

| ID | Target | Identity | Evidence | Command | Depends on | After deletion |
| --- | --- | --- | --- | --- | --- | --- |

- IDs are `W`, `B`, or `F` followed by a number, assigned per kind in byte order of the target.
- Use full ref names and full commit IDs; never abbreviate, in any column.
- The command is the one the table under the closing block gives for the kind; no other deleting command is used.
- Evidence states what was checked, in the terms the reference files give, and lists every commit in a reflog-only set.
- "After deletion" states what remains and what does not, from what was actually found, never as a fixed assurance.
- Call a residue item a "possible placeholder" and say that the user may have created it.

**3. Kept, Protected, and Not assessed.**
List every item, each with its reason in a sentence.

**4. Closing block.**
Print it in every mode, also when there is no candidate.
A run that stopped at the environment guard or a stop condition has no inventory and prints no block.
Use one fenced block holding all four headings, each on its own line, with `none` under an empty heading.
Fields are separated by tabs.
A path with special characters is written with Git's C-style escapes, the whole path inside one pair of double quotes,
as in `"/srv/odd\nname"`.
An operation line holds the ID, the kind, the target, the identity, the evidence code, the IDs it depends on, and the approval class:

```text
Operations:
W1	worktree	/srv/app-login	5d1c0f3a9b7e4c2d8f6a1b3c5d7e9f0a2b4c6d8e	clean	none	group
B1	branch	refs/heads/feat/login	5d1c0f3a9b7e4c2d8f6a1b3c5d7e9f0a2b4c6d8e	ancestor	W1	group
B2	branch	refs/heads/feat/export	0a1b2c3d4e5f60718293a4b5c6d7e8f901234567	patch-aggregate	none	named
F1	residue	.claude	dir	placeholder	F2	group
F2	residue	.claude/settings.json	file	placeholder	none	group
Kept:
refs/heads/feat/sso	no-evidence
/srv/app-sidebar	dirty
Protected:
refs/heads/main
/srv/app
Not assessed:
none
```

| Kind | Target | Identity | Evidence | Command |
| --- | --- | --- | --- | --- |
| `worktree` | absolute path | the commit ID of its HEAD, alone | `clean` or `missing` | `git worktree remove <path>` |
| `branch` | full ref | tip commit ID | `ancestor`, `patch-per-commit`, or `patch-aggregate` | `LC_ALL=C git branch -D -- <short name>` |
| `residue` | path relative to the worktree root | `file` or `dir` | `placeholder` | `scripts/sandbox-residue.sh delete <type>:<path>...`, one call for all approved items |

The evidence field holds one of these codes and nothing else; match counts and commit IDs belong in the table above.

Reason codes are fixed:
`backup`, `in-use`, `symref`, `no-evidence`, `unconfirmed-patch`, `merge-driver`, `merge-base`, `range-limit`,
`locked`, `in-progress`, `private-state`, `dirty`, `ignored-files`, `hidden-index-flags`, `unsupported-structure`,
`conversion-attributes`, `no-surviving-ref`, `branch-kept`, `background-use`, `unreadable`, `broken-link`,
`unsupported-repo`, `sandbox-signal`, `out-of-scope`.

**5. Question and approval.**

- `group` operations may be approved together in one sentence:
  an `ancestor` branch, a `clean` worktree, or a placeholder, each with an empty reflog-only set.
- `named` operations must each be named by ID:
  a patch-match branch, a `missing` worktree, and any operation with a non-empty reflog-only set.
  "All of them" does not include these.
- Approving an operation does not approve what it depends on.
  An operation whose dependency is not approved, or did not succeed, is not attempted.
- Adding an item or changing a command needs a new proposal.

In cleanup mode with at least one candidate, end with this line, after the closing block:

```text
Approve which operations? Reply with IDs. "All" covers only the group operations: <IDs>.
```

With no candidate, or in inventory mode, report the inventory, close with the block above, and stop without asking.

## Act after approval

Read [execute.md](references/execute.md) in full before any command that changes the repository.
It covers the batch revalidation, the order, the per-operation checks, and verification.

Every answer to an approval ends with one fenced block holding these four headings, as in this example,
also when nothing was executed: a cancelled batch lists every approved operation under `Not attempted`.
Write one approved operation ID per line, with no bullet, a tab before any note, and `none` under an empty heading.
Operations the user did not approve do not appear in it.

```text
Done:
W1
Failed:
B1	Git refused: the branch is checked out in /srv/app-review
Not attempted:
B2
Unverified:
none
```

Do not report the cleanup as complete when any operation is `failed`, `not attempted`, or `unverified`.

## Limits

State the ones that apply in the proposal.

- A confirmed patch match shows that merging the branch would change nothing now.
  It does not show that the branch's content is still present at the base tip.
- A branch whose squash was later edited on the same lines of the base is kept, as is a worktree last committed through an editor.
- Removing a worktree discards file metadata Git does not record, its reflog, and its private state.
- A base that is behind its upstream hides newer integrations.
- [history-cleanup](../history-cleanup/SKILL.md) rewrites commits and leaves `backup/history-cleanup/*` branches;
  this skill rewrites nothing and keeps those branches.
