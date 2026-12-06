# Merge evidence for a branch

Read this file before judging any branch that is not an ancestor of the base.
A squash merge, a rebase merge, and a cherry-pick all integrate a branch without making its tip an ancestor,
so `git branch --merged` and `git branch -d` call such a branch unmerged.
This procedure finds them without writing to the repository.

`G` below stands for `git --no-optional-locks --no-replace-objects -c core.fsmonitor=false`.
`<tip>` and `<base>` are the full commit IDs recorded during inspection, never names.
Check the exit status of every command in a pipeline on its own; a failed command makes the branch `unreadable`.
A command that exits 0 with no output produced an empty set, which is a result and not a failure.

## 1. Ancestor

```sh
G merge-base --is-ancestor <tip> <base>
```

Exit 0: evidence `ancestor`, stop here.
Exit 1: continue.
Any other exit status: Not assessed, `unreadable`.

## 2. One merge-base, bounded range

```sh
G merge-base --all <base> <tip>
G rev-list --count <merge-base>..<base>
G rev-list --count <merge-base>..<tip>
```

Zero or several merge-bases: Kept, `merge-base`.
More than 2000 commits on either side: Not assessed, `range-limit`; name the side.

## 3. Patch match

A patch ID is a hash of a commit's diff without its line numbers.
The same ID on both sides means the same textual change appears in the base's history.

```sh
ids() (  # one line per non-merge commit: <patch-id> <commit>; fails when any command in it fails
  set -o pipefail
  G rev-list --no-merges "$1" |
    G diff-tree --stdin -p --binary --no-renames --no-ext-diff --no-textconv |
    git patch-id --verbatim
)
base_ids=$(ids <merge-base>..<base>) || echo "unreadable: base side"
tip_ids=$(ids <merge-base>..<tip>) || echo "unreadable: branch side"
in_base() { printf '%s\n' "$base_ids" | grep "^$1 " | cut -d' ' -f2 | tr '\n' ' '; }   # base commits with this patch ID
printf '%s\n' "$tip_ids" | while read -r id commit; do
  [ -n "$id" ] || continue
  m=$(in_base "$id"); printf 'per-commit %s matches: %s\n' "$commit" "${m:-NONE}"
done
agg=$(G diff-tree -p --binary --no-renames --no-ext-diff --no-textconv <merge-base> <tip> |
  git patch-id --verbatim | cut -d' ' -f1)                # the branch as one change
m=$([ -n "$agg" ] && in_base "$agg"); printf 'aggregate matches: %s\n' "${m:-NONE}"
```

Let these commands compare the IDs, and read both kinds of line for every branch.
Reading two lists of hashes and comparing them by eye misses matches.

**Per-commit match** (rebase merge, cherry-pick) holds when all of these are true:

- `<merge-base>..<tip>` contains no merge commit.
- The loop printed one `per-commit` line per commit in that range.
- No line says `NONE`.
  When several branch commits share a patch ID, the base must carry it at least that many times.

Keep the base commits each line names: they are the evidence.

**Aggregate match** (squash merge) holds when the `aggregate matches:` line names at least one base commit.
A branch whose `per-commit` lines all say `NONE` can still have an aggregate match; that is what a squash looks like.
Record every commit the line names.

When both hold, report the per-commit match.
Neither holds: Kept, `no-evidence`.
Report how many of the branch's commits matched, for example `1/3`.
A deleted upstream is a note, never evidence.

## 4. Confirm that merging would change nothing

A patch match shows the change was in the base's history once.
It may have been reverted or edited since, so confirm that merging the branch now would leave the base unchanged.

Skip the merge and record Kept, `merge-driver`, when any configuration scope sets `merge.<name>.driver`, `merge.default`,
or a true `merge.renormalize`: a merge would run a configured program.
Otherwise the merge runs in a temporary object directory, so that the repository gains no object.
Run the block as one command; it makes the check itself and never reaches the merge when a driver is configured:

```sh
if G config --get-regexp '^merge\..*\.driver$' || G config --get merge.default ||
  [ "$(G config --type=bool --get merge.renormalize)" = true ]; then
  echo "merge-driver: merge not run"
else
  objects=$(G rev-parse --path-format=absolute --git-path objects) && [ -d "$objects" ] || echo "unreadable"
  (
    tmp=$(mktemp -d) || exit 2   # must be outside the repository and its worktrees
    trap 'rm -rf "$tmp"' EXIT
    export GIT_OBJECT_DIRECTORY="$tmp" GIT_ALTERNATE_OBJECT_DIRECTORIES="$objects"
    if out=$(git --no-replace-objects merge-tree --write-tree <base> <tip>); then st=0; else st=$?; fi
    first=$(printf '%s\n' "$out" | head -n 1)
    [ "$(git cat-file -t "$first" 2>/dev/null)" = tree ] || exit 2
    [ "$first" = "$(git --no-replace-objects rev-parse '<base>^{tree}')" ] && same=yes || same=no
    printf 'merge exit=%s tree=%s equals base tree: %s\n' "$st" "$first" "$same"
    exit "$st"
  )
fi
```

`mktemp -d` uses `$TMPDIR`; when that lies inside the repository or a worktree, point `TMPDIR` elsewhere for this command.
These two variables are set only inside that subshell.
They are the one exception to the environment guard, and they must not leak into any other command.

| Printed line | Meaning | Outcome |
| --- | --- | --- |
| `merge-driver: merge not run` | A merge would run a configured program | Kept, `merge-driver` |
| `merge exit=0 ... equals base tree: yes` | Merging changes nothing | Evidence `patch-per-commit` or `patch-aggregate`; candidate |
| `merge exit=0 ... equals base tree: no` | Merging would change the base | Kept, `unconfirmed-patch` |
| `merge exit=1 ...` | Merging conflicts | Kept, `unconfirmed-patch` |
| `unreadable`, or no line | The check failed | Not assessed, `unreadable` |

For `unconfirmed-patch`, report the matching base commits and whether the merge changed the base or conflicted.

## What the evidence does and does not show

State this beside every patch-match candidate, in these terms:

- Per-commit: every commit unique to the branch has a commit with the same text in the base's history.
- Aggregate: the branch's whole change since the merge-base has the same text as base commit `<commit>`;
  changes the branch made and then undid are not compared.
- Both: merging the branch now would not change the base.
  That does not show its content is still present at the base tip; the base may have changed or dropped it since.

A branch whose squash was later edited on the base on the same lines is Kept.
That is over-retention by design: the check cannot tell it from unmerged work.

## Unsupported repository shapes

Check these once, before judging any branch:

| Shape | Check | Effect |
| --- | --- | --- |
| Shallow | `G rev-parse --is-shallow-repository` prints `true` | Every non-ancestor branch is Not assessed, `unsupported-repo`; say that history is incomplete |
| Partial clone | `extensions.partialclone` or any `remote.<name>.promisor` is set | Non-ancestor branches and all worktrees are Not assessed, `unsupported-repo`; the queries could fetch |
| Graft | `info/grafts` exists in the common directory | All branches and worktrees are Not assessed, `unsupported-repo` |
| Replace refs | `G for-each-ref refs/replace` prints anything | No effect on results, because `G` ignores them; note it in the proposal |
| Old Git | `merge-tree --write-tree` or `patch-id --verbatim` is unavailable | Every non-ancestor branch is Not assessed, `unsupported-repo` |
