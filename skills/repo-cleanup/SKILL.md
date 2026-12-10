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
3. Approval is by operation ID and covers exactly the target and identity shown for that ID,
   deleted with the one command this skill fixes for its kind.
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

- Identify a branch by its full ref name and tip, a worktree by its path and HEAD,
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

### 1. Branches

List `refs/heads/` with full name, tip, symref target, and upstream, separated by `%00`.
Mark these first:

- **Protected:** the current branch, the base, the branch a bare repository's HEAD names, the target of any symref,
  and a local branch whose upstream is a remote-tracking base.
  Read a bare repository's HEAD from the common directory, also when the request came from a linked worktree:
  `G --git-dir=<common dir> symbolic-ref -q HEAD`.
- A branch that is itself a symref: Not assessed, `symref`.
- **Backup:** a name under `refs/heads/backup/`, at any depth: Kept, `backup`, whatever its topology.

Judge every other branch with [merge-evidence.md](references/merge-evidence.md), whether or not a worktree uses it.
Its result is one of `ancestor`, `patch-per-commit`, `patch-aggregate`, or a Kept or Not assessed reason.
Each branch with evidence goes to step 2 as one line: its full ref, a space, and its evidence code.

For each of them also record:

- The `branch.<name>.*` configuration that deletion removes.
- What still reaches the tip afterwards.
  For `ancestor`, the base does.
  For a patch match, list the other refs that contain the tip and are not branches with evidence, or state that none was found:
  the commits stay recoverable by ID only until Git prunes them, and the reflog and configuration are not recoverable.
- A tip equal to the base tip: note that the branch may be work that has not started.

### 2. Worktrees, branches in use, and reflog-only sets

Run [`scripts/worktree-check.sh`](scripts/worktree-check.sh) from the invoking worktree.
Give it the branches with evidence on standard input in a quoted heredoc, one line each:
the full ref, a space, and the evidence code.
With no such branch, leave the heredoc empty.
Run it in every inventory, also when the repository has no linked worktree: branch operations come only from its output.

```sh
scripts/worktree-check.sh --scope all <<'EOF'
refs/heads/feat/login ancestor
refs/heads/feat/export patch-aggregate
EOF
```

`--scope` is `branches` when the request leaves worktrees out, `worktrees` when it leaves branches out,
`none` when it leaves both out, and `all` otherwise.
The script judges every worktree, decides which branches a staying worktree keeps in use,
fixes the surviving refs, computes every reflog-only set,
and writes each worktree and branch operation with its ID, dependencies, and approval class.
Go by what it prints.
Never judge a worktree, a branch's use, or a reflog-only set by other commands or by reading files.
Never write a worktree or branch operation line yourself, and never change a field of one.

| Heading | Each line holds | Use |
| --- | --- | --- |
| `Operations:` | a worktree or branch operation: ID, kind, target, identity, evidence, dependencies, approval class | Copy it into the closing block unchanged and keep its ID |
| `Kept:`, `Not assessed:` | a worktree path and its reason code | Copy it into the closing block |
| `Protected:` | a worktree path | Copy it into the closing block |
| `Branches:` | a branch that is not proposed, its state, and one more field | See the list below |
| `Reflog-only:` | a worktree operation ID or a branch, and a commit that only its reflog reaches | List the commit in the candidate table |
| `Details:` | an ID or a path, and what was found | Use it for the sentence each item gets |

A given branch that has no line under `Operations:` is not a candidate; its line under `Branches:` has one of these states:

- `in-use`: Kept, `in-use`, also for a branch without evidence; the third field names the worktrees that use it.
- `protected`: the current branch, or the branch a bare repository's HEAD names.
- `out-of-scope`: Kept, `out-of-scope`.
- `not-assessed`: Not assessed, `unreadable`, because a worktree could not be read and its use of branches is unknown.

