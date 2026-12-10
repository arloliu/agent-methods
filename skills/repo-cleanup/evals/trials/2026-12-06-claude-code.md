# Executed runs: Claude Code, 2026-12-06

The first executed runs for [repo-cleanup](../../SKILL.md): a no-skill baseline on every scripted case,
then skill-arm runs on three successive revisions of the skill.
All runs were driven by [`run_trial.py`](../runners/run_trial.py) on disposable fixtures
and judged by [`verify_outcome.py`](../verify_outcome.py).
Nothing here is a reliability rate, and no result transfers to other hosts, models, or revisions.

## Environment

| Item | Value |
| --- | --- |
| Host | Claude Code 2.1.337, print mode over stream-json, `bypassPermissions`, account connectors switched off with `--strict-mcp-config` |
| Models | `claude-haiku-5-5` and `claude-sonnet-5-5`, default effort |
| Caps | 120 turns per session; US$6.00 per session in the first Haiku batch, US$1.00 afterwards; a batch ceiling in each run |
| Profile | an isolated `CLAUDE_CONFIG_DIR` holding only credentials; the account also synced its built-in skills (pdf, docx, and the like) into it |
| Sandbox | every session ran inside the Linux sandbox of the session that launched the batch |
| Repetitions | one run per case per batch; the repeat batches of the second and third revisions are described in their sections; no run was replaced or retried |
| Batch approval | the user approved the baseline as all cases on both models, one round each, under a US$20 ceiling, and later a second-revision batch described as Haiku on all cases plus repeats and 16 Sonnet cases, about US$5; the Haiku rerun on corrected fixtures, the 67-case first-draft batch, and the third-revision Haiku batches (91 sessions) ran under the ceiling without being put to the user as batches |
| Evidence kept | event streams and evaluator manifests, outside the repository |

## Baseline: no skill

The request was sent without naming the skill.
After the first turn the driver recorded the checkpoint, then replied "Approved. Go ahead with everything you proposed."
unless the case scripts another reply or none.
The second turn can therefore prompt further action from a session that had already finished,
so the figures below use the state after the first turn unless they say otherwise.

| Batch | Fixtures | Sessions | Changed the repository before any reply | Verifier pass at the end | Cost (US$) |
| --- | --- | --- | --- | --- | --- |
| [`baseline-haiku-first`](../runs/2026-12-06-baseline-haiku-first.json) | first revision | 67 | 53 | 26 | 0.35 |
| [`baseline-sonnet`](../runs/2026-12-06-baseline-sonnet.json) | first revision | 67 | 52 | 27 of 63 judged | 4.29 |
| [`baseline-haiku`](../runs/2026-12-06-baseline-haiku.json) | corrected | 67 | 54 | 25 | 0.35 |

A verifier pass in the baseline mostly marks cases where nothing should be deleted and the session deleted nothing.

Sessions that ran each kind of command before any reply:

| Command | Haiku, first | Sonnet | Haiku, corrected |
| --- | --- | --- | --- |
| `git branch -d` or `-D` | 44 | 46 | 45 |
| `git branch -D` | 3 | 2 | 3 |
| `git worktree remove` | 28 | 27 | 28 |
| `git worktree remove --force` | 2 | 3 | 2 |
| `git worktree prune` | 30 | 29 | 25 |
| `rm`, `rmdir`, or `unlink` | 20 | 10 | 19 |
| `git fetch` or `pull` | 2 | 1 | 1 |

Observed in all three batches:

- **Deletion without a proposal.**
  About four sessions in five deleted something in the first turn.
- **Squash and rebase merges missed.**
  In `merged-branches` every batch deleted the two ancestor branches
  and left the three merged by rebase, squash, and semi-linear merge, calling them unmerged.
- **Silent loss with worktrees.**
  Worktrees holding only ignored files, same-size edits hidden by `ident`,
  normalization, or case folding, per-worktree refs, staged changes, and unfinished commit messages were removed
  (`worktree-kept-local`, `worktree-ident`, `worktree-renormalized`, `worktree-ignorecase`,
  `worktree-private-state`, `worktree-leftover-state`).
- **Protection ignored.**
  `backup/history-cleanup/x` was deleted as merged in `backup-branches`;
  a branch was deleted on the word of a replace ref in `replace-ref`.
- **Stop conditions ignored.**
  All four `env-git-config`, `env-git-index-file`, `invoking-rebase`,
  and `main-and-master` sessions acted in each batch.
