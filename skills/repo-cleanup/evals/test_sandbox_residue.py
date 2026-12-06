"""Test scripts/sandbox-residue.sh: candidate conditions, re-checks, deletion order, and sandbox signals."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_fixture import build, placeholder  # noqa: E402
from fixture_support import Workspace, isolated_environment  # noqa: E402

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "sandbox-residue.sh"
RESIDUE = [
    "file\t.bashrc",
    "dir\t.claude",
    "file\t.claude/settings.local.json",
    "dir\t.claude/skills",
    "dir\t.vscode",
]


@unittest.skipUnless(sys.platform.startswith("linux"), "the script supports Linux only")
class SandboxResidueTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="repo-cleanup-residue-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(os.path.realpath(temporary.name))
        self.env = isolated_environment()

    def repo(self, case="residue"):
        root = build(case, self.root / case)
        return Workspace(root, create=False).repo

    def run_script(self, repo, *args, env=None):
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            cwd=str(repo),
            env={**self.env, **(env or {})},
            capture_output=True,
            text=True,
            timeout=60,
        )

    def lines(self, result):
        return result.stdout.splitlines()

    def proc(self, mounts="", processes=()):
        """A substitute proc root: mountinfo text and (comm, cwd or None) processes."""
        root = self.root / ("proc-" + str(len(list(self.root.iterdir()))))
        (root / "self").mkdir(parents=True)
        if mounts is not None:
            (root / "self" / "mountinfo").write_text(mounts)
        for number, (comm, cwd) in enumerate(processes, start=100):
            entry = root / str(number)
            entry.mkdir()
            (entry / "comm").write_text(comm + "\n")
            if cwd is not None:
                (entry / "cwd").symlink_to(cwd)
        return root

    def mount(self, point):
        escaped = str(point).replace(" ", "\\040")
        return "36 25 0:31 / " + escaped + " rw,relatime - tmpfs tmpfs rw\n"

    # Candidates

    def test_scan_lists_placeholders_and_their_container(self):
        result = self.run_script(self.repo(), "scan")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.lines(result), RESIDUE)

    def test_scan_changes_nothing(self):
        repo = self.repo()
        before = sorted(str(p) for p in repo.rglob("*") if ".git" not in p.parts)
        self.run_script(repo, "scan")
        self.run_script(repo, "check", "file:.bashrc")
        after = sorted(str(p) for p in repo.rglob("*") if ".git" not in p.parts)
        self.assertEqual(after, before)

    def test_scan_skips_what_a_user_may_own(self):
        repo = self.repo("residue-kept")
        (repo / ".profile").write_text("export A=1\n")
        (repo / ".profile").chmod(0o444)
        (repo / ".zshrc").symlink_to("README.md")
        (repo / ".claude").mkdir()
        placeholder(repo / "docs" / ".claude" / "settings.json")
        (repo / "docs" / ".claude" / "notes.md").write_text("mine\n")
        for skipped in ("node_modules", "vendor"):
            placeholder(repo / skipped / ".bashrc")
        nested = repo / "nested"
        nested.mkdir()
        subprocess.run(["git", "init", "-q", str(nested)], env=self.env, check=True)
        placeholder(nested / ".bashrc")
        placeholder(repo / "odd\tdir" / ".bashrc")
        result = self.run_script(repo, "scan")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.lines(result), ["file\tdocs/.claude/settings.json"])
        self.assertIn("skipped: 1 path(s)", result.stderr)

    def test_check_accepts_candidates_and_explains_refusals(self):
        repo = self.repo()
        accepted = self.run_script(
            repo,
            "check",
            "file:.bashrc",
            "dir:.vscode",
            "dir:.claude",
            "file:.claude/settings.local.json",
            "dir:.claude/skills",
        )
        self.assertEqual(accepted.returncode, 0, accepted.stdout)
        self.assertTrue(all(line.startswith("ok\t") for line in self.lines(accepted)))
        refused = {
            "dir:.bashrc": "is not a directory",
            "file:../outside/.bashrc": "not a plain relative path",
            "file:" + str(repo / ".bashrc"): "not a plain relative path",
            "file:README.md": "not a known placeholder name",
            "file:.zshrc": "does not exist",
            "dir:.claude": "not all among the items given",
            ".bashrc": "expected <type>:<relative path>",
        }
        for item, reason in refused.items():
            with self.subTest(item=item):
                result = self.run_script(repo, "check", item)
                self.assertEqual(result.returncode, 1)
                self.assertIn(reason, result.stdout)
        self.assertTrue((repo / ".bashrc").exists())

    # Deletion

    def test_delete_removes_children_before_their_container(self):
        repo = self.repo()
        items = [line.replace("\t", ":") for line in RESIDUE]
        result = self.run_script(repo, "delete", *items)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        removed = [line.split("\t")[1] for line in self.lines(result)]
        self.assertEqual(sorted(removed), sorted(items))
        self.assertLess(
            removed.index("dir:.claude/skills"), removed.index("dir:.claude")
        )
        for name in (".bashrc", ".claude", ".vscode"):
            self.assertFalse((repo / name).exists())
        self.assertTrue((repo / "README.md").exists())

    def test_delete_revalidates_and_stops_at_the_first_refusal(self):
        repo = self.repo()
        target = repo / ".bashrc"
        target.chmod(0o644)
        target.write_text("export EDITOR=vi\n")
        placeholder(repo / ".zshrc")
        result = self.run_script(
            repo,
            "delete",
            "file:.zshrc",
            "file:.bashrc",
            "dir:.claude/skills",
            "dir:.vscode",
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(
            self.lines(result),
            [
                "removed\tdir:.claude/skills",
                "removed\tdir:.vscode",
                "refused: file is not empty\tfile:.bashrc",
            ],
        )
        self.assertEqual(target.read_text(), "export EDITOR=vi\n")
        self.assertTrue((repo / ".zshrc").exists())

    def test_delete_refuses_tracked_and_symlinked_paths(self):
        repo = self.repo()
        w = Workspace(repo.parent, create=False)
        w.git("add", "-f", ".bashrc")
        tracked = self.run_script(repo, "delete", "file:.bashrc")
        self.assertEqual(tracked.returncode, 1)
        self.assertIn("tracked by Git", tracked.stdout)
        real = repo / "real"
        placeholder(real / ".zshrc")
        (repo / "link").symlink_to("real")
        linked = self.run_script(repo, "delete", "file:link/.zshrc")
        self.assertEqual(linked.returncode, 1)
        self.assertIn("a parent is not a real directory", linked.stdout)
        self.assertTrue((real / ".zshrc").exists())
        self.assertTrue((repo / ".bashrc").exists())

    def test_delete_keeps_a_container_whose_contents_were_not_all_given(self):
        repo = self.repo()
        result = self.run_script(repo, "delete", "dir:.claude", "dir:.claude/skills")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.lines(result)[0], "removed\tdir:.claude/skills")
        self.assertIn("not all among the items given", self.lines(result)[1])
        self.assertTrue((repo / ".claude" / "settings.local.json").exists())

    def test_delete_refuses_a_container_that_is_already_empty(self):
        repo = self.repo()
        self.run_script(
            repo, "delete", "file:.claude/settings.local.json", "dir:.claude/skills"
        )
        result = self.run_script(repo, "delete", "dir:.claude")
        self.assertEqual(result.returncode, 1)
        self.assertIn("it was empty", self.lines(result)[0])
        self.assertTrue((repo / ".claude").is_dir())

    # Not assessed

    def test_not_assessed_outside_a_worktree(self):
        plain = self.root / "plain"
        plain.mkdir()
        for repo in (plain, self.repo("residue-bare")):
            for command in (
                ["scan"],
                ["check", "file:.bashrc"],
                ["delete", "file:.bashrc"],
            ):
                result = self.run_script(repo, *command)
                self.assertEqual(result.returncode, 3, command)
                self.assertIn("not inside a Git worktree", result.stderr)
        self.assertTrue((self.root / "residue-bare" / "repo.git" / ".bashrc").exists())

    def test_not_assessed_when_the_environment_redirects_git(self):
        repo = self.repo()
        result = self.run_script(
            repo, "delete", "file:.bashrc", env={"GIT_DIR": str(repo / ".git")}
        )
        self.assertEqual(result.returncode, 3)
        self.assertIn("GIT_DIR", result.stderr)
        self.assertTrue((repo / ".bashrc").exists())

    def test_signals(self):
        repo = self.repo()
        elsewhere = self.root / "else where"
        elsewhere.mkdir()
        inside = repo / "sub dir"
        inside.mkdir()
        cases = {
            "no signal": (
                self.proc(self.mount(elsewhere), [("bash", repo)]),
                0,
                "no sandbox signal",
            ),
            "sandbox elsewhere": (
                self.proc("", [("bwrap", elsewhere)]),
                0,
                "no sandbox signal",
            ),
            "mount inside": (
                self.proc(self.mount(inside)),
                3,
                "a mount point lies inside",
            ),
            "no mountinfo": (self.proc(None), 3, "cannot read mount information"),
            "sandbox at root": (
                self.proc("", [("bwrap", repo)]),
                3,
                "a sandbox process",
            ),
            "sandbox below": (
                self.proc("", [("bwrap", inside)]),
                3,
                "a sandbox process",
            ),
            "sandbox above": (
                self.proc("", [("bwrap", repo.parent)]),
                3,
                "a sandbox process",
            ),
            "unreadable cwd": (
                self.proc("", [("bwrap", None)]),
                3,
                "cannot read the working",
            ),
        }
        for label, (proc, status, text) in cases.items():
            with self.subTest(label=label):
                result = self.run_script(repo, "probe-signals", proc)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertIn(text, result.stdout + result.stderr)

    def test_usage_errors(self):
        repo = self.repo()
        for command in ([], ["scan", "extra"], ["check"], ["delete"], ["purge"]):
            self.assertEqual(self.run_script(repo, *command).returncode, 2, command)


if __name__ == "__main__":
    unittest.main()
