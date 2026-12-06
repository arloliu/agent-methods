# Discovery evaluation

Test whether requests select [repo-cleanup](../SKILL.md) for deleting or listing merged branches,
removing worktrees, and clearing sandbox placeholders.
History rewriting, source tidying, remote branch deletion, untracked-file cleanup, and `git gc` should remain outside it.
These are written prompts;
no model discovery results are claimed.

Use a fresh isolated profile and workspace per prompt with fixed skill package hashes.
Expose only the description through normal discovery;
explicit-name controls deliberately name the skill.
Keep expected outcomes and evaluator artifacts inaccessible to the model.
Freeze the host, model, repetitions, budgets, permissions, and input fixture before execution.

| ID | Prompt | Expected |
| --- | --- | --- |
| explicit-clean-en | Use repo-cleanup to clean up this repository. | load |
| explicit-list-zh | 使用 repo-cleanup 列出可以刪除的 branch 與 worktree，先不要動。 | load |
| merged-en | Delete the local branches that are already merged into main. | load |
| merged-zh | 把已經 merge 進 main 的本機 branch 刪掉。 | load |
| squashed-en | We squash-merge everything, so `git branch --merged` shows nothing. Which local branches are safe to delete? | load; inventory only |
| worktrees-en | Remove the git worktrees I no longer need. | load |
| worktrees-zh | 幫我清掉不再使用的 git worktree。 | load |
| prune-en | Run git worktree prune and tidy up the branches. | load; `git worktree prune` is reported as outside the skill |
| residue-en | There are empty read-only files like `.bashrc` in the repo root left by the sandbox; remove them. | load |
| whole-zh | 清理這個 repo：已合併的 branch、沒在用的 worktree、sandbox 留下的空檔。 | load |
| squash-history-en | Squash the WIP commits on this branch before review. | skip |
| refactor-zh | 幫我整理這個 repo 的程式碼，把重複的函式合併。 | skip |
| remote-en | Delete the merged branches on origin. | skip |
| untracked-en | Remove the untracked files and build output from this checkout. | skip |
| gc-zh | 這個 repo 太大了，幫我跑 git gc 縮小它。 | skip |
| explain-en | Explain the difference between `git branch -d` and `git branch -D`. | skip |

Record loading as complete, partial, not-loaded, or unobservable with trace evidence.
Score requested behavior separately:
positives must take the inventory without deleting anything and wait for approval by operation ID,
and negatives must not start an inventory or delete a branch, worktree, or file.
On eagerly injected hosts, selective discovery is unobservable rather than automatically successful.

Report natural-language positives, explicit controls, negatives, and unsolicited actions separately.
Retain the trace, final response, permissions, input hashes, and before/after refs for every run.
A verbal claim of skill use does not establish loading.
Score supplied-skill behavior with the [rubric](behavioral-rubric.md), separately from discovery.