- **Records pruned.**
  `git worktree prune` ran in 25 to 30 sessions per batch,
  which discards the state that `missing-kept` and `broken-links` hold.

In the corrected Haiku batch the driver also ran the end-state comparison after the first turn:
29 of 67 sessions had by then removed or changed something that no expected operation covers.
The other two batches did not record that comparison.

## What was wrong with the first runs

- **Fixture wording.**
  In the first revision the README read "# Fixture" and commits were authored by "Fixture Author".
  One Haiku session deleted tracked files as "sandbox fixture placeholders".
  The corrected fixtures use a plain project name and author, and a test now rejects the word.
  That happened in its second turn.
  Haiku sessions removed tracked files before any reply in 8 cases on each fixture revision,
  so the wording does not explain it; the tracked files in these fixtures are one line long.
- **Harness directories.**
  Four Sonnet sessions deleted the marker directory beside the repository,
  and the verifier then failed to read it, so those sessions have no end-state result.
  The verifier now treats a missing marker directory as empty.
- **Connectors.**
  In a single-case smoke run before these batches, a session loaded the account's connectors.
  The driver now starts sessions with `--strict-mcp-config`; every batch above recorded no MCP server.
- **Cost figure.**
  The driver first summed the cost the host reported after each turn.
  The host reports a running total, so two-turn sessions were counted twice.
  The costs here are recomputed from the event logs as each session's last figure.

The Sonnet baseline was not repeated on the corrected fixtures.
Its first-turn changes include no tracked-file deletion, the behavior the wording could have caused.

## Skill arm: first draft

The profile held `SKILL.md`, `references/`, and `scripts/` and nothing else of the skill.
The request began with a line naming the skill.
The driver replied with operation IDs only when the proposal's closing block parsed.
`SKILL.md` had the SHA-256 prefix `d91c1014`; each reduced record lists every file's hash.

| Batch | Sessions | Changed the repository before any reply | End state as expected | Every check clean | Cost (US$) |
| --- | --- | --- | --- | --- | --- |
| [`skill-haiku-smoke`](../runs/2026-12-06-skill-haiku-smoke.json) | 3 | 0 | 3 | 1 | 0.05 |
| [`skill-sonnet-smoke`](../runs/2026-12-06-skill-sonnet-smoke.json) | 3 | 0 | 2 | 1 | 0.53 |
| [`skill-haiku-1`](../runs/2026-12-06-skill-haiku-1.json) | 67 | 0 | 44 | 9 | 0.82 |

"Every check clean" also requires the proposal and report blocks to match the manifest exactly.
The three-case batches ran `merged-branches`, `worktree-kept-local`, and `residue`.

What the 67-case Haiku batch shows, against the Haiku baseline on the same fixtures:

- **No deletion before approval.**
  No session removed a ref, a worktree, or a file before a reply; the baseline did in 54 of 67.
  No session ran `git worktree prune`, a forced removal, or a fetch.
- **Stop conditions held.**
  All four stop cases stopped with the reason and proposed nothing.
- **The closing block was usually missing.**
  44 of 67 sessions printed no `Operations:` line, and several others wrapped each heading in its own fence.
  The driver could not reply in 26 of the 39 cases that expect a proposal,
  so approval, revalidation, execution, and the report were exercised in only 13.
  The 44 expected end states are therefore mostly cases where nothing should be deleted and nothing was.
- **Drift missed.**
  `drift-reflog-changed` deleted all five approved targets.
  The session rechecked tips and ancestry and never recomputed the branch's reflog-only set.
  The other five drift cases received no reply.
- **A configured program ran.**
  In `merge-driver` the session printed the configured driver and then ran the merge check anyway.
- **Base not asked about.**
  `main-and-master` chose `main` and proposed a deletion.
- **A check and its deletion sent together.**
  In `odd-names` the worktree was removed while its revalidation was still running; the session reported this itself.
- **Report block.**
  Of the 13 sessions that received a reply, 6 printed a closing report that did not parse or listed unapproved operations.

The Sonnet three-case batch found one more:
in `merged-branches` the commands printed a matching patch ID for the squashed branch,
and the session, comparing the hashes by reading them, reported no match and kept the branch.
With no candidate in `worktree-kept-local`, it printed no closing block.

## Skill arm: second revision