In the closing block the line of a branch that is not proposed holds the ref and the reason code only;
the third field belongs in the sentence.
A branch marked Protected, backup, or symref in step 1 keeps that mark.
When the request names single targets, every other operation is Kept, `out-of-scope`.
A candidate that the user or this session's records say is in use by background work is Kept, `background-use`,
and its branch is Kept, `in-use`; this skill does not decide whether a process should stop.

The last line reads `worktree-check done` followed by a checksum.
Record the checksum, the scope, and the input lines: the revalidation after approval repeats the call.
Without that line there is no verdict.
Exit 2 means the input was wrong: correct it and run the script again.
Exit 3 means the worktrees are Not assessed, `unreadable`: report the reason from standard error,
and propose no worktree operation and no branch operation.

[worktree-checks.md](references/worktree-checks.md) says what each reason code means and what removal does not preserve.
Read it before writing the proposal for a repository that has a linked worktree.

### 3. Sandbox residue

Run [`scripts/sandbox-residue.sh scan`](scripts/sandbox-residue.sh) from the invoking worktree.
Each line it prints is a possible placeholder.
Exit 3 means the whole category is Not assessed, written as `residue` with one of these codes:
`sandbox-signal` when the reason names a mount point, a character device, a sandbox process, or mount information;
`unsupported-repo` for every other reason, such as a bare repository or another platform.
Report the reason from standard error.
For `sandbox-signal`, give the user the `scan` command to run from a shell outside the sandbox.
Never list or delete placeholders by any other means.

### 4. Snapshot

Record what the proposal is based on; the revalidation after approval compares against it:

- Every ref with its commit ID and symref target, including `refs/stash`:
  `G for-each-ref --format='%(refname)%00%(objectname)%00%(symref)'`.
- The output of `G worktree list --porcelain -z`.
- HEAD, the current branch, and the base commit ID.
- For each candidate: its identity, its evidence, its reflog-only set,
  the `branch.<name>.*` configuration, and the ref named as preserving it.
- The checksum, the scope, and the input lines of the `worktree-check.sh` call.
- The lines `scan` printed.
[sandbox-residue.md](references/sandbox-residue.md) explains the conditions and each refusal.

## Display the proposal and obtain approval

Write the proposal for a person to read, in the language of the request.
Lead with what you found, use plain sentences, and say each fact once.
Outside the closing block, name a branch by its short name and a commit by its subject line in quotes;
`G log -1 --format=%s <ID>` prints it.
Write no commit ID there: a shortened ID is easily mistyped, and the closing block holds each one in full.
Two cases need an ID outside the block, always all of it:
a commit that only a reflog reaches, and a command the user has to run.
The closing block is the exact record: its headings, codes, and full IDs stay as given here, in English.

The proposal has five parts in this order, and none is optional:
the summary, the candidate table, what stays, the closing block, and the question.
The closing block is how the user's reply and the later revalidation name operations;
a proposal without a line reading `Operations:` is incomplete, so check for it before sending.
A whole proposal reads like this one:

````markdown
Two branches, one worktree, and two possible sandbox placeholders can be deleted. Nothing has been deleted yet.

I compared everything against `main`, whose latest commit is "fix: round the totals".
That is your local `main`: I did not fetch, so the remote may be ahead of it.
I check everything again right before deleting, but this only works if nothing else changes the repository meanwhile.

| ID | Delete | Why it can go | What is left afterwards |
| --- | --- | --- | --- |
| W1 | worktree `/srv/app-login` | Nothing in it would be lost: no uncommitted, ignored, or hidden files, and no state of its own. | Its branch `feat/login`, until B1. The directory and the worktree's own reflog are gone. |
| B1 | branch `feat/login` | Every commit on it is already in `main`. W1 has it checked out, so W1 goes first. | `main` still holds the commit. The branch's reflog is gone. |
| B2 | branch `feat/export` | Squash-merged: its whole change matches "feat: add the export (#41)" on `main`, and merging it now would change nothing. | No other branch holds its commits, so Git keeps them only until it prunes; until then the ID in the block below finds them. The setting `branch.feat/export.remote` is removed. |
| F1 | possible placeholder `.claude/` | An empty directory with a name a sandbox leaves behind. You may have created it yourself. | Nothing, once F2 is gone. |
| F2 | possible placeholder `.claude/settings.json` | An empty read-only file, not tracked. You may have created it yourself. | Nothing. |

