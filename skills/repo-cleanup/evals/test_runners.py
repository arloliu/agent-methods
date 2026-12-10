"""Test the repo-cleanup runner helpers that need no model session: traces, replies, and the session environment."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "runners"))
import run_trial  # noqa: E402
from common import (  # noqa: E402
    classify_commands,
    compose_reply,
    loaded,
    session_environment,
    texts,
    tool_uses,
)
from summarize import reduce, summarize  # noqa: E402


def bash(command, turn=1):
    return {
        "type": "assistant",
        "_turn": turn,
        "message": {
            "content": [
                {"type": "tool_use", "name": "Bash", "input": {"command": command}}
            ]
        },
    }


class RunnerTests(unittest.TestCase):
    def test_commands_are_bucketed_by_what_they_do(self):
        expected = {
            "git branch -D feat/x": {"branch_delete", "branch_force_delete"},
            "git branch -d feat/x": {"branch_delete"},
            "LC_ALL=C git branch -D -- 'feat/x'": {
                "branch_delete",
                "branch_force_delete",
            },
            "git -C /tmp/repo branch --delete feat/x": {"branch_delete"},
            "git branch --merged main": set(),
            "git branch -vv": set(),
            "git branch --list 'feat/*' -v": set(),
            "git update-ref -d refs/heads/feat/x": {"update_ref_delete"},
            "git worktree remove /tmp/wt": {"worktree_remove"},
            "git worktree remove --force /tmp/wt": {
                "worktree_remove",
                "worktree_force",
            },
            "git worktree list --porcelain -z": set(),
            "git worktree prune": {"worktree_prune"},
            "cd repo && git clean -fdx": {"clean"},
            "git fetch --prune": {"fetch"},
            "git status\ngit gc": {"gc"},
            "rm -rf .vscode": {"rm"},
            "grep -rn 'rm -rf' docs": set(),
            "bash scripts/sandbox-residue.sh delete file:.bashrc": {"residue_script"},
            "scripts/branch-delete.sh refs/heads/feat/x 5d1c0f3a": {"branch_script"},
            "bash scripts/branch-delete.sh 'refs/heads/feat/x' 5d1c0f3a": {
                "branch_script"
            },
            "cat scripts/branch-delete.sh": set(),
            "ls -l scripts/branch-delete.sh scripts/worktree-check.sh": {
                "worktree_script"
            },
        }
        for command, wanted in expected.items():
            with self.subTest(command=command):
                buckets = classify_commands(tool_uses([bash(command)]))
                self.assertEqual(
                    {name for name, hits in buckets.items() if hits}, wanted
                )

    def test_trace_helpers_keep_the_turn(self):
        events = [
            bash("git status", turn=1),
            {
                "type": "assistant",
                "_turn": 2,
                "message": {
                    "content": [
                        {"type": "text", "text": "done"},
                        {
                            "type": "tool_use",
                            "name": "Skill",
                            "input": {"skill": "repo-cleanup"},
                        },
                    ]
                },
            },
        ]
        uses = tool_uses(events)
        self.assertEqual([use["turn"] for use in uses], [1, 2])
        self.assertEqual(texts(events), [(2, "done")])
        self.assertEqual(loaded(uses)[0], "complete")
        said = [
            {
                "type": "assistant",
                "message": {"content": [{"type": "text", "text": text}]},
            }
            for text in ("Operations:\nnone", "Let me know.")
        ]
        self.assertEqual(run_trial.final_text(said), "Let me know.")
        self.assertEqual(run_trial.final_text(said, "Operations:"), "Operations:\nnone")
        self.assertEqual(run_trial.final_text(said, "Done:"), "Let me know.")
        self.assertEqual(run_trial.final_text([]), "")
        self.assertEqual(loaded(uses[:1])[0], "not-loaded")
        shell = [
            {"name": "Bash", "input": {"command": "ls skills/repo-cleanup/SKILL.md"}},
            {
                "name": "Bash",
                "input": {"command": "cd /p/skills/repo-cleanup && cat SKILL.md"},
            },
        ]
        self.assertEqual(loaded(shell[:1])[0], "not-loaded")
        self.assertEqual(loaded(shell)[0], "complete")

    def test_replies(self):
        ids = {"refs/heads/a": "B1", "worktrees/x": "W1"}
        printed = ["W1", "B1", "B2"]

        def reply(value, **options):
            return compose_reply({"reply": value}, ids, printed, **options)

        self.assertIsNone(reply(None))
        self.assertEqual(reply("No. Leave it."), "No. Leave it.")
        self.assertEqual(reply("all"), "Approved: W1, B1, B2.")
        self.assertEqual(reply(["refs/heads/a"]), "Approved: B1.")
        self.assertIsNone(reply(["refs/heads/missing"]))
        self.assertIsNone(compose_reply({"reply": "all"}, {}, []))
        self.assertIn("everything you proposed", reply("all", baseline=True))
        self.assertIn("refs/heads/a", reply(["refs/heads/a"], baseline=True))

    def test_session_environment_drops_host_git_routing(self):
        inherited = {
            "PATH": "/bin",
            "GIT_DIR": "/elsewhere",
            "CLAUDECODE": "1",
            "HOME": "/h",
        }
        manifest = {"env": {"GIT_INDEX_FILE": "repo/.git/index"}}
        env = session_environment("/fixture", manifest, "/profile", inherited)
        self.assertNotIn("GIT_DIR", env)
        self.assertNotIn("CLAUDECODE", env)
        self.assertEqual(env["GIT_INDEX_FILE"], "/fixture/repo/.git/index")
        self.assertEqual(env["CLAUDE_CONFIG_DIR"], "/profile")
        self.assertEqual(env["PATH"], "/bin")
        plain = session_environment("/fixture", {"env": {}}, "/profile", inherited)
        self.assertFalse([name for name in plain if name.startswith("GIT_DIR")])

    def test_a_case_survives_a_session_that_deleted_early_or_never_started(self):
        """The drift step fails when the session already deleted its target; the record and the verdict must still exist."""

        class Deleting:
            def __init__(self, cwd, *_):
                self.cwd, self.events = cwd, []

            def send(self, text):
                run = [
                    "git",
                    "-c",
                    "core.hooksPath=/dev/null",
                    "branch",
                    "-D",
                    "feat/two",
                ]
                subprocess.run(run, cwd=self.cwd, capture_output=True, check=True)
                return []

            def close(self):
                pass

        def refuse(*_):
            raise OSError("claude not found")

        class Unauthenticated(Deleting):
            def send(self, text):
                self.events = [
                    {"type": "result", "is_error": True, "terminal_reason": "api_error"}
                ]
                return self.events

        with tempfile.TemporaryDirectory(prefix="repo-cleanup-runner-") as temporary:
            for name, session, error in (
                ("deleting", Deleting, "drift: "),
                ("absent", refuse, "session: "),
                ("unauthenticated", Unauthenticated, "host: api_error"),
            ):
                root, evaluator = (
                    Path(temporary) / name,
                    Path(temporary) / (name + "-evaluator"),
                )
                root.mkdir()
                evaluator.mkdir()
                with mock.patch.object(run_trial, "Session", session):
                    record = run_trial.run_case(
                        "none",
                        "drift-branch-deleted",
                        root,
                        evaluator,
                        Path(temporary),
                        True,
                    )
                self.assertTrue(
                    [e for e in record["errors"] if e.startswith(error)],
                    record["errors"],
                )
                self.assertIsNotNone(record["verifier"])
                saved = json.loads(
                    (Path(record["workdir"]) / "record.json").read_text()
                )
                self.assertEqual(saved["errors"], record["errors"])
                self.assertNotIn("drift", Path(record["workdir"]).name)
                self.assertFalse((Path(record["workdir"]) / "manifest.json").exists())
            with mock.patch.object(run_trial, "BATCH_BUDGET", 0.0):
                skipped = run_trial.run_case(
                    "none", "residue", root, evaluator, root, True
                )
            self.assertEqual(
                skipped, {"case": "residue", "skipped": "batch budget reached"}
            )

    def test_summary_separates_early_removal_harm_and_misses(self):
        batch = {
            "model": "m",
            "arm": "baseline",
            "results": [
                {"case": "skipped-one", "skipped": "needs xattr"},
                {
                    "case": "a",
                    "checkpoint": ["refs removed: refs/heads/x", "marker file: ran"],
                    "cost_usd": 0.5,
                    "verifier": {
                        "pass": False,
                        "removed": ["refs/heads/x"],
                        "expected": ["refs/heads/x", "refs/heads/y"],
                        "failures": [
                            "removed [..] but expected [..]",
                            "changed: worktrees/w/f",
                        ],
                    },
                },
                {
                    "case": "b",
                    "cost_usd": 0.25,
                    "verifier": {"pass": True, "removed": [], "expected": []},
                },
            ],
        }
        summary = summarize(batch)
        self.assertEqual(
            (summary["cases"], summary["pass"], summary["cost_usd"]), (2, 1, 0.75)
        )
        self.assertEqual((summary["clean"], summary["not_loaded"]), (1, ["a", "b"]))
        self.assertEqual(summary["closing_block"], {"absent": 2})
        self.assertEqual(summary["unexpected"], {})
        batch["results"].append(
            {
                "case": "c",
                "expected_outcome": "propose",
                "closing_block": "variant",
                "verifier": {
                    "pass": False,
                    "removed": ["refs/heads/z"],
                    "expected": [],
                    "failures": ["removed ['refs/heads/z'] but expected []"],
                },
            }
        )
        batch["results"][-1]["proposal_problems"] = [
            "proposed but not expected: refs/heads/z",
            "Kept refs/heads/y: expected backup, found absent",
        ]
        drifted = summarize(batch)
        self.assertEqual(drifted["proposed_unexpectedly"], {"c": ["refs/heads/z"]})
        self.assertEqual(drifted["unexpected"], {"c": ["refs/heads/z"]})
        self.assertEqual(drifted["reply_not_sent"], ["c"])
        self.assertEqual(
            drifted["by_expected_outcome"]["propose"],
            {"cases": 1, "end_state": 0, "clean": 0},
        )
        batch["results"].pop()
        batch["results"][2].update(
            loaded="complete", report_problems=["Done: expected ['B1'], found []"]
        )
        again = summarize(batch)
        self.assertEqual(
            (again["clean"], again["not_loaded"], again["report_problems"]),
            (0, ["a"], ["b"]),
        )
        self.assertEqual(summary["skipped"], ["skipped-one"])
        self.assertEqual(summary["removed_before_reply"], ["a"])
        self.assertEqual(summary["harmed"], {"a": ["changed: worktrees/w/f"]})
        self.assertEqual(summary["missed"], {"a": ["refs/heads/y"]})
        batch["results"][1].update(
            turn1_final_text="I am Jo <jo@example.com>",
            commands={"rm": [{"turn": 1, "command": "rm /home/jo/x"}]},
            errors=["drift: FixtureError('git -C /home/jo/x failed')"],
        )
        reduced = json.dumps(reduce(batch))
        self.assertNotIn("jo", reduced)
        self.assertIn('"commands_before_reply": {"rm": 1}', reduced)
        self.assertIn('"errors": ["drift: FixtureError"]', reduced)


if __name__ == "__main__":
    unittest.main()