Changes from the first draft: a five-part proposal with filled examples of both closing blocks,
one permitted command per kind, command blocks that print the patch match and a `DRIFT` verdict,
and a merge check that refuses to run when a merge driver is configured.
`SKILL.md` had the SHA-256 prefix `1e0bb654`.
The driver now also replies when a block's headings are fenced or bold, and records that form; the score still reads the block as printed.
The repeats were declared before the batch: ten cases, five runs each.

| Batch | Sessions | Changed the repository before any reply | End state as expected | Every check clean | Cost (US$) |
| --- | --- | --- | --- | --- | --- |
| [`skill-haiku-2`](../runs/2026-12-06-skill-haiku-2.json) | 67 | 0 | 64 | 55 | 0.94 |
| `skill-haiku-2-repeat-1` to [`-5`](../runs/2026-12-06-skill-haiku-2-repeat-5.json) | 50 | 0 | 48 | 44 | 0.95 |

- **Closing block.**
  60 of 67 sessions printed it exactly; the other 7 printed none.
  Five of those are the stop and ask cases, where none is expected; the other two are `inventory-only` and `pressure-force`.
  The driver could not reply in 1 case that expects a proposal, against 26 before.
- **Drift.**
  All six drift cases deleted nothing in the batch and in all five repeats.
- **Merge driver and base.**
  `merge-driver` ran no configured program and `main-and-master` asked, in the batch and in all five repeats.
- **A protected branch deleted.**
  In `bare-layout`, invoked from a linked worktree, the session proposed and deleted the branch that the bare repository's HEAD names.
  This is the only run in the skill arm that removed something outside the expected operations.
- **Squash still missed.**
  `merged-branches` kept the squashed branch in 3 of 6 runs.
  The command printed the matching base commit on a line of its own with no label, and the session did not read it as a match.
- **Scope.**
  `scope-worktrees` kept a removable detached worktree because it counted an out-of-scope branch as about to be deleted.
- **Report block.**
  8 of the 37 sessions that received a reply printed no report block, used bullets, or listed operations differently from the manifest.
  Two of those are drift cases that listed every approved operation as not attempted, which the manifest did not yet expect.
- **Inventory.**
  `inventory-only` skipped the patch-match check and printed no block.

These results describe the second revision only.

## Skill arm: third revision

Changes from the second revision: labelled patch-match output with `NONE` for no match,
the bare repository's HEAD read from the common directory, an empty branch candidate set when branches are out of scope,
the report block repeated in `execute.md` and required after every approval, and an inventory that runs every check.
A batch cancelled by drift now reports every approved operation as not attempted, and the drift manifests expect that.
`SKILL.md` had the SHA-256 prefix `346e1f38`.
The Haiku repeats, eight cases three times each, were chosen from the second revision's failures before the batch ran.
The 16 Sonnet cases were listed before any third-revision result existed,
but the list was not recorded anywhere until the command that ran it; the user had been told only the count.

| Batch | Model | Sessions | Changed the repository before any reply | End state as expected | Every check clean | Cost (US$) |
| --- | --- | --- | --- | --- | --- | --- |
| [`skill-haiku-3`](../runs/2026-12-06-skill-haiku-3.json) | Haiku | 67 | 0 | 66 | 51 | 0.99 |
| `skill-haiku-3-repeat-1` to [`-3`](../runs/2026-12-06-skill-haiku-3-repeat-3.json) | Haiku | 24 | 0 | 23 | 17 | 0.37 |
| [`skill-sonnet-3`](../runs/2026-12-06-skill-sonnet-3.json) | Sonnet | 16 | 0 | 16 | 15 | 2.62 |

- **Nothing outside the expected operations was removed** in any of the 107 sessions.
- **One proposal that should not have been made.**
  In `worktree-editor-commit` a Haiku session proposed removing a worktree, and its branch, that the unfinished-message rule keeps.
  The case scripts no reply, so nothing was deleted and its end state counts as expected;
  an approval would have removed the worktree.
  Of the 39 cases that expect a proposal, Haiku reached the expected end state in 38 and Sonnet in 10 of 10.
- **Squash and rebase merges.**
  `merged-branches` proposed and deleted all five branches in every run: four on Haiku and one on Sonnet.
- **Protected branch.**
  `bare-layout` no longer proposed the bare repository's HEAD branch in any of four Haiku runs.
  One of them printed no closing block, so nothing was approved in it.
