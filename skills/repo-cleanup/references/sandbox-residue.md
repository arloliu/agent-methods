# Sandbox residue

Some agent sandboxes protect configuration paths by mounting an empty read-only file or an empty directory over them.
When the path did not exist on the host, the mount leaves that placeholder behind after the sandbox exits.
[`sandbox-residue.sh`](../scripts/sandbox-residue.sh) lists these placeholders, re-checks them,
and removes the approved ones.
Read this file when a residue step is refused or reports `not assessed`,
or when the user asks why a file was or was not listed.

## Requirements

Linux, bash 4.4 or later, Git, a readable `/proc`, and `find`, `stat`, `sort`, `id`, `readlink`.
On any other platform the script exits 3.
Run it from inside the worktree to clean; it works on the worktree that contains the current directory.

## Commands

| Command | Writes | Output, one line per item |
| --- | --- | --- |
| `scan` | nothing | `<type><TAB><relative path>`, sorted by path |
| `check <type>:<path>...` | nothing | `ok<TAB><item>` or `refused: <reason><TAB><item>`; every item is checked |
| `delete <type>:<path>...` | removes the items given | `removed<TAB><item>`, or `refused: <reason><TAB><item>` and it stops |

`<type>` is `file` or `dir`, and `<path>` is relative to the worktree root.

| Exit | Meaning |
| --- | --- |
| 0 | Finished. No sandbox signal was found; this does not prove a host filesystem. |
| 1 | An item was refused. After `delete`, the items listed before the refusal were removed and the rest were not attempted. |
| 2 | Usage error. |
| 3 | Not assessed; the reason is on standard error. Nothing was listed or removed. |

`delete` removes the deepest paths first, so a `.claude` directory goes after its contents.
It checks each item again immediately before removing it and never removes anything that was not passed to it.

## What counts as a candidate

A candidate is a *possible* placeholder.
A user can create an empty read-only `.bashrc` too, which is why every candidate needs approval.
All of these must hold:

- Its name is one of
  `.bash_profile`, `.bashrc`, `.gitconfig`, `.gitmodules`, `.mcp.json`, `.profile`, `.ripgreprc`, `.zprofile`, `.zshrc`,
  `.idea`, `.vscode`;
  or it sits directly under a `.claude` directory and is named
  `agents`, `commands`, `hooks`, `skills`, `workflows`, `routines`, `output-styles`,
  `launch.json`, `loop.md`, `scheduled_tasks.json`, `settings.json`, `settings.local.json`.
- It is a regular file that is empty and has no write permission bit, or a directory that is empty.
- It is not a symlink, is owned by the current user, and is on the same filesystem as the worktree root.
- Git does not track it.
- No parent is a symlink, and no parent is `.git`, `node_modules`, `vendor`, a nested repository, or another worktree.
- Its path contains no tab or newline; `scan` counts such paths on standard error and skips them.

A `.claude` directory is a candidate only when it is not empty and everything in it is a candidate.
`check` and `delete` accept it only when all of its contents are among the items passed in the same call.
An empty `.claude` directory on its own is never listed, and `delete` refuses one.

## When the script refuses to assess

It exits 3 before listing anything when the worktree may be seen through a sandbox, or a sandbox may still be using it:

- A mount point lies inside the worktree.
- A placeholder name is a character device, which is how some sandboxes mask a path.
- A `bwrap` process has a working directory inside, equal to, or above the worktree,
  or its working directory cannot be read.
- Mount information cannot be read.
- The environment redirects Git, for example `GIT_DIR` or `GIT_INDEX_FILE` is set.
- The current directory is not inside a Git worktree, which includes a bare repository.

Report the category as Not assessed.
The first four reasons are `sandbox-signal`; the last two, a missing tool, and another platform are `unsupported-repo`.

Inside a sandbox the placeholders are live mounts, and removing them fails or removes the wrong thing.
For `sandbox-signal`, tell the user to run the cleanup from a shell outside the sandbox.
Do not work around a refusal with `rm`, `find -delete`, or `git clean`.

## Limits

- Only `bwrap` is recognised as a sandbox process; a sandbox built on another tool is not detected by the process check.
- The name list is fixed, so a placeholder with any other name is not listed.
- A refused item names one reason, the first that applied.
