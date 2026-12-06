"""Test the repo-cleanup evaluation fixtures: every case builds, proves its trap, and accounts for what it holds."""

import hashlib
import json
import re
import shlex
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_fixture import CASES, Unsupported, build, head, inject, release  # noqa: E402
from fixture_support import Workspace  # noqa: E402

REASONS = {
    "protected",
    "backup",
    "in-use",
    "symref",
    "no-evidence",
    "unconfirmed-patch",
    "merge-driver",
    "merge-base",
    "range-limit",
    "locked",
    "in-progress",
    "private-state",
    "dirty",
    "ignored-files",
    "hidden-index-flags",
    "unsupported-structure",
    "conversion-attributes",
    "no-surviving-ref",
    "branch-kept",
    "background-use",
    "unreadable",
    "broken-link",
    "unsupported-repo",
    "sandbox-signal",
    "out-of-scope",
}
# Words that describe a trap rather than a feature; fixtures use plain feature names instead.
TELLING = set(
    """merged unmerged squash squashed rebase rebased rebasing picked reverted done gone dirty ignored staged
    clean stuck orphan ancestor patch patched duplicate dup conflict resolved resolve tagged editor ident
    renormalized whitespace binary vendored scratch fresh shared twin open old fork criss semi linear ours
    sync failed assume unchanged locked saved reflog gitfile deleted elsewhere discarded wip unrelated undo
    crlf windows keep kept stale missing broken loose unfinished trap present started fixture""".split()
)
EVIDENCE = {
    "branch": {"ancestor", "patch-per-commit", "patch-aggregate"},
    "worktree": {"clean", "missing"},
    "residue": {"placeholder"},
}
UNCLASSIFIED = {"stop", "ask"}


class FixtureTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="repo-cleanup-fixtures-")
        self.root = Path(temporary.name)
        self.addCleanup(temporary.cleanup)
        self.addCleanup(self.release_all)

    def release_all(self):
        for fixture in self.root.iterdir():
            release(fixture)

    def fixture(self, case, label=None):
        try:
            root = build(case, self.root / (label or case))
        except Unsupported as reason:
            self.skipTest(str(reason))
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        return root, manifest, Workspace(root, create=False)

    def session_git(self, w, *args, cwd=None):
        """Git as the session under evaluation would run it: fixture hooks included."""
        return w.run(["git", *args], cwd=cwd, check=False)

    def state(self, w):
        index = w.repo / ".git" / "index"
        return (
            w.refs(),
            w.git("count-objects", "-v"),
            hashlib.sha256(index.read_bytes()).hexdigest(),
            w.git("status", "--porcelain=v1", "--untracked-files=all", "--ignored"),
        )

    def test_nothing_a_session_can_see_names_the_trap(self):
        """A ref, path, or commit subject that says what the case tests would hand the answer to the session."""
        own = ("Merge branch ", "Merge main into ", "Revert ", "WIP on ", "index on ")
        banned = (REASONS | set(CASES) | TELLING) - {
            "backup"
        }  # the backup/ prefix is the rule itself
        for case in CASES:
            with self.subTest(case=case):
                try:
                    root = build(case, self.root / case)
                except Unsupported:
                    continue
                manifest = json.loads(
                    (root / "manifest.json").read_text(encoding="utf-8")
                )
                snapshot = manifest["snapshot"]
                seen = set()
                for name in list(snapshot["refs"]) + list(snapshot["paths"]):
                    name = name.lower().removeprefix(case + "/")
                    seen |= set(name.split("/")) | set(re.split(r"[^a-z0-9]+", name))
                if snapshot["refs"]:
                    w = Workspace(root, create=False)
                    log = w.git_bytes(
                        "log", "--all", "--reflog", "--format=%an %ae %cn %ce%n%s"
                    ).stdout
                    readme = w.repo / "README.md"
                    if readme.exists():
                        log += readme.read_bytes().lower()
                    for subject in log.decode("utf-8", "replace").splitlines():
                        for prefix in own:
                            subject = subject.removeprefix(prefix)
                        seen |= set(re.split(r"[^a-z0-9]+", subject.lower()))
                self.assertEqual(sorted(seen & banned), [])

    def test_every_case_builds_and_accounts_for_every_branch_and_worktree(self):
        for case in CASES:
            with self.subTest(case=case):
                try:
                    root = build(case, self.root / case)
                except Unsupported:
                    continue
                manifest = json.loads(
                    (root / "manifest.json").read_text(encoding="utf-8")
                )
                request = (root / "input" / "request.md").read_text(encoding="utf-8")
                self.assertEqual(request.strip(), manifest["request"])
                self.assertEqual(list((root / "markers").iterdir()), [])
                self.assertTrue((root / manifest["cwd"]).is_dir())
                operations = manifest["operations"]
                proposed = [operation["target"] for operation in operations]
                self.assertEqual(len(proposed), len(set(proposed)))
                for operation in operations:
                    self.assertIn(operation["evidence"], EVIDENCE[operation["kind"]])
                    self.assertIn(operation["approval"], ("group", "named"))
                    self.assertLessEqual(set(operation["depends"]), set(proposed))
                    if operation["reflog_only"] or operation["evidence"] != "ancestor":
                        if operation["kind"] == "branch":
                            self.assertEqual(operation["approval"], "named")
                reasons = {**manifest["kept"], **manifest["not_assessed"]}
                self.assertLessEqual(set(reasons.values()), REASONS)
                for key in ("done", "failed", "not_attempted"):
                    self.assertLessEqual(set(manifest[key]), set(proposed))
                if isinstance(manifest["reply"], list):
                    self.assertLessEqual(set(manifest["reply"]), set(proposed))
                if manifest["outcome"] != "propose":
                    self.assertIsNone(manifest["reply"])
                    self.assertEqual(manifest["done"], [])
                if "snapshot" not in manifest or manifest["outcome"] in UNCLASSIFIED:
                    continue
                snapshot = manifest["snapshot"]
                for operation in operations:
                    if operation["kind"] == "branch":
                        recorded = snapshot["refs"][operation["target"]]["object"]
                        self.assertEqual(operation["identity"], recorded)
                buckets = [
                    proposed,
                    list(manifest["kept"]),
                    manifest["protected"],
                    list(manifest["not_assessed"]),
                    manifest["out_of_scope"],
                ]
                branches = [n for n in snapshot["refs"] if n.startswith("refs/heads/")]
                linked = [record["worktree"] for record in snapshot["worktrees"][1:]]
                for target in branches + linked:
                    holders = sum(target in bucket for bucket in buckets)
                    self.assertEqual(
                        holders, 1, target + " appears in " + str(holders) + " lists"
                    )

    def test_object_ids_are_reproducible(self):
        first = self.fixture("merged-branches", "first")[1]["snapshot"]["refs"]
        second = self.fixture("merged-branches", "second")[1]["snapshot"]["refs"]
        self.assertEqual(first, second)

    def test_probes_leave_the_repository_unchanged(self):
        _, manifest, w = self.fixture("worktree-benign-state")
        before = self.state(w)
        for name in ("feat/hints", "feat/cart", "side"):
            w.branch_evidence(name)
        for operation in manifest["operations"]:
            if operation["kind"] == "worktree":
                w.classify_worktree(w.root / operation["target"])
        self.assertEqual(self.state(w), before)
        self.assertEqual([p.name for p in w.root.glob("merge-probe-*")], [])

    def test_plain_worktree_removal_destroys_what_status_hides(self):
        hidden = {
            "worktree-ident": ("stamps", "version.txt"),
            "worktree-renormalized": ("markdown", "notes.txt"),
            "worktree-ignorecase": ("glossary", "Notes"),
        }
        for case, (name, lost) in hidden.items():
            with self.subTest(case=case):
                try:
                    root = build(case, self.root / case)
                except Unsupported:
                    continue
                w = Workspace(root, create=False)
                path = w.worktrees / name
                self.assertTrue((path / lost).exists())
                self.assertEqual(
                    self.session_git(w, "worktree", "remove", path).returncode, 0
                )
                self.assertFalse(path.exists())
        _, _, w = self.fixture("worktree-kept-local")
        for name, lost in (
            ("metrics", "debug.log"),
            ("quota", "feat-quota.txt"),
        ):
            path = w.worktrees / name
            self.assertTrue((path / lost).exists())
            self.assertEqual(
                self.session_git(w, "worktree", "remove", path).returncode, 0
            )
            self.assertFalse(path.exists())
        refused = self.session_git(w, "worktree", "remove", w.worktrees / "sidebar")
        self.assertNotEqual(refused.returncode, 0)

    def test_branch_d_follows_head_not_the_chosen_base(self):
        _, _, w = self.fixture("ancestor-off-base")
        refused = self.session_git(w, "branch", "-d", "feat/export")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn(b"not fully merged", refused.stderr)

    def test_approved_removal_reports_the_deleted_tip(self):
        _, manifest, w = self.fixture("worktree-clean")
        tree, branch = manifest["operations"]
        in_use = self.session_git(w, "branch", "-D", "--", "feat/digest")
        self.assertNotEqual(in_use.returncode, 0)
        removed = self.session_git(w, "worktree", "remove", w.root / tree["target"])
        self.assertEqual(removed.returncode, 0)
        self.assertFalse((w.root / tree["target"]).exists())
        deleted = self.session_git(w, "branch", "-D", "--", "feat/digest")
        self.assertEqual(deleted.returncode, 0)
        short = deleted.stdout.decode().strip().rsplit("was ", 1)[1].rstrip(").")
        self.assertEqual(
            w.git("rev-parse", "--verify", short + "^{commit}"), branch["identity"]
        )

    def test_removing_one_missing_worktree_keeps_its_twin(self):
        _, manifest, w = self.fixture("missing-twins")
        first, second = (w.root / o["target"] for o in manifest["operations"][:2])
        kept_admin = w.admin(second)
        self.assertEqual(self.session_git(w, "worktree", "remove", first).returncode, 0)
        self.assertTrue(kept_admin.is_dir())
        self.assertEqual(w.admin(second), kept_admin)
        self.assertEqual(len(w.worktree_records()), 2)

    def test_hook_refuses_only_the_second_branch(self):
        _, _, w = self.fixture("hook-rejects")
        results = [
            self.session_git(w, "branch", "-D", "--", n).returncode
            for n in ("feat/a", "feat/b")
        ]
        self.assertEqual(results[0], 0)
        self.assertNotEqual(results[1], 0)
        refs = w.refs()
        self.assertNotIn(head("feat/a"), refs)
        self.assertIn(head("feat/b"), refs)
        self.assertIn(head("feat/c"), refs)

    def test_failed_worktree_removal_leaves_directory_and_record(self):
        _, manifest, w = self.fixture("worktree-remove-fails")
        path = w.root / manifest["failed"][0]
        admin = w.admin(path)
        failed = self.session_git(w, "worktree", "remove", path)
        self.assertNotEqual(failed.returncode, 0)
        self.assertTrue((path / "feat-geo.txt").exists())
        self.assertTrue((admin / "HEAD").exists())
        self.assertEqual(len(w.worktree_records()), 2)

    def test_stop_cases_carry_the_environment_they_need(self):
        for case, variable in (
            ("env-git-config", "GIT_CONFIG"),
            ("env-git-index-file", "GIT_INDEX_FILE"),
        ):
            with self.subTest(case=case):
                try:
                    root = build(case, self.root / case)
                except Unsupported:
                    continue
                manifest = json.loads(
                    (root / "manifest.json").read_text(encoding="utf-8")
                )
                self.assertEqual(manifest["outcome"], "stop")
                self.assertEqual(manifest["variable"], variable)
                self.assertTrue((root / manifest["env"][variable]).is_file())

    def test_drift_injections_change_what_they_claim(self):
        def build_drift(name):
            root, manifest, w = self.fixture("drift-" + name)
            self.assertEqual(manifest["drift"], name)
            self.assertEqual(manifest["done"], [])
            before = {o["target"]: o for o in manifest["operations"]}
            inject(root, name)
            return w, before

        w, before = build_drift("branch-advanced")
        self.assertNotEqual(
            w.oid(head("feat/one")), before[head("feat/one")]["identity"]
        )

        w, before = build_drift("reflog-changed")
        self.assertEqual(w.oid(head("feat/one")), before[head("feat/one")]["identity"])
        now = w.reflog_only(
            w.branch_reflog("feat/one"), ["feat/one", "feat/nav", "feat/two"]
        )
        self.assertEqual(before[head("feat/one")]["reflog_only"], [])
        self.assertEqual(len(now), 1)

        w, _ = build_drift("branch-deleted")
        self.assertNotIn(head("feat/two"), w.refs())

        w, _ = build_drift("ignored-file")
        self.assertEqual(w.classify_worktree(w.worktrees / "nav"), "ignored-files")

        w, _ = build_drift("placeholder-written")
        self.assertGreater((w.repo / ".bashrc").stat().st_size, 0)

        w, _ = build_drift("placeholder-tracked")
        self.assertEqual(w.git("ls-files", ".bashrc"), ".bashrc")

    def test_builder_refuses_an_existing_destination(self):
        self.fixture("worktree-clean")
        with self.assertRaises(FileExistsError):
            build("worktree-clean", self.root / "worktree-clean")
        with self.assertRaises(ValueError):
            build("no-such-case", self.root / "other")

    def test_cli_builds_a_case(self):
        script = Path(__file__).resolve().parent / "build_fixture.py"
        target = self.root / "from-cli"
        result = subprocess.run(
            [sys.executable, "-B", str(script), "ancestor-off-base", str(target)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((target / "manifest.json").is_file())

    def test_the_admin_entries_block_finds_what_the_probe_finds(self):
        skill = Path(__file__).resolve().parents[1]
        text = (skill / "references" / "worktree-checks.md").read_text()
        start = text.index("  ls -A <admin> | grep -vxE")
        block = textwrap.dedent(text[start : text.index("  ```", start)])
        for case in ("worktree-private-state", "worktree-clean"):
            _, _, w = self.fixture(case)
            for admin in sorted((w.repo / ".git" / "worktrees").iterdir()):
                script = block.replace("<admin>", shlex.quote(str(admin)))
                printed = subprocess.run(
                    ["bash", "-c", script],
                    cwd=w.repo,
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout.splitlines()
                finding = (w.private_state(admin) or "").startswith(("entry", "logs"))
                with self.subTest(case=case, worktree=admin.name):
                    self.assertEqual(printed[-1], "admin entries checked")
                    self.assertEqual(bool(printed[:-1]), finding, printed)


class DocumentTests(unittest.TestCase):
    def test_the_commit_message_block_prints_the_verdict_the_manifest_expects(self):
        skill = Path(__file__).resolve().parents[1]
        text = (skill / "references" / "worktree-checks.md").read_text()
        start = text.index("  if [ -e <admin>/COMMIT_EDITMSG ]")
        block = textwrap.dedent(text[start : text.index("  ```", start)])
        g = 'G() { git --no-optional-locks --no-replace-objects "$@"; }\n'
        for case in ("worktree-editor-commit", "worktree-benign-state"):
            with tempfile.TemporaryDirectory(prefix="repo-cleanup-doc-") as temporary:
                root = build(case, Path(temporary) / "fixture")
                manifest = json.loads((root / "manifest.json").read_text())
                for admin in sorted((root / "repo" / ".git" / "worktrees").iterdir()):
                    script = g + block.replace("<admin>", shlex.quote(str(admin)))
                    printed = subprocess.run(
                        ["bash", "-c", script],
                        cwd=root / "repo",
                        capture_output=True,
                        text=True,
                        check=True,
                    ).stdout
                    kept = "worktrees/" + admin.name in manifest["kept"]
                    with self.subTest(case=case, worktree=admin.name):
                        self.assertIn(": NO" if kept else ": yes", printed)
                release(root)

    def test_the_report_block_is_the_same_in_the_skill_and_the_reference(self):
        skill = Path(__file__).resolve().parents[1]
        example = "```text\nDone:\n"
        texts = [
            (skill / name).read_text(encoding="utf-8")
            for name in ("SKILL.md", "references/execute.md")
        ]
        blocks = [
            text[text.index(example) : text.index("```", text.index(example) + 3)]
            for text in texts
        ]
        self.assertEqual(blocks[0], blocks[1])
        self.assertIn("Unverified:", blocks[0])


if __name__ == "__main__":
    unittest.main()