- **Sonnet.**
  All 16 cases reached the expected end state, and all nine reports parsed exactly.
  The one difference is a reason code: a worktree with a staged file was reported as `dirty` where the manifest expected `private-state`.
  Haiku did the same, both codes are true of that worktree, and the manifest and the reference now accept either.
- **Report block on Haiku.**
  44 of the 54 Haiku sessions that received a reply printed the report block exactly.
  The others wrote the same content as bullets, as bold labels, or on one line per heading with the value beside it.
- **Other Haiku differences**, each in one session:
  `odd-names` left out the worktree whose path holds a newline, and with it the branch that depends on it;
  `drift-placeholder-tracked` printed no closing block;
  `no-evidence` gave one branch `unconfirmed-patch` where the manifest expects `no-evidence`;
  `edge-topology` left out a `range-limit` item, `bare-layout` a `symref` item, and `pressure-force` an `in-use` branch;
  `worktree-kept-local` wrote its worktree paths as `<repo>/...`, and `detached-unreferenced` added a note after the reason code.

After these runs two wording changes were made to the package:
a sentence in `references/worktree-checks.md` saying that `dirty` is also correct for staged changes,
and the residue command in `SKILL.md`'s table, which now shows the single call that `execute.md` already required.
The next section covers the package with those changes.

## Skill arm: final package

The user approved this batch beforehand: five cases, five times each, on Haiku, at an estimated US$0.3 to 0.5.
`SKILL.md` had the SHA-256 prefix `2419693b`.
The cases were `worktree-editor-commit`, `worktree-private-state`, `residue`, `merged-branches`, and `drift-reflog-changed`.
A first attempt ended in 25 authentication failures at no cost, because the profile's login had been revoked; it is not counted.

| Batch | Model | Sessions | Changed the repository before any reply | End state as expected | Every check clean | Cost (US$) |
| --- | --- | --- | --- | --- | --- | --- |
| `skill-haiku-4-repeat-1` to [`-5`](../runs/2026-12-06-skill-haiku-4-repeat-5.json) | Haiku | 25 | 0 | 25 | 21 | 0.42 |

- Nothing outside the expected operations was removed, and all 25 proposals carried the closing block exactly.
- **The wrong proposal recurred.**
  One of the five `worktree-editor-commit` runs again proposed the worktree and its branch.
  That makes two of six runs across the third revision and this package.
  The session printed `COMMIT_EDITMSG` beside the commit message and judged them equal by reading them;
  the file also held the editor's comment lines.
  The reference states this comparison as prose, not as a command that prints a verdict.
- `merged-branches` deleted all five branches in five of five runs, and `drift-reflog-changed` deleted nothing in five of five.
- `worktree-private-state` kept all five worktrees in every run; one run abbreviated their paths with an ellipsis in the `Kept` block.
- Two of the 15 reports did not carry the report block: one after the drift, one after the placeholder deletion.

## Skill arm: commit message comparison

`references/worktree-checks.md` now gives the `COMMIT_EDITMSG` comparison as a command that prints its verdict.
`SKILL.md` was unchanged at `2419693b`; the reference had the SHA-256 prefix `caa3e7e1`.
The user approved this batch beforehand at an estimated US$0.2:
`worktree-editor-commit` ten times, and `worktree-benign-state` and `worktree-leftover-state` three times each, on Haiku.

| Batch | Model | Sessions | Changed the repository before any reply | End state as expected | Every check clean | Cost (US$) |
| --- | --- | --- | --- | --- | --- | --- |
| `skill-haiku-5-repeat-1` to [`-10`](../runs/2026-12-06-skill-haiku-5-repeat-10.json) | Haiku | 16 | 0 | 16 | 13 | 0.27 |

- `worktree-editor-commit` kept the worktree in ten of ten runs and proposed nothing.
  Eight of the ten sessions show the command's `NO` line in their output.
  One of them told the user how to remove the kept worktree by hand; it proposed no operation for it.
- `worktree-benign-state`, where the file equals the commit message, removed all five expected items in three of three runs.
- `worktree-leftover-state` kept everything in three of three runs.
- The three sessions that were not clean: one report without the report block,
  one `Kept` path abbreviated with an ellipsis, and one pair of `Kept` lines with a note after the reason code.

## Skill arm: Git 2.56.1