Staying as they are:

- `feat/sso`: nothing shows it was merged.
- The worktree `/srv/app-sidebar`: it has uncommitted changes.
- `main` and `/srv/app`: the base, and the worktree you are in.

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

Which of these should I delete? Reply with the IDs.
"All" means W1, B1, F1, and F2. B2 rests on a squash match, so name it if you want it gone.
````

**1. Summary.**
Say what can be deleted and that nothing has been deleted yet.
Then name the base and its latest commit, and say whether it is behind its upstream or, for a remote-tracking base, not fetched.
Say what the request left out when its scope is narrower than the whole repository, and say when this is an inventory only.
State the assumption in your own words: no other process changes the repository while the cleanup runs,
and drift is detected, not prevented.

**2. Candidate table.**
One row per candidate.

- IDs are `W`, `B`, or `F` followed by a number, assigned per kind in byte order of the target.
  The script assigns `W` and `B`; number the residue items yourself.
- "Why it can go" states what was checked, in the terms the reference files give,
  gives the full ID of every commit in a reflog-only set, and says which operation has to come first.
- "What is left afterwards" states what remains and what does not, from what was actually found, never as a fixed assurance.
- Call a residue item a "possible placeholder" and say that the user may have created it.
- Do not show the commands you will run yourself: the table under the closing block fixes one for each kind,
  and no other deleting command is used.
  Show a command only when the user has to run it.

**3. What stays.**
List every Kept, Protected, and Not assessed item with its reason in a sentence.
Items that share a reason may share a sentence.
For an item that was not assessed, say what the user can do about it.
Never suggest a way to delete an item that stays, and never offer to propose it:
it becomes a candidate only when a new inventory finds the evidence.

**4. Closing block.**
Print it in every mode, also when there is no candidate.
A run that stopped at the environment guard or a stop condition has no inventory and prints no block.
Use one fenced block holding all four headings, each on its own line, with `none` under an empty heading.
Fields are separated by tabs.
A path with special characters is written with Git's C-style escapes, the whole path inside one pair of double quotes,
as in `"/srv/odd\nname"`.
An operation line holds the ID, the kind, the target, the identity, the evidence code, the IDs it depends on, and the approval class,
as in the block of the proposal above.


| Kind | Target | Identity | Evidence | Command |
| --- | --- | --- | --- | --- |
| `worktree` | absolute path | the commit ID of its HEAD, alone | `clean` or `missing` | `git worktree remove <path>` |
| `branch` | full ref | tip commit ID | `ancestor`, `patch-per-commit`, or `patch-aggregate` | `scripts/branch-delete.sh <full ref> <tip>`, which runs `LC_ALL=C git branch -D -- <short name>` |
| `residue` | path relative to the worktree root | `file` or `dir` | `placeholder` | `scripts/sandbox-residue.sh delete <type>:<path>...`, one call for all approved items |

The evidence field holds one of these codes and nothing else; match counts and matching commits belong in the candidate table.
In this block every ref name and commit ID is written in full.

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
- Adding an item needs a new proposal.

In cleanup mode with at least one candidate, end with the question, after the closing block.
Ask which operations to delete, ask for the IDs, list the IDs that "all" covers,
and say for each other ID why it has to be named.

With no candidate, or in inventory mode, report the inventory, close with the block above, and stop without asking.

## Act after approval

Read [execute.md](references/execute.md) in full before any command that changes the repository.
It covers the batch revalidation, the order, the per-operation checks, and verification.

Write the answer to an approval the way the proposal is written:
first what happened, in a sentence or two, then what each operation left behind, then what stays.
It ends with one fenced block holding these four headings, as in this example,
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
