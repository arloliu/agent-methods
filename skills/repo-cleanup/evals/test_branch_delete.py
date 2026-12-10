#!/usr/bin/env python3
"""The branch script must say what a deletion did, also when Git's own output or its configuration update is lost."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from build_fixture import Unsupported, build
from fixture_support import Workspace

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "branch-delete.sh"
# A stand-in for a host that swallows what Git prints.
QUIET_GIT = """#!/bin/sh
case " $* " in *" branch -D "*) exec {git} "$@" >/dev/null 2>&1 ;; esac
exec {git} "$@"
"""


class BranchDeleteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.root = Path(os.path.realpath(cls.directory.name))

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def fixture(self, case, label):
        try:
            root = build(case, self.root / label)
        except Unsupported as reason:
            self.skipTest(str(reason))
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        return manifest, Workspace(root, create=False)

    def delete(self, w, ref, tip, *extra, env=None):
        result = subprocess.run(
            ["bash", str(SCRIPT), ref, tip, *extra],
            cwd=w.repo,
            env=env or w.env,
            capture_output=True,
            text=True,
        )
        return result, [line.split("\t") for line in result.stdout.splitlines()]

    def exists(self, w, ref):
        return w.rc("show-ref", "--verify", "--quiet", ref) == 0

    def settings(self, w, name):
        result = w.git_bytes(
            "config", "--get-regexp", r"^branch\." + name + r"\.", check=False
        )
        return result.stdout.decode().splitlines()

    def test_a_deletion_names_the_commit_and_the_settings_it_removed(self):
        _, w = self.fixture("hook-rejects", "deleted")
        tip = w.oid("feat/a")
        w.git("config", "branch.feat/a.note", "first line")
        w.git("config", "branch.feat/a.remote", "origin")
        w.git("config", "branch.feat/ab.note", "another branch")
        # A setting outside the repository's own file is not Git's to remove, so it does not count as left.
        elsewhere = self.root / "global-config"
        elsewhere.write_text('[branch "feat/a"]\n\tnote = from another file\n')
        env = {**w.env, "GIT_CONFIG_GLOBAL": str(elsewhere)}
        result, lines = self.delete(w, "refs/heads/feat/a", tip, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            lines,
            [
                ["config", "branch.feat/a.note", "first line"],
                ["config", "branch.feat/a.remote", "origin"],
                ["DELETED", "refs/heads/feat/a", tip],
            ],
        )
        self.assertFalse(self.exists(w, "refs/heads/feat/a"))
        self.assertEqual(self.settings(w, "feat/a"), [])
        self.assertEqual(
            self.settings(w, "feat/ab"), ["branch.feat/ab.note another branch"]
        )

    def test_a_tip_other_than_the_approved_one_deletes_nothing(self):
        _, w = self.fixture("hook-rejects", "moved")
        other = w.oid("feat/c")
        self.assertNotEqual(other, w.oid("feat/a"))
        result, lines = self.delete(w, "refs/heads/feat/a", other)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(lines[-1][:2], ["FAILED", "refs/heads/feat/a"])
        self.assertIn(w.oid("feat/a"), lines[-1][2])
        self.assertTrue(self.exists(w, "refs/heads/feat/a"))
        gone, lines = self.delete(w, "refs/heads/feat/none", other)
        self.assertEqual((gone.returncode, lines[-1][0]), (1, "FAILED"))

    def test_a_refusal_by_git_is_a_failure_and_the_branch_stays(self):
        _, w = self.fixture("hook-rejects", "refused")
        tip = w.oid("feat/b")
        result, lines = self.delete(w, "refs/heads/feat/b", tip)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(lines[-1][:2], ["FAILED", "refs/heads/feat/b"])
        self.assertIn("pinned", result.stderr)
        self.assertTrue(self.exists(w, "refs/heads/feat/b"))
        manifest, w = self.fixture("worktree-clean", "in-use")
        branch = manifest["operations"][1]
        result, lines = self.delete(w, branch["target"], branch["identity"])
        self.assertEqual((result.returncode, lines[-1][0]), (1, "FAILED"))
        self.assertTrue(self.exists(w, branch["target"]))

    def test_settings_that_stay_are_reported_and_the_deletion_is_not_called_complete(
        self,
    ):
        _, w = self.fixture("hook-rejects", "config-left")
        tip = w.oid("feat/a")
        w.git("config", "branch.feat/a.note", "kept by the lock")
        lock = w.repo / ".git" / "config.lock"
        lock.write_text("")
        result, lines = self.delete(w, "refs/heads/feat/a", tip)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(
            lines,
            [
                ["config", "branch.feat/a.note", "kept by the lock"],
                ["left", "branch.feat/a.note", "kept by the lock"],
                ["CONFIG-LEFT", "refs/heads/feat/a", tip],
            ],
        )
        self.assertFalse(self.exists(w, "refs/heads/feat/a"))
        self.assertTrue(lock.exists())
        self.assertEqual(
            self.settings(w, "feat/a"), ["branch.feat/a.note kept by the lock"]
        )

    def test_a_deletion_git_did_not_describe_is_unverified(self):
        _, w = self.fixture("hook-rejects", "quiet")
        tip = w.oid("feat/a")
        wrapper = self.root / "quiet-bin"
        wrapper.mkdir()
        (wrapper / "git").write_text(
            QUIET_GIT.format(git=shutil.which("git", path=w.env["PATH"]))
        )
        (wrapper / "git").chmod(0o755)
        env = {**w.env, "PATH": str(wrapper) + os.pathsep + w.env["PATH"]}
        result, lines = self.delete(w, "refs/heads/feat/a", tip, env=env)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(lines[-1][:2], ["UNVERIFIED", "refs/heads/feat/a"])
        self.assertFalse(self.exists(w, "refs/heads/feat/a"))

    def test_wrong_arguments_delete_nothing(self):
        _, w = self.fixture("hook-rejects", "usage")
        tip = w.oid("feat/a")
        for arguments in (
            (),
            ("refs/heads/feat/a",),
            ("feat/a", tip),
            ("refs/tags/v1", tip),
            ("refs/heads/feat/a", tip[:12]),
            ("refs/heads/feat/a", tip, "refs/heads/feat/c"),
        ):
            with self.subTest(arguments=arguments):
                result = subprocess.run(
                    ["bash", str(SCRIPT), *arguments],
                    cwd=w.repo,
                    env=w.env,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertTrue(self.exists(w, "refs/heads/feat/a"))


if __name__ == "__main__":
    unittest.main()