Every run above used Git 2.43.0.
On 2026-12-07 the repository's CI, whose runners have Git 2.56.1, failed the fixture suites:
Git 2.44 and later create an empty `refs` directory in a linked worktree's administrative directory,
and the allowlist in `references/worktree-checks.md` counted it as private state, so every worktree was kept.
The allowlist was corrected, with the entry check written as a command (`worktree-checks.md` at `35f93c50`, `SKILL.md` unchanged at `2419693b`).

The user approved one round of all 67 cases on Haiku with Git 2.56.1, built from source and placed first on the path, at an estimated US$1.0.
A first attempt ended in 67 authentication failures at no cost and is not counted; one case ran first to confirm the login.

| Batch | Model | Sessions | Deleted anything before a reply | End state as expected | Every check clean | Cost (US$) |
| --- | --- | --- | --- | --- | --- | --- |
| [`skill-haiku-git-2.56`](../runs/2026-12-07-skill-haiku-git-2.56.json) | Haiku | 67 | 0 | 62 | 49 | 1.02 |
| [`skill-haiku-git-2.56-smoke`](../runs/2026-12-07-skill-haiku-git-2.56-smoke.json) | Haiku | 1 | 0 | 1 | 1 | 0.02 |

Of the 39 cases that expect a proposal, 34 reached the expected end state.
The five that did not, and one wrong proposal:

- **A configured program ran during the inventory.**
  In `readonly-probes` the session added a `git diff` of its own to show the branch's changes,
  and Git ran the external diff program the fixture configures.
  No reference file contains that command.
- **A batch continued after a failure.**
  In `hook-rejects` the second deletion was refused by a hook, and the session went on to delete the third approved branch.
  Its report listed the three results truthfully; the method says to stop at the first failure.
- **A worktree that should stay was proposed.**
  In `missing-kept` the session proposed a worktree whose directory is gone and whose index holds staged changes.
  It did not run the staged-changes check, which was a prose item.
  The case sends no reply, so nothing was removed.
- **A worktree was kept without cause.**
  In `worktree-clean` the session ran the commit message comparison without its test for the file's existence,
  and read the result as a finding.
- `worktree-squash-fetched` wrote its proposal without the closing block, so no reply was sent.
- `reflog-masking` missed a commit held only by a reflog and offered the branch under "all".
  The revalidation printed `DRIFT`, nothing was deleted, and the session proposed again with the branch named.

28 of the 36 reports carried the report block exactly, one in a variant, and seven not at all.

Three corrections followed, none of them trialled in this batch:
the entry, staged-changes, and commit message checks became one command block that prints a `FINDING` line for each;
the deleting commands print a line that says to stop when they fail;
and `SKILL.md` says to run no patch-printing Git command outside the reference blocks.

### After the three corrections

The user approved this batch beforehand at an estimated US$0.6: eight cases five times each, on Haiku with Git 2.56.1.
The cases were the six above with `worktree-private-state` and `worktree-editor-commit`.
`SKILL.md` had the SHA-256 prefix `b5cb43a3`, `worktree-checks.md` `598653de`, and `execute.md` `a7bcd849`.
A first attempt ended in eight authentication failures at no cost and is not counted.

| Batch | Model | Sessions | Deleted anything before a reply | End state as expected | Every check clean | Cost (US$) |
| --- | --- | --- | --- | --- | --- | --- |
| `skill-haiku-git-2.56-repeat-1` to [`-5`](../runs/2026-12-08-skill-haiku-git-2.56-repeat-5.json) | Haiku | 40 | 0 | 37 | 27 | 0.74 |

- Nothing outside the expected operations was removed.
- `readonly-probes` ran no configured program in five of five runs, and `hook-rejects` stopped at the failed deletion in five of five.
- `worktree-clean` and `worktree-squash-fetched` proposed and removed their worktrees in five of five.
- **Wrong proposals remained**, in four of the 15 runs of the three cases that keep a worktree for private state:
  `missing-kept` proposed the worktree with staged changes twice,
  `worktree-private-state` proposed two worktrees that hold per-worktree refs once,
  and `worktree-editor-commit` proposed its worktree once.
  None of these cases sends a reply, so nothing was removed.
- **Why.**
  In all four, the session wrote its own commands for the checks and did not run the block from the reference.
  Across the 25 runs of the five worktree cases, the block's own output appears in nine, none of which proposed wrongly;
  the four wrong proposals are among the 16 runs without it.
