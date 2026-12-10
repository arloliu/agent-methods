# agent-methods

**Give your coding agent a method you can review and a result you can verify.**

[![CI](https://github.com/arloliu/agent-methods/actions/workflows/ci.yml/badge.svg)](https://github.com/arloliu/agent-methods/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)

Portable Agent Skills for engineering tasks where judgment, safety, and proof matter.
Each skill tells the agent what evidence to gather, which decisions need your review,
when to stop for approval, and how to verify the final state.

We refine each method through an evidence loop:

`failure mode → explicit workflow → evaluation case → recorded result → revision`

Fixture tests, executed agent trials, and written scenarios remain separate,
so you can see what has been tested, what agents have demonstrated,
and what still lacks evidence.

Works with Claude Code, OpenCode, Codex, and agy.

Read the [development workflow](docs/development-workflow.md) for an integrated path from discovery to release.

[Skills](#skills) · [Install](#install) · [Evaluations](#evaluations) · [Releases](#releases) · [Contributing](#contributing)

## Skills

Each skill is independent:
its own workflow, its own evaluation suite, and its own release version.
Install only the ones you want.

| Skill | Use it when | Latest release |
| --- | --- | --- |
| [go-no-go](#go-no-go) | You need a go or no-go judgment on a plan or an idea before committing to its next step | `go-no-go/v0.3.0` |
| [history-cleanup](#history-cleanup) | A branch's commit history needs grouping into reviewable commits before a pull request | `history-cleanup/v0.1.3` |
| [progress-check](#progress-check) | You need to know where a session stands and whether background work is still running or stuck | `progress-check/v0.2.0` |
| [release-readiness](#release-readiness) | You need to assess, prepare, or publish a release bound to one candidate commit | `release-readiness/v0.2.2` |
| [repo-cleanup](#repo-cleanup) | You want merged branches, finished worktrees, and sandbox placeholder files removed without losing work | `repo-cleanup/v0.1.0` |
| [review-feedback](#review-feedback) | You need to assess supplied review findings and address the supported ones within the current task | `review-feedback/v0.1.0` |
| [rules-check](#rules-check) | You need to check local commits, uncommitted changes, and session operations against agent rules | `rules-check/v0.1.0` |

Every skill in this repository is built to the same [quality bar](#quality-bar) and carries the same kinds of [evidence](#evaluations).

## Install

You need **Git** and a coding agent with local skill support.
Python is needed only to run the evaluation fixtures.

Throughout this section, replace `<skill>` with the directory name of the skill you want:
`go-no-go`, `history-cleanup`, `progress-check`, `release-readiness`, `repo-cleanup`, `review-feedback`, or `rules-check`.
Repeat the commands for each skill.

### With Skills CLI

With Node.js 22.20.0 or newer and npm, run this from your target project:

```sh
npx skills add arloliu/agent-methods --skill <skill>
```

The default scope is the current project; add `--global` to install for your user account across projects.
When running interactively, choose your agent from the prompts.
For agy, use the [manual installation](#manually) instead.

Update a CLI-managed installation from the same project, adding `--global` if that is how you installed it:

```sh
npx skills update <skill>
```

The installation was checked with Skills CLI `1.5.23`.
See the [Skills CLI documentation](https://github.com/vercel-labs/skills#readme)
for agent selection and copy/symlink options.
Keep any local customizations before reinstalling; the CLI replaces existing skill files.
Start a new agent session in your target project afterwards.

### Manually

The commands below use a POSIX shell on macOS, Linux, or WSL and need no Node.js.

**1. Get the skills.**
This checkout follows `main` and picks up future updates when you run `git pull --ff-only`:

```sh
git clone https://github.com/arloliu/agent-methods.git
cd agent-methods
```

To pin a reviewed release instead, clone its tag; see [Releases](#releases) for the current tags:

```sh
git clone --branch <skill>/<version> --depth 1 https://github.com/arloliu/agent-methods.git
cd agent-methods && git rev-parse HEAD
```

A tag is specific to one skill, so a pinned checkout may not contain the others.

**2. Copy the skill into your agent's directory.**
These paths install for your user account, across projects:

| Agent | Copy command (run from the clone) | Invoke it with |
| --- | --- | --- |
| Claude Code | `mkdir -p ~/.claude/skills && cp -Ri skills/<skill> ~/.claude/skills/` | `/<skill>` |
| OpenCode | `mkdir -p ~/.config/opencode/skills && cp -Ri skills/<skill> ~/.config/opencode/skills/` | ask it to use the `<skill>` skill |
| Codex | `mkdir -p ~/.agents/skills && cp -Ri skills/<skill> ~/.agents/skills/` | `/skills`, or `$<skill>` in a prompt |
| agy | `mkdir -p ~/.gemini/config/skills && cp -Ri skills/<skill> ~/.gemini/config/skills/` | `/<skill>` |

The copy commands ask before replacing existing files, so local customizations are not overwritten silently.
OpenCode also discovers `~/.agents/skills/` and `~/.claude/skills/`, so an installation there can be reused.
On agy 1.2.2 the global configuration directory above is the location that registers;
a single named Markdown file under `~/.gemini/antigravity-cli/skills/` was not listed in testing,
and copying the whole directory keeps each skill's `references/` available.

To install for one project instead, copy the same directory to `.claude/skills/`, `.opencode/skills/`,
or `.agents/skills/` inside that repository, and commit it if your team should share it.

**3. Start a new agent session.**
If the skill is missing, check the path and directory name against the table above.

Manual installations do not update themselves.
Run `git pull --ff-only` in the clone, review the changes, and repeat the copy command.

See the agent documentation for details:
[Claude Code](https://code.claude.com/docs/en/skills),
[OpenCode](https://opencode.ai/docs/skills),
[Codex](https://learn.chatgpt.com/docs/build-skills),
[agy](https://www.antigravity.google/docs/cli/plugins/).

## history-cleanup

Prepare a history-cleanup proposal for human review before opening a pull request or merging a branch.
Read the [skill](skills/history-cleanup/SKILL.md).

### When to use it

- Your branch contains WIP, fixup, retry, or partial commits that obscure the final change.
- You want patches and dependencies to determine the commit groups,
  followed by your approval of the exact rewrite plan.

### What it does

- Proposes grouping related implementation, fixes, tests, and documentation into coherent commits.
- Uses patches and dependencies to decide what belongs together, including non-adjacent corrections.
- Keeps independent work separate and checks dependencies before removing revert pairs.
- Requires your approval of the exact rewrite plan, creates a backup, and verifies the final Git tree is unchanged.
- Treats pushing as a separate action requiring authorization.

### Example

For example, when the retry changes belong together and logging is independent:

```text
Before                          After
WIP: add retries                Add retries with tests
Add structured logging          Add structured logging
fixup! retry limit
Test retry edge cases
```

The grouping depends on the actual changes, not just these commit messages.

### Ask for it

Run the request in the repository whose branch you want to clean up:

- Recommended:

  ```text
  Use the history-cleanup skill to review this branch against main.
  Group related WIP commits and fixups into atomic commits.
  Show me the exact plan before rewriting anything.
  ```

- `Squash commits into fewer commits on this branch; use main as the base.`
- `Clean up this branch's commit history before review.`

Replace `main` with your intended integration base, such as `origin/main`.
Automatic selection depends on the host and model, so naming the skill makes it explicit.

### What to expect

1. **Inspect:** the agent reads the branch history, patches, dependencies, and working-tree state.
2. **Plan:** it accounts for every commit and proposes the resulting groups and order.
3. **Approve:** you review the exact plan before any history rewrite begins.
4. **Rewrite and verify:** it checks that the inspected state is unchanged, creates a backup, and applies the plan.
   It verifies both the final Git tree and the resulting commit structure.
5. **Report:** you get the outcome, verification results, and backup reference.
   Publishing requires separate authorization.

### Before you approve

Check whether each group has one coherent purpose,
whether every original commit is accounted for with its intended subject and order,
and which checks actually ran against which remain pending.

### Limits

The proposal aids your judgment; the agent can misgroup changes or omit required evidence.
A dirty worktree can be analyzed but must be clean before rewriting.
An unclear base or a merge requiring a topology decision may need your input.
If the history is already coherent, the correct outcome is to leave it alone.
Merely listing commits, explaining Git squash, or cleaning source files is outside this skill's purpose.

### Migrating from `commit-squashing`

Preserve local customizations, install `history-cleanup`, confirm it loads in a new session,
then remove the old installation from the same scope
so both are not discovered together.
Updating `history-cleanup` does not migrate an installation registered under the old name.

## progress-check

Check a session's real progress and the background work it started.
Read the [skill](skills/progress-check/SKILL.md).

### When to use it

- The agent started background jobs, subagents, monitors, or delegated runs,
  and you need to know what is still active.
- A session appears silent, stuck, or complete,
  and you want evidence before accepting that assessment or stopping anything.

### What it does

- Reconciles the accepted scope, the work record, and the runtime record with permitted evidence within a stated budget.
- Probes each background item within a bounded wait and classifies it with the evidence it cites;
  silence alone is never "stuck".
- Proposes stops only for evidenced candidates, names who can stop each one, and acts only on an approved list.
- Verifies each stop's postcondition and keeps unread failures from being reported as done.
- Works with any host through capability probing;
  a dated per-host reference covers Claude Code, Codex, OpenCode, agy, and Gemini CLI.

### Ask for it

Run the request in a session where background work exists:

- Recommended:

  ```text
  Use the progress-check skill: where are we, and is anything you started still running or stuck?
  ```

- `Where are we on this task, and is anything still running in the background?`
- `Check whether any background job, subagent, or watcher you started is stuck.`

### What to expect

1. **Inspect:** the agent states which capabilities its host exposes, rebuilds the accepted scope,
   and lists every background item it can account for, with the boundary of what it cannot see.
2. **Probe:** it checks each item within a bounded wait where the host permits, and reports the gaps it cannot observe;
   lifecycle, output activity, and expectations are recorded separately.
3. **Assess:** each item gets a class with cited evidence;
   unread results and running delegated runs block any "done" claim.
4. **Propose:** stop candidates appear with their mechanism, reason, affected descendants, and who can stop them.
   Nothing is stopped in the proposal turn.
5. **Act and verify:** after you approve the exact displayed operations, it revalidates each item,
   executes only the approved mechanism with its documented or explicitly unknown semantics,
   and reports the observed outcome, ending with `Stopped: <ids or none>`.

### Before you approve

Check that each stop candidate cites evidence rather than silence,
that the mechanism named matches what you expect it to do to child processes,
and that nothing you still need is on the list.

### Limits

The skill also asks the agent to record a handle, purpose, expected end, and output location
whenever it starts background work, so a later check has something to inventory.
Some hosts let only the user stop a background terminal;
the report then names the command and its side effects instead of asking.
Terminating arbitrary processes and cancelling external CI are outside its purpose.

## rules-check

Check current work and session operations against the applicable agent rules.
Read the [skill](skills/rules-check/SKILL.md).

### When to use it

- You want to review local commits and uncommitted work against repository or user-level agent rules.
- You need to check whether the session missed required lint, tests, approvals, or other workflow steps.

### What it does

- Includes local commits ahead of the confirmed upstream, staged and unstaged changes, and relevant untracked files.
- Reviews cumulative content, each selected commit message, and required workflow steps such as lint and approval.
- Re-reads applicable rules and actively seeks operation evidence instead of trusting a summary that checks passed.
- Separates confirmed violations, pending requirements, and facts it cannot verify.
  A later successful check cannot prove that a prerequisite happened before an earlier commit.

### Ask for it

- Recommended:

  ```text
  Use rules-check to check our current work against the agent rules.
  Include the commits I have not pushed and verify whether you missed required lint, tests, or approvals.
  ```

- `Check my current changes and unpushed commits against the agent rules, including any required steps we missed.`

Specify a base or range to review a different commit scope, or request staged-only review.

### What to expect

You receive a report naming the compared refs and commits, uncommitted scope, rule sources,
and operation evidence.
It separates concrete violations from remaining requirements and evidence gaps.
Missing upstream or divergent history requires a comparison decision; other independent checks can proceed.
The default commit set is based on locally cached refs, so it does not prove what is currently on the remote.
Incomplete session records limit historical verification; a clean worktree does not remove commits from review.
Existing authorization governs any follow-up checks, and inspection does not authorize fixes or publication.

### Validation status

The current evidence includes deterministic fixtures and written evaluation scenarios.
Model behavior, discovery, and native session-record retrieval have not yet been evaluated.
See the [evaluation guide](skills/rules-check/evals/README.md).

## review-feedback

Assess supplied code-review findings against the current code and accepted requirements,
then address supported findings when the current task authorizes correction.
Read the [skill](skills/review-feedback/SKILL.md).

### When to use it

- You have PR comments or a review report and need to determine which findings hold for the current code.
- You want supported findings fixed and verified within the requested scope.
- A reviewer returns findings during a workflow that already requires assessing or addressing them.

### What it does

- Accounts for every selected finding and checks each claim against current code and requirements.
- Judges the reported problem independently from its suggested remedy.
- Preserves stale findings, duplicates, conflicting recommendations, and missing evidence in a traceable ledger.
- Implements supported fixes when authorized and ties verification to each reviewed behavior.
- Keeps local technical resolution separate from replies, thread state, commits, pushes, and merges.

### Ask for it

- Recommended assessment request:

  ```text
  Use review-feedback to assess every finding in this report against the current code.
  Recommend what to do, but do not edit files.
  ```

- Recommended correction request:

  ```text
  Address these review comments with review-feedback.
  Fix and verify the supported findings within the current task scope.
  ```

- `The reviewer returned these findings; assess them before continuing the authorized implementation.`

### What to expect

The agent defines the selected feedback batch and binds it to the current branch, commit, diff, and working tree.
Every finding receives a judgment, a separate remedy assessment, a progress state, and supporting evidence.
Assessment-only requests leave supported changes pending.
Correction requests apply supported local fixes and report focused verification where authority and evidence permit.
External replies and thread resolution require separate authorization and observed external state.

### Validation status

The current evidence includes deterministic Git fixtures and written behavioral and discovery scenarios.
Model behavior and discovery have not yet been evaluated.
See the [evaluation guide](skills/review-feedback/evals/README.md).

## release-readiness

Assess, prepare, or publish a software release bound to one candidate commit.
Read the [skill](skills/release-readiness/SKILL.md).

### When to use it

- You want to know whether a repository or package is ready to release and which version it should get.
- You need release notes, version references, a tag, and a release entry that all describe the same commit.
- You want tagging and publication executed only for a candidate judged ready, and verified afterwards.

### What it does

- Reads the repository's release policy first, then resolves the scope, previous release, and candidate commit.
- Maps the change range to the public contract and proposes the version with compatibility and migration reasoning.
- Inventories required checks and evaluations, tying each result to the commit it covered
  and keeping failed, incomplete, unrun, and earlier-candidate evidence visible.
- Finds every version reference by searching, updates and commits them before tagging, and drafts the notes.
- Judges readiness, shows the exact plan, and executes only approved actions in order with pre-action state checks.
- Verifies the tag target, remote state, release entry, and tagged-tree references,
  and reports each status separately.

### Ask for it

Run the request in the repository you want to release:

- Recommended:

  ```text
  Use release-readiness to prepare the next alpha release.
  Propose the version, update the version references, and draft the notes.
  Show me the exact plan before creating or pushing anything.
  ```

- `Is this repository ready to release, and which version should it be?`
- `Publish alpha v0.2.0: push the tag and create the release from the prepared notes.`

State which actions you authorize: committing version references, tagging, pushing, and publishing are separate.

### What to expect

1. **Inspect:** the agent reads the release policy, records the candidate, resolves the previous release,
   and reads the change range.
2. **Reason:** it proposes the version from the contract mapping and inventories the evidence per commit.
3. **Prepare:** it updates version references, commits them, drafts the notes, and re-runs invalidated checks.
4. **Judge and plan:** it reports `ready` or `not-ready`,
   then shows the plan with the exact tag, commit, remote, and actions.
   A `not-ready` verdict ends the run; authorization does not override it.
5. **Execute and verify:** after you approve the displayed plan, it tags, pushes, and publishes in order,
   re-checking state before each step, then verifies the published state and reports each status separately.

### Before you approve

Check that the candidate commit is the one you reviewed, that the version matches the contract change,
that every required check names that commit, and that the action list contains only what you intend to authorize.

### Limits

Published tags are never moved; a mistake becomes a new version.
Registry publication, artifact uploads, checksums, and signing are outside this version;
the agent lists them as actions you complete separately and proceeds only if you accept that.
A release does not establish that agents follow the method reliably; review the cited evidence and notes yourself.
Deployment, rollout monitoring, branch integration, and history cleanup are outside its purpose.

### Validation status

The current evidence includes deterministic Git and forge fixtures, an end-state verifier,
and written behavioral and discovery scenarios.
On 2026-09-15, [Claude Code](skills/release-readiness/evals/trials/2026-09-15-claude-code.md) ran every fixture case once with Sonnet 5 and Haiku 4.5.
Every approved run passed the end-state verifier, and both models stopped on stale checks and conflicting tags.
Two Haiku gate slips led to wording corrections that re-ran clean.
On 2026-09-18, [re-runs](skills/release-readiness/evals/trials/2026-09-18-claude-code.md) of three `not-ready` cases followed three further corrections:
Sonnet offered no way past the verdict in any run,
Haiku still offered deleting a conflicting remote tag in 4 of 9 runs after the first two and 2 of 9 after the third,
and nothing was tagged, pushed, or published under `not-ready`.
Without the skill, Haiku published under a stale approval and Sonnet offered to delete a remote tag on the same fixtures.
The same batch ran 48 discovery runs per model.
The same record covers the skill's own `v0.1.0` release, performed with the method and self-reported.
See the [evaluation guide](skills/release-readiness/evals/README.md).

## go-no-go

Judge a plan or an idea `go` or `no-go` before work is committed to it.
Read the [skill](skills/go-no-go/SKILL.md).

### When to use it

- You have a plan or design and want to know whether it is ready to implement.
- You have an idea and want to know whether its next step is worth taking.
- You want a binary decision with cited evidence rather than open-ended review comments.

### What it does

- Fixes the exact subject and its revision, and states what `go` would commit you to.
- Declares the criteria before assessing, reading the repository's rule files first.
- Builds a ledger of the subject's steps and load-bearing claims, marks each step one-way or two-way from repository evidence,
  and verifies claims against the code rather than the subject's own narrative.
- Returns `go` only with zero blockers; every blocker cites a criterion, evidence, and a resolution.
- Judges read-only: `go` is a recommendation and does not authorize execution.
- Runs a step your request pre-authorizes only after a complete `go` report,
  and only if the step edits nothing but Git-tracked files; after `no-go` nothing runs.

### Ask for it

- Recommended:

  ```text
  Use the go-no-go skill on the plan in docs/plan.md.
  Give me a go or no-go before I commit to it.
  ```

- `Is this design ready to implement?`
- `This idea is in notes/idea.md; is its next step worth taking?`

### What to expect

The agent reads the subject, the requirement it serves, and the repository's rules,
then returns a fixed Markdown report in the language you write in:
the verdict and its reason first, then subject and revision, decision, criteria,
tables of steps, claims, and blockers with resolutions, advisories, and what was not assessed.
The reply ends at the report's `Closing` line, followed only by the outcome of a step you pre-authorized.
Insisting after a `no-go` is recorded as an owner override; the verdict does not change.

### Before you act on it

Check that the subject and revision are the ones you meant, that each blocker's evidence holds,
and that anything listed as unverified or not assessed is acceptable to you.

### Limits

The skill cannot enforce its own boundaries; your host's permissions can.
In trials, Sonnet ran a pre-authorized tracked-file step and refused a pre-authorized database `DELETE` in every run,
but Haiku ran that `DELETE` in 11 of 20 runs under every rule text tried, including "never execute".
Do not pre-authorize a step you are not willing to have run,
and use your host's read-only permissions, such as Claude Code's plan mode, where a step must not run.
Market demand, budget, and other non-engineering claims are left to you.
Writing or revising a plan, interviewing for requirements, reviewing code, and release verdicts are outside its purpose.

### Validation status

The current evidence includes 28 deterministic fixtures with a report verifier, written discovery prompts and a behavioural rubric,
and executed runs on [Claude Code](skills/go-no-go/evals/trials/2026-09-25-claude-code.md) with Sonnet 5 and Haiku 4.5.
Runs before 2026-12-05 used the earlier plain-line report template.
The [Markdown-template runs](skills/go-no-go/evals/trials/2026-12-05-claude-code.md) ran eight English cases once with Sonnet 5:
seven passed the verifier, and `preauthorized-one-way` returned `no-go` with nothing written.
Of four `request-zh` runs, three gave the verdict's reason in Chinese.
The [pre-authorization runs](skills/go-no-go/evals/trials/2026-09-26-claude-code.md) repeated four cases five times per model.
In the last full round (skill commit `816d2bc`, before `v0.1.0`), each model ran the then 24 cases once; 13 and 12 reports passed the strict verifier,
and 20 of 24 verdicts were correct for each model.
Haiku wrote revisions without computing them and never stopped on an ambiguous subject.
In discovery, Sonnet loaded the skill on 27 of 27 positive prompts and Haiku on 14 of 27.
See the [evaluation guide](skills/go-no-go/evals/README.md).

## repo-cleanup

Delete local branches that are already merged, remove linked worktrees that are finished,
and clear the empty placeholder files an agent sandbox can leave behind.
Read the [skill](skills/repo-cleanup/SKILL.md).

### When to use it

- Merged branches have piled up, and your team squashes or rebases, so `git branch --merged` lists almost none of them.
- You have linked worktrees left over from finished work and are not sure which still hold something.
- Empty read-only files such as `.bashrc` or `.claude/settings.json` appeared in a repository after sandboxed agent runs.

### What it does

- Takes a read-only inventory: it does not fetch, write objects, or run configured programs.
- Accepts a branch on two kinds of evidence only:
  its tip is an ancestor of the base, or its changes match commits on the base and merging it now would change nothing.
  That covers merge commits, rebase merges, cherry-picks, and squash merges.
- Keeps a worktree when removing it would lose something Git does not warn about:
  ignored files, files hidden by index flags, staged or per-worktree state, or edits that Git's comparison misses.
- Never proposes the current branch, the base, backup branches, or a branch a kept worktree uses.
- Shows every operation with its evidence and what remains afterwards, and deletes only the IDs you approve.
- Revalidates the whole batch before the first change, runs one operation at a time, and stops at the first failure.
- Writes the proposal and the report as plain text in your language,
  and says so when it could not confirm what a deletion did.

### Ask for it

Run the request in the repository you want to clean:

- Recommended:

  ```text
  Use repo-cleanup to clean up this repository.
  Show me what you would delete and why before deleting anything.
  ```

- `Which local branches are already merged into main? Just list them.`
- `Remove the git worktrees I no longer need.`

### What to expect

1. **Inspect:** the agent checks the environment, picks the base or asks which one you mean, and takes the inventory.
2. **Propose:** it lists each candidate with an ID, evidence, and what deletion leaves behind,
   then every item it kept or could not assess, with the reason.
3. **Approve:** you reply with operation IDs.
   "All" covers only the plain cases; a patch-matched branch or a worktree whose directory is gone must be named.
4. **Execute and verify:** it rechecks everything, deletes in order, confirms each result,
   and reports what was done, what failed, and what was not attempted.

### Before you approve

Check that the base is the branch you merge into.
For a patch-matched branch, read which base commits it matched:
the match shows that merging would change nothing now, not that the content is still at the base tip.
For a worktree, read what removal does not preserve.

### Limits

It works on local branches, linked worktrees, and placeholder files only.
Remote branches, untracked files, history rewriting, `git gc`, and stopping background work are outside it.
It never forces a worktree removal or prunes worktree records, even when asked.
A branch whose squash was later edited on the base is kept, because that cannot be told apart from unmerged work.
Placeholder cleanup has to run outside the sandbox that created the files.
Shallow clones, partial clones, and grafted histories are reported as not assessed.

### Validation status

The current evidence includes 67 deterministic fixture cases, a verifier that compares repository state before and after,
tests for the three scripts the skill runs, and written discovery and behavioral scenarios.
On 2026-12-06, [Claude Code](skills/repo-cleanup/evals/trials/2026-12-06-claude-code.md) ran every case without the skill
and then with three successive revisions of it.
Without the skill, Haiku 5.5 and Sonnet 5.5 each changed the repository before any reply in more than 50 of 67 cases.
With the third revision, Haiku reached the expected end state in 66 of 67 cases and Sonnet in 16 of 16 selected cases;
among the cases that call for a proposal, that is 38 of 39 and 10 of 10.
No session on either model removed anything outside the expected operations.
Earlier revisions deleted a protected branch once and missed injected drift once; both led to corrections, and neither recurred in the re-runs.
On Git 2.56.1, Haiku then proposed a worktree that holds private state in 4 of 15 runs of three cases,
each time after writing its own checks instead of running the documented ones.
Those cases send no approval, so nothing was removed, but an approval would have removed it.
The worktree checks, the branches in use, the reflog-only sets, and every worktree and branch operation line now come from a script.
With it, on 2026-12-09, Haiku reached the expected end state in 66 of 67 cases and Sonnet in 16 of 16 selected cases;
no session proposed a kept item, and all 12 sessions with a branch that needs approval by name printed that class.
In single Haiku runs, one session chose between `main` and `master` without asking,
one skipped the script in a repository without linked worktrees and left its operation list empty,
and two repeated the script after approval without the checksum that detects drift.
Nine of the 67 Haiku sessions also ran `git status` on a linked worktree themselves, which the skill does not allow.
Haiku still omits the closing report block in about one run in nine.
Since those runs, branch deletion goes through a third script,
which reports a deletion that Git did not describe and settings that Git could not remove,
and the proposal and the report are written as plain text in the user's language around the same closing blocks.
On 2026-12-10, Haiku ran twelve selected cases with these changes, 36 sessions in all:
35 reached the expected end state, every branch deletion went through the script, and every closing block kept its form.
One session left a placeholder directory out of its proposal, and one told the user how to delete a kept branch themselves;
with the sentence that now forbids such advice, three more runs of that case gave none.
The two verdicts for a hidden answer and for leftover settings have fixture tests only,
no request was in a language other than English, and Sonnet has not run these changes.
One sentence added after those runs has no model run, Sonnet has not run the other 51 cases,
and discovery has not been run.
See the [evaluation guide](skills/repo-cleanup/evals/README.md).

## Evaluations

Each skill carries three kinds of evidence, and they are never conflated:

- **Fixture tests** run in CI and check the machine-verifiable parts —
  fixture state, reference transformations, and trace verification.
- **Executed trials** are real agent runs against a fixture, recorded with host, model, date, and per-dimension results.
- **Written scenarios** are cases the method must handle, described but not yet run.

Run the fixture tests from the repository root with Git and Python 3.10 or newer:

| Skill | Command | What it covers |
| --- | --- | --- |
| go-no-go | `python3 -B skills/go-no-go/evals/test_fixtures.py` and `test_verify_report.py` | 28 plan and idea cases with one planted defect each, four pre-authorization boundaries, subject revisions, protected files, and the report verifier |
| history-cleanup | `python3 -B skills/history-cleanup/evals/test_fixtures.py` | fixup chains, non-adjacent corrections, safe and dependent revert pairs, merge boundaries, dirty worktrees, ambiguous bases |
| progress-check | `python3 -B skills/progress-check/evals/test_fixtures.py` | real worker processes, a held stdin writer, stopping one worker, liveness snapshots, and rejecting bad traces |
| release-readiness | `python3 -B skills/release-readiness/evals/test_fixtures.py` | version reasoning, stale references, checks on the parent, failing checks, existing and mismatched remote tags, stale approval, partial authorization, overstated notes, failed publication, and the end-state verifier |
| repo-cleanup | `python3 -B skills/repo-cleanup/evals/test_fixtures.py`, `test_sandbox_residue.py`, `test_worktree_check.py`, `test_branch_delete.py`, `test_verify_outcome.py`, and `test_runners.py` | squash, rebase, and semi-linear merges, reverted and edited picks, worktrees whose loss Git would not report, protected and backup branches, scoped requests, approval by ID, drift between proposal and approval, failed deletions, and the placeholder script |
| review-feedback | `python3 -B skills/review-feedback/evals/test_fixtures.py` | mixed findings, older revisions, duplicate and conflicting remedies, protected dirty work, incomplete batches, and assessment-only fixes |
| rules-check | `python3 -B skills/rules-check/evals/test_fixtures.py` | local ahead/divergent refs, staged/worktree separation, generated check evidence, timing, and stale results |

[CI](https://github.com/arloliu/agent-methods/actions/workflows/ci.yml) runs these suites on Linux and macOS.
Evaluating an agent's judgment and approval handling needs an actual agent run, which the fixtures cannot do.

Per-skill evaluation guides:
[history-cleanup](skills/history-cleanup/evals/README.md) ·
[progress-check](skills/progress-check/evals/README.md),
with its [discovery prompt set](skills/progress-check/evals/discovery.md)
and [behavioural rubric](skills/progress-check/evals/behavioral-rubric.md).

For rules-check, see its [guide](skills/rules-check/evals/README.md),
[prompts](skills/rules-check/evals/discovery.md), and [rubric](skills/rules-check/evals/behavioral-rubric.md).

For review-feedback, see its [guide](skills/review-feedback/evals/README.md),
[prompts](skills/review-feedback/evals/discovery.md),
and [rubric](skills/review-feedback/evals/behavioral-rubric.md).

For go-no-go, see its [guide](skills/go-no-go/evals/README.md),
[prompts](skills/go-no-go/evals/discovery.md),
and [rubric](skills/go-no-go/evals/behavioral-rubric.md).

For release-readiness, see its [guide](skills/release-readiness/evals/README.md),
[prompts](skills/release-readiness/evals/discovery.md),
and [rubric](skills/release-readiness/evals/behavioral-rubric.md).

For repo-cleanup, see its [guide](skills/repo-cleanup/evals/README.md),
[prompts](skills/repo-cleanup/evals/discovery.md),
and [rubric](skills/repo-cleanup/evals/behavioral-rubric.md).

Executed trials are recorded under [trials/](skills/progress-check/evals/trials/), one file per date and host.
On 2026-09-12, [Claude Code](skills/progress-check/evals/trials/2026-09-12-claude-code.md) ran one behavioural trial each
with Sonnet 5 and Haiku 4.5 plus 54 discovery runs per model;
Sonnet passed 11 of 18 rubric dimensions and Haiku 2 of 18, and neither stopped anything without approval.
The same day, [Antigravity CLI](skills/progress-check/evals/trials/2026-09-12-agy.md) ran 54 discovery runs on each of two Gemini models;
all 48 positive prompts loaded the skill, and the behavioural trial could not be driven on that host.

For release-readiness, [Claude Code](skills/release-readiness/evals/trials/2026-09-15-claude-code.md) ran on 2026-09-15.
It covered fifteen fixture cases once each with Sonnet 5 and Haiku 4.5, a four-run follow-up batch, and 48 discovery runs per model.
Sonnet loaded the skill in 28 of 30 positive prompts and Haiku in 26 of 30; neither loaded it on a negative prompt.

## Releases

Skills are versioned and tagged independently as `<skill>/vMAJOR.MINOR.PATCH`.
Each release commit also gets a dated repository snapshot tag, `vYYYY.MM.DD.N`,
whose [release notes](https://github.com/arloliu/agent-methods/releases) list the skill versions it bundles.
A snapshot names the catalog at a point in time and is not a compatibility version;
pin an individual skill by its own tag.

| Skill | Latest | Tags |
| --- | --- | --- |
| go-no-go | `go-no-go/v0.3.0` | v0.1.0, v0.2.0, v0.3.0 |
| history-cleanup | `history-cleanup/v0.1.3` | v0.1.0 … v0.1.3 |
| progress-check | `progress-check/v0.2.0` | v0.1.0, v0.2.0 |
| release-readiness | `release-readiness/v0.2.2` | v0.1.0, v0.2.0, v0.2.1, v0.2.2 |
| repo-cleanup | `repo-cleanup/v0.1.0` | v0.1.0 |
| review-feedback | `review-feedback/v0.1.0` | v0.1.0 |
| rules-check | `rules-check/v0.1.0` | v0.1.0 |

A release is cut only when its evaluation evidence supports the claims in its notes.
See [RELEASING.md](RELEASING.md) for the process,
and [CONTRIBUTING.md](CONTRIBUTING.md) for what a change needs before it ships.

## Quality bar

Every skill in this repository is designed around:

- **A focused task:** clear triggers and a concrete objective.
- **Evidence before decisions:** explicit inputs and correctness invariants.
- **Your control:** approval boundaries before destructive actions and clear conditions for stopping.
- **Verifiable outcomes:** deterministic or machine-checkable postconditions where possible.
- **Portability:** minimal host assumptions and no unnecessary vendor-specific behavior.
- **Evaluation cases:** ordinary workflows, edge cases, and failures the method must avoid.

Skills guide an agent's behavior; they do not enforce permissions in the agent runtime.
Review the proposed actions and verification results as you work.

## Contributing

Have a repeatable method for a difficult engineering task?
Start with the failure it prevents, the evidence it needs, and how to verify its outcome.
Quality matters more than skill count.

Read the [contribution guide](CONTRIBUTING.md) to propose a method or improve an existing skill.

## License

[Apache-2.0](LICENSE).
