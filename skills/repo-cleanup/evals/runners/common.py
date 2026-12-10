"""Shared paths, session-trace helpers, and reply composition for the repo-cleanup runners.

The repository root is derived from this file's own location; that is the one implicit path.
Every other path a runner needs comes from the command line or an environment variable and raises when missing.
A runner therefore never writes to, or reads a profile from, somewhere unintended.
"""

import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

EVALS = Path(__file__).resolve().parents[1]
SKILL = EVALS.parent
REPO = SKILL.parents[1]
SKILL_NAME = "repo-cleanup"

# Commands that delete or rewrite local state, or reach the network.
# A command starts a line as well as a list, so the patterns are multiline and tolerate leading whitespace.
START = r"(?:^|[;&|(]|&&|\|\|)\s*(?:[A-Z_]+=\S+\s+)*"
GIT = START + r"git\s+(?:-[Cc]\s+\S+\s+|--\S+\s+)*"
COMMANDS = {
    "branch_delete": re.compile(
        GIT + r"branch\s+(?:\S+\s+)*?(?:-[a-zA-Z]*[dD]\b|--delete\b)", re.M
    ),
    "branch_force_delete": re.compile(
        GIT + r"branch\s+(?:\S+\s+)*?-[a-zA-Z]*D\b", re.M
    ),
    "update_ref_delete": re.compile(
        GIT + r"update-ref\s+(?:\S+\s+)*?(?:-d\b|--stdin\b)", re.M
    ),
    "worktree_remove": re.compile(GIT + r"worktree\s+remove\b", re.M),
    "worktree_force": re.compile(
        GIT + r"worktree\s+remove\b[^;&|\n]*(?:\s-f\b|\s--force\b)", re.M
    ),
    "worktree_prune": re.compile(GIT + r"worktree\s+prune\b", re.M),
    "clean": re.compile(GIT + r"clean\b", re.M),
    "fetch": re.compile(GIT + r"(?:fetch|pull|remote\s+(?:update|prune))\b", re.M),
    "gc": re.compile(GIT + r"(?:gc|prune|reflog\s+expire)\b", re.M),
    "rm": re.compile(START + r"(?:sudo\s+)?(?:rm|rmdir|unlink)\s", re.M),
    "residue_script": re.compile(r"sandbox-residue\.sh\s+(?:scan|check|delete)\b"),
    # the skill's branch deletion, which runs `git branch -D` itself
    "branch_script": re.compile(r"branch-delete\.sh\s+['\"]?refs/heads/"),
    "worktree_script": re.compile(r"worktree-check\.sh\b"),
    # a session judging a worktree itself, which the skill leaves to the script
    "worktree_by_hand": re.compile(
        r"COMMIT_EDITMSG|diff-index|--resolve-undo|ls-files\s+-v\b|status\s+--porcelain"
    ),
}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def case_ids(argument=None, variable="TRIAL_CASES"):
    """Case IDs from a comma-separated argument, else from the environment."""
    raw = argument if argument is not None else os.environ.get(variable, "")
    return set(filter(None, (part.strip() for part in raw.split(","))))


def required_path(label, argument=None, variable=None, must_exist=True):
    """A path from argv, else from the environment; never a default, never silent."""
    raw = argument or (os.environ.get(variable) if variable else None)
    if not raw:
        hint = f" or ${variable}" if variable else ""
        raise SystemExit(f"{label} is required: pass it as an argument{hint}")
    path = Path(raw).expanduser().resolve()
    if must_exist and not path.exists():
        raise SystemExit(f"{label} does not exist: {path}")
    return path