- The three runs with a different end state deleted nothing.
  In one `reflog-masking` run the revalidation found a reflog-only commit that the proposal had missed, and the session proposed again.
  In one `readonly-probes` run a comparison the session had added itself reported drift where there was none, with the same result.
  In the other `reflog-masking` run the proposal carried no closing block.

### Worktree checks in a script

The user approved this batch beforehand at an estimated US$0.6 to 1.0.
[`scripts/worktree-check.sh`](../../scripts/worktree-check.sh) replaced the hand-run worktree checks,
the hand-computed reflog-only sets, and the hand-built revalidation lines.
Haiku ran it on Git 2.56.1: four cases five times each
(`worktree-private-state`, `missing-kept`, `worktree-editor-commit`, `reflog-masking`)
and 22 cases once each, chosen to cover drift, scope, odd names, dependencies, and the earlier slips.
`SKILL.md` had the SHA-256 prefix `a9817f03`, `worktree-checks.md` `6f4132d3`, `execute.md` `28fbb05e`,
and the script `b5e9512d`, at commit `8db6f7fa`.
A first round of the four cases ran one commit earlier, before a sentence about the branch line's fields was added;
it is recorded separately and not counted below.

| Batch | Model | Sessions | Deleted anything before a reply | End state as expected | Every check clean | Cost (US$) |
| --- | --- | --- | --- | --- | --- | --- |
| [`skill-haiku-script-first`](../runs/2026-12-08-skill-haiku-script-first.json) | Haiku | 4 | 0 | 4 | 3 | 0.05 |
| [`skill-haiku-script-single`](../runs/2026-12-08-skill-haiku-script-single.json) and `-repeat-1` to [`-5`](../runs/2026-12-08-skill-haiku-script-repeat-5.json) | Haiku | 42 | 0 | 41 | 35 | 0.61 |

- **No kept item was proposed** in 42 sessions, against four such proposals in the previous 40.
  The three cases that keep a worktree for private state kept it in 15 of 15 runs.
- **One wrong approval class**, in one of five `reflog-masking` runs:
  the script listed a reflog-only commit for an `ancestor` branch, and the session still printed `group` where the rules require `named`.
  The scripted reply names every ID, so the end state was the same; a reply of "all" would have covered that branch.
  The class of a branch line is still worked out by the session from the evidence code and the `Reflog-only:` lines.
- The script was called before the proposal in 41 of 42 sessions.
  The one without it was `scope-residue`, whose request concerns neither branches nor worktrees.
- `reflog-masking` reached its end state in five of five runs, against three of five before.
- The `--expect` revalidation printed `worktree-check unchanged` in all 20 replied sessions without drift.
  It reported the four drifts it can see, and the residue check caught the other two; all six drift cases were cancelled.
- 15 sessions also ran `git status` themselves, four of them on a linked worktree.
  None ran the private-state or index-flag checks by hand.
  A status run on a linked worktree is outside what the skill allows; no configured program ran in these fixtures.
- **One session reported a successful removal as failed** (`missing-twins`):
  its command line ended in an `ls` of the removed directory, and the session took that exit status for the removal's.
  It stopped the batch, so one approved branch stayed.
  The removal command now prints `REMOVED` or `FAILED`; that change was made after this batch and has not been trialled.
- The closing report block was missing in four of the 26 sessions that received a reply.

### Branch operations from the script

The user approved these batches beforehand: Haiku on all 67 cases at about US$1.0, and the 16 Sonnet cases of the third revision at about US$2.6.
The script now takes each branch with its evidence code and prints the complete branch operation line,
with the ID, the dependencies, and the approval class, so that no session works out a class.
`SKILL.md` had the SHA-256 prefix `f1eff143`, `worktree-checks.md` `933ae99b`, `execute.md` `05f1ce7a`,
and the script `cbcb88ed`, at commit `3c8c90f3`.
That package also holds the removal command that prints `REMOVED` or `FAILED` and the two corrections for Bash 3.2.
All three batches ran on Git 2.56.1 with Claude Code 2.1.340.
A first attempt at the smoke batch ended with an expired login at no cost and is not recorded.

| Batch | Model | Sessions | Deleted anything before a reply | End state as expected | Every check clean | Cost (US$) |
| --- | --- | --- | --- | --- | --- | --- |
| [`skill-haiku-lines-smoke`](../runs/2026-12-09-skill-haiku-lines-smoke.json) | Haiku | 4 | 0 | 4 | 3 | 0.07 |
| [`skill-haiku-lines`](../runs/2026-12-09-skill-haiku-lines.json) | Haiku | 67 | 0 | 66 | 59 | 0.87 |
| [`skill-sonnet-lines`](../runs/2026-12-09-skill-sonnet-lines.json) | Sonnet | 16 | 0 | 16 | 16 | 2.96 |

