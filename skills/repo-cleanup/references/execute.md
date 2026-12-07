# Execute and verify

Read this file in full after the user approves operation IDs and before any command that changes the repository.
An approval covers the listed IDs with the target, identity, and command shown beside them, and nothing else.

## Before the first change

1. Repeat the environment guard from SKILL.md.
2. Drop every approved operation whose dependency was not approved; report it as `not attempted`.
   Operations the user did not approve are not listed in the report block at all.
3. Revalidate the whole approved batch against the proposal with the block below.
   Fill in the approved values from the proposal, with one group of lines per approved operation.
4. Wait for its output before issuing any deleting command; never send the two together.
   `drift=0`: go on.
   Any `DRIFT` line: execute nothing, report every approved operation as `not attempted`, say what changed,
   and take a new inventory.
   An earlier approval does not carry over to a new proposal.

```sh
drift=0
same() { [ "$2" = "$3" ] || { echo "DRIFT $1: approved '$3', found '$2'"; drift=1; }; }
set_of() { sort -u | tr '\n' ' ' | sed 's/ $//'; }   # a set on one line: sorted, separated by single spaces
same HEAD "$(G rev-parse HEAD)" <approved HEAD>
same base "$(G rev-parse -q --verify <base ref>)" <approved base>
# for each approved branch
same "tip <ref>" "$(G rev-parse -q --verify <ref>)" <approved tip>
same "reflog-only <ref>" "$(G rev-list $(G reflog show --format=%H <ref>) --not <surviving refs> | set_of)" "<approved set>"
# for each approved worktree; leave out the status line when its directory is missing
same "HEAD <path>" "$(G --git-dir=<admin> rev-parse HEAD)" <approved HEAD of the worktree>
same "reflog-only <path>" "$(G rev-list $(G --git-dir=<admin> reflog show --format=%H HEAD
  G --git-dir=<admin> rev-parse -q --verify ORIG_HEAD) --not <surviving refs> | set_of)" "<approved set>"
same "status <path>" "$(G -C <path> status --porcelain=v1 -z --untracked-files=all --ignored | tr '\0' '\n')" ""
# when residue items are approved: all of them in one call
scripts/sandbox-residue.sh check <type>:<path>... >/dev/null; same "residue check" $? 0
echo "drift=$drift"
```

An empty reflog-only set is `""`.
Also compare the `branch.<name>.*` configuration of each approved branch with what the proposal listed.

A revalidation is a query whose answer is compared with the recorded value.
The exit status of the deleting command is not a revalidation.

## Order

Worktrees, then branches, then residue; within a kind, in ID order.
Each operation runs as revalidate, execute, verify.
Run one operation per command: never pass two targets to one deleting command, and never chain operations in one shell line.
Residue is the one exception: a single `delete` call takes every approved residue item.
At the first mismatch or failure, stop: every later approved operation is `not attempted`.
Never retry with a stronger flag or another command.

## Worktree

Revalidate by running every check in [worktree-checks.md](worktree-checks.md) again.
The result, the reflog-only set, and the commit ID of the ref named in the proposal must all equal what was approved.
For a worktree on a branch, that branch must still point at the worktree's HEAD.

```sh
git worktree remove <path> || echo "FAILED: stop here; every later approved operation is not attempted"
```

Pass the path as one argument.
Verify with `G worktree list --porcelain -z` that the record is gone and that the directory no longer exists.

When the command fails, report the two facts separately: whether the record remains and whether the directory remains.
Git can remove the record and then fail to delete the directory.
Say that files left in the directory were not checked, and leave them.

## Branch

Revalidate each of these against the approved values:

- It is not protected and no worktree uses it.
- The base still resolves to the approved commit ID.
- Its tip is the approved commit ID.
- Its reflog-only set, its `branch.<name>.*` configuration, and the surviving refs named in the proposal are unchanged.

Read the configuration that deletion removes first, so the report can list it:

```sh
G config --get-regexp '^branch\.<name>\.'
LC_ALL=C git branch -D -- <short name> || echo "FAILED: stop here; every later approved operation is not attempted"
```

Pass the name as one argument after `--`.
`git branch -D` is Git's forced deletion.
It is used because Git's own safe deletion compares against the current HEAD and upstream, not against the base,
so it both refuses branches this skill has confirmed and accepts ones it has not.
Eligibility comes only from the checks above.

- Git refuses, for example because a worktree checked the branch out meanwhile: record `failed` and stop.
- On success, confirm with `G show-ref --verify <full ref>` that the ref is gone.
  Resolve the `was <abbrev>` in Git's output to a full ID and compare it with the approved tip.
- A different, missing, or unresolvable `was` value: record `unverified`, report what was observed, and stop.
  Do not recreate the branch, and do not claim it was restored.
  Give the user `git branch <name> <approved ID>` to run if they choose.

An equal `was` value shows which commit the ref held when Git deleted it.
It rests on the assumption that nothing else was writing to the repository.

## Residue

```sh
sandbox-residue.sh delete <type>:<path>...
```

Pass exactly the approved items, all of them in one call.
The script orders them itself, deepest path first, and checks each again immediately before removing it;
a `.claude` directory is accepted only together with everything it holds.
Record each ID from the line the script prints for it.
A non-zero exit stops the run; items after the refused one were not attempted.

## Verify against the snapshot

Take the same observations as the proposal's snapshot and compare:

- Every `done` operation produced exactly its expected difference.
- Every ref, worktree record, and residue candidate outside the `done` operations is unchanged.
- For every `failed` operation, report the state actually observed.

Do not claim anything about what was not observed, such as file content in other worktrees or configuration files.

## Report

List, for each deleted branch, its full commit ID, what still reaches that commit, and the configuration that was removed.
For each removed worktree, repeat what removal did not preserve.
Repeat the Kept, Protected, and Not assessed items and the assumption from the proposal.
End with the closing block that [SKILL.md](../SKILL.md#act-after-approval) gives, every heading present and no bullets,
also when the batch was cancelled or nothing ran:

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