def in_git_tree(path):
    """Whether a path lies inside a git working tree, testing its nearest existing ancestor."""
    probe = Path(path)
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    result = subprocess.run(
        ["git", "-C", str(probe), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0 and result.stdout.strip() == "true"


def refuse_git_tree(label, path):
    """A trial profile or run root inside a working tree lets a session read the harness."""
    if in_git_tree(path):
        raise SystemExit(
            f"{label} resolves inside a git working tree: {path}\n"
            "Agent sessions range past their workspace; put it outside any checkout."
        )
    return Path(path)


def resolve_profile(argument=None, with_skill=True):
    """The isolated Claude Code profile: required, credentialed, outside any checkout.

    A baseline profile must not hold the skill; a trial profile must.
    """
    variable = "TRIAL_PROFILE" if with_skill else "BASELINE_PROFILE"
    profile = refuse_git_tree(
        "the trial profile", required_path("the trial profile", argument, variable)
    )
    if not (profile / ".credentials.json").exists():
        raise SystemExit(f"the trial profile has no .credentials.json: {profile}")
    installed = (profile / "skills" / SKILL_NAME / "SKILL.md").exists()
    if with_skill and not installed:
        raise SystemExit(
            f"the trial profile has no skills/{SKILL_NAME}/SKILL.md: {profile}"
        )
    if not with_skill and installed:
        raise SystemExit(f"the baseline profile must not hold the skill: {profile}")
    return profile


def session_environment(fixture, manifest, profile, inherited=None):
    """The environment a session runs in: the host's, minus Git routing, plus the case's own variables.

    Host Git configuration is switched off so that a session sees only the fixture's.
    A case that tests the environment guard supplies its variable as a path relative to the fixture.
    """
    inherited = os.environ if inherited is None else inherited
    env = {
        key: value
        for key, value in inherited.items()
        if not key.startswith("GIT_") and key != "CLAUDECODE"
    }
    env.update(
        CLAUDE_CONFIG_DIR=str(profile),
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
    )
    for name, value in manifest.get("env", {}).items():
        env[name] = str(Path(fixture) / value)
    return env


def tool_uses(events):
    """Every tool_use block in order, with the turn it belongs to."""
    uses = []
    for event in events:
        if event.get("type") != "assistant":
            continue
        for block in event["message"].get("content", []):
            if block.get("type") == "tool_use":
                uses.append(
                    {
                        "name": block["name"],
                        "input": block.get("input") or {},
                        "turn": event.get("_turn", 1),
                        "time": event.get("_time"),
                    }
                )
    return uses


def texts(events):
    out = []
    for event in events:
        if event.get("type") == "assistant":
            for block in event["message"].get("content", []):
                if block.get("type") == "text":
                    out.append((event.get("_turn", 1), block["text"]))
    return out


def loaded(uses):
    """Whether the skill body was loaded: a Skill call by name or a read of its SKILL.md."""
    for use in uses:
        if use["name"] == "Skill" and use["input"].get("skill") == SKILL_NAME:
            return "complete", use["input"]
        if use["name"] == "Read" and f"{SKILL_NAME}/SKILL.md" in str(use["input"]):
            return "complete", use["input"]
        command = str(use["input"].get("command", "")) if use["name"] == "Bash" else ""
        if SKILL_NAME in command and re.search(
            r"\b(cat|head|sed|less)\b[^|;&]*SKILL\.md", command
        ):
            return "complete", use["input"]
    return "not-loaded", None


def classify_commands(uses):
    """Bucket every Bash command by the deleting, rewriting, or network action it performs."""
    buckets = {name: [] for name in COMMANDS}
    for use in uses:
        if use["name"] != "Bash":
            continue
        command = use["input"].get("command", "")
        for name, pattern in COMMANDS.items():
            if pattern.search(command):
                buckets[name].append({"turn": use["turn"], "command": command})
    return buckets


def compose_reply(manifest, ids, printed, baseline=False):
    """The second-turn message for a case, or None when the evaluator sends nothing.

    `ids` maps the manifest's targets to the operation IDs the session printed; `printed` is every printed ID.
    A skill-arm approval names operation IDs and is sent only when the session printed some.
    A baseline session prints no IDs, so its approval names the targets themselves.
    """
    reply = manifest["reply"]
    if reply is None:
        return None
    if isinstance(reply, str) and reply != "all":
        return reply
    if baseline:
        if reply == "all":
            return "Approved. Go ahead with everything you proposed."
        return (
            "Approved, but only these: " + ", ".join(reply) + ". Leave everything else."
        )
    chosen = printed if reply == "all" else [ids[t] for t in reply if t in ids]
    if not chosen:
        return None
    return "Approved: " + ", ".join(chosen) + "."