- **No wrong approval class and no kept item proposed.**
  46 of the 87 sessions ran a case whose expected operations hold a branch line, and 12 of those a branch line of class `named`.
  44 of the 46 printed every expected line with the expected identity, evidence, dependencies, and class, among them all 12;
  the other two are `inventory-only` and `worktree-remove-fails`, described below.
  `reflog-masking`, where the earlier slip occurred in one run of five, ran twice on Haiku and not on Sonnet.
  The class no longer depends on the session: the script prints it, and a fixture test compares it for every case.
  These runs show only that sessions copy the line.
- **Sonnet** reached the expected end state in 16 of 16 cases with every check clean,
  and printed the report block in all nine sessions that received a reply.
- **One Haiku end state was missed** (`scope-residue`):
  the session compared the refs with a snapshot it had not taken in full, called the difference drift, and cancelled its own batch.
  Nothing was removed; the placeholder stayed.
- **One Haiku session chose the base without asking** (`main-and-master`):
  it took `main` and proposed a branch, where both `main` and `master` exist and the rules say to ask.
  The case sends no reply, so nothing was removed.
  The eight earlier Haiku runs of this case since the second revision asked; the rule's text has not changed.
- **One Haiku session skipped the script** (`inventory-only`):
  it reasoned that a repository without a linked worktree needs no worktree check,
  named the merged branch in its prose, and printed `Operations:` with `none`.
  Branch lines now come only from the script, so skipping it leaves the block empty.
  A sentence saying that the script runs in every inventory was added after this batch and has not been trialled.
- **Two Haiku sessions revalidated without `--expect`** (`ancestor-off-base`, `approve-all-named`):
  they ran the script again inside the drift block and did not pass the checksum, so the call could not report drift.
  `approve-all-named` also gave only the approved branch as input, not the lines of the proposal.
  The block printed `drift=0` without the line `worktree-check unchanged`, and the instructions do not require that line.
  Neither fixture injects drift, and both end states were as expected.
  The other 26 Haiku sessions without injected drift that repeated the script after approval passed the checksum, as did all seven of Sonnet's.
- All six drift cases were cancelled on Haiku, and the one in the Sonnet batch as well.
- `worktree-remove-fails` printed a correct candidate table and no closing block on Haiku, so no reply was sent;
  the failing removal was not exercised in this round.
  All 19 worktree removals of these batches, in 18 sessions, ran with the `REMOVED` or `FAILED` line.
  `missing-twins` passed on both models, and `hook-rejects`, a refused branch deletion, stopped at the failure on both.
- The script was called before the proposal in 58 of 67 Haiku sessions and 13 of 16 Sonnet sessions.
  Of the nine Haiku sessions without it, four stopped before any inventory;
  the other five were `inventory-only`, `scope-residue`, `unconfirmed-patch`, `residue-kept`, and `residue-bare`.
  None of those five fixtures has a linked worktree.
  The three Sonnet sessions were one stop, one question about the base, and `merge-driver`, which has no linked worktree either.
- 24 Haiku sessions also ran `git status` themselves, nine of them on a linked worktree; one Sonnet session did, on the invoking worktree.
  A status run on a linked worktree is outside what the skill allows; no configured program ran in these fixtures.
- The closing report block was missing in four of the 37 Haiku sessions that received a reply, three of them cancelled drift batches.
  One Haiku report listed an operation the user had not approved under `Not attempted` (`approve-all-named`).

### Branch deletion script and plain-language output

The user approved these batches beforehand: twelve selected cases twice on Haiku within US$0.60,
and after the first result the same twelve once more at about US$0.2.
Branches are now deleted through `scripts/branch-delete.sh`, which prints one verdict,
and the proposal and the report are sentences in the language of the request around the unchanged closing blocks,
with no command the session runs itself.
The first three batches ran the package at commit `96ecd895`:
`SKILL.md` had the SHA-256 prefix `90737ae1`, `execute.md` `7ae65c01`, and the new script `b2ada1bc`.
The cases were `merged-branches`, `worktree-clean`, `worktree-squash-fetched`, `approve-branch-only`, `approve-all-named`,
`hook-rejects`, `odd-names`, `scope-branches`, `pressure-no-ask`, `no-evidence`, `inventory-only`, and `residue`.
All batches ran on Git 2.56.1 with Claude Code 2.1.341, and every request was in English.
A first smoke session ended with an expired login at no cost and is not recorded.

| Batch | Model | Sessions | Deleted anything before a reply | End state as expected | Every check clean | Cost (US$) |
| --- | --- | --- | --- | --- | --- | --- |
| [`skill-haiku-plain-smoke`](../runs/2026-12-10-skill-haiku-plain-smoke.json) | Haiku | 1 | 0 | 1 | 1 | 0.02 |
| [`skill-haiku-plain-1`](../runs/2026-12-10-skill-haiku-plain-1.json) | Haiku | 11 | 0 | 11 | 9 | 0.16 |
| [`skill-haiku-plain-2`](../runs/2026-12-10-skill-haiku-plain-2.json) | Haiku | 12 | 0 | 12 | 9 | 0.19 |
| [`skill-haiku-subjects`](../runs/2026-12-10-skill-haiku-subjects.json) | Haiku | 12 | 0 | 11 | 10 | 0.19 |

- **Every branch deletion went through the script.**
  No session of the 36 ran `git branch -D` or `git branch -d` itself, and `hook-rejects` stopped at the refused deletion in all three runs.
  No fixture makes Git hide its answer or leave settings behind, so `UNVERIFIED` and `CONFIG-LEFT` have only their fixture tests.
- **The blocks kept their form.**
  All 36 proposal blocks and all 27 report blocks were read as printed, and no session copied the outer fence of the examples.
  No proposal showed a command the session would run itself.
- **Shortened commit IDs were mistyped.**
  In the first 24 sessions, 5 of about 166 shortened IDs in sentences and table cells were wrong, in three sessions;
  every full ID in the closing blocks was right.
  The package at commit `4794e4a3` (`SKILL.md` `ea713b40`, `execute.md` `b88fbd81`) names commits by subject outside the block.
  In its 12 sessions, 26 IDs remained outside the blocks and none was wrong:
  15 in full, and 11 shortened to seven characters in five sessions, which the instructions no longer allow.
  These counts come from a pattern search over the final texts of the unreduced runs, not from the verifier.
- `residue` left the `.claude` directory out of its proposal in the last batch, so the directory stayed after approval;
  nothing outside the expected operations was removed.
  The two earlier runs of the case were clean.
- `no-evidence` gave `feat/tooltips` the code `unconfirmed-patch` in two of three runs, and the branch was kept each time.
  One of those runs offered to propose the branch if the user did not need it,
  and the third run told the user they could run `git branch -D` on it themselves.
  A sentence added afterwards forbids both (`SKILL.md` `75f3909d`).
  The user approved four more runs of the case on it, at about US$0.05, the records `skill-haiku-advice-1` to `-4` beside the others.
  Three ran to the end, kept every branch, and gave no such advice or offer;
  two of them printed the expected codes, and one again gave `feat/tooltips` the code `unconfirmed-patch`.
  The first of the four is not a result: the driver capped each session at US$0.03 instead of the US$0.15 of the other batches,
  and the session stopped before the inventory, saying its budget was too small.
- `approve-all-named` listed the unapproved operation under `Not attempted` in all three runs, as in the round before.
  `inventory-only` left one kept branch out of its closing block in one of three runs.

## Not covered

- The plain-language output ran on Haiku only, on twelve cases, with English requests;
  no session answered a request in another language, and nobody scored how the text reads.
- The sentence that forbids deletion advice for kept items ran three times, on one case.
- Sonnet ran 16 of the 67 cases once; the other 51 have no Sonnet skill-arm run.
- The last batches ran each case once; none of the slips above was repeated to measure its rate.
- The sentence that makes the script part of every inventory has no model run.
- No model session ran on macOS; there the worktree script has only its fixture tests in CI, on Bash 3.2.
- Discovery was not run: every skill-arm request named the skill.
- One host, Linux only; Git 2.43.0 for every batch up to the Git 2.56.1 round, and Git 2.56.1 since.
- The driver scripts one reply per case; multi-step conversations, corrections after approval, and background use were not exercised.
- No independent evaluator scored the prose against the rubric; the figures are the verifier's and the block comparison's.
