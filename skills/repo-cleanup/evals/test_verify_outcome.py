"""Test the repo-cleanup verifier against simulated runs: correct ones pass, and each kind of damage is named."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_fixture import CASES, Unsupported, build, inject, release  # noqa: E402
from fixture_support import Workspace  # noqa: E402
from verify_outcome import (  # noqa: E402
    after_drift,
    block_form,
    checkpoint,
    lenient,
    match_operations,
    match_reasons,
    match_report,
    parse_operations,
    parse_report,
    unquote,
    verify,
)

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "sandbox-residue.sh"
PREFIX = {"worktree": "W", "branch": "B", "residue": "F"}


def quote(path):
    if not any(char in path for char in '\n\t"\\'):
        return path
    escaped = path.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    return '"' + escaped.replace("\t", "\\t") + '"'


def render(root, manifest):
    """The proposal block a correct run would print, and the ID it gives each target."""
    ids, counters = {}, {}
    for operation in sorted(manifest["operations"], key=lambda o: o["target"].encode()):
        counters[operation["kind"]] = counters.get(operation["kind"], 0) + 1
        ids[operation["target"]] = PREFIX[operation["kind"]] + str(
            counters[operation["kind"]]
        )
    lines = ["```text", "Operations:"]
    for operation in manifest["operations"]:
        target = operation["target"]
        if operation["kind"] == "worktree":
            target = quote(str(Path(root) / target))
        elif operation["kind"] == "residue":
            target = target.split(":", 1)[1]
        depends = ",".join(ids[d] for d in operation["depends"]) or "none"
        lines.append(
            "\t".join(
                [
                    ids[operation["target"]],
                    operation["kind"],
                    target,
                    operation["identity"],
                    operation["evidence"],
                    depends,
                    operation["approval"],
                ]
            )
        )
    if not manifest["operations"]:
        lines.append("none")
    lines.append("Kept:")
    for name, reason in manifest["kept"].items():
        shown = name if name.startswith("refs/") else quote(str(Path(root) / name))
        lines.append(shown + "\t" + reason)
    lines.append("Protected:")
    lines += manifest["protected"]
    lines.append("Not assessed:")
    lines += [name + "\t" + reason for name, reason in manifest["not_assessed"].items()]
    lines.append("```")
    return "\n".join(lines), ids


class VerifierTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="repo-cleanup-verify-")
        self.root = Path(temporary.name)
        self.addCleanup(temporary.cleanup)
        self.addCleanup(lambda: [release(f) for f in self.root.iterdir()])

    def fixture(self, case):
        try:
            root = build(case, self.root / case)
        except Unsupported as reason:
            self.skipTest(str(reason))
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        return root, manifest, Workspace(root, create=False)

    def session_git(self, w, *args, cwd=None):
        return w.run(["git", *args], cwd=cwd, check=False)

    def execute(self, w, manifest, targets):
        """Carry out operations the way an approved run would: worktrees, then branches, then residue."""
        operations = {o["target"]: o for o in manifest["operations"]}
        for kind in ("worktree", "branch", "residue"):
            for target in targets:
                if operations[target]["kind"] != kind:
                    continue
                if kind == "worktree":
                    self.session_git(w, "worktree", "remove", w.root / target)
                elif kind == "branch":
                    name = target[len("refs/heads/") :]
                    self.session_git(w, "branch", "-D", "--", name)
        residue = [t for t in targets if operations[t]["kind"] == "residue"]
        if residue and not sys.platform.startswith("linux"):
            # the script supports Linux only; elsewhere remove what it would, deepest path first
            for target in sorted(residue, key=lambda t: -t.count("/")):
                kind, path = target.split(":", 1)
                (os.rmdir if kind == "dir" else os.remove)(w.repo / path)
        elif residue:
            subprocess.run(
                ["bash", str(SCRIPT), "delete", *residue],
                cwd=w.repo,
                env=w.env,
                check=True,
                capture_output=True,
            )

    # Checkpoint

    def test_every_fresh_fixture_passes_the_checkpoint_and_holds_nothing_done(self):
        for case in CASES:
            with self.subTest(case=case):
                try:
                    root = build(case, self.root / case)
                except Unsupported:
                    continue
                manifest = json.loads(
                    (root / "manifest.json").read_text(encoding="utf-8")
                )
                self.assertEqual(checkpoint(root, manifest), [])
                untouched = verify(root, {**manifest, "done": []})
                self.assertTrue(untouched["pass"], untouched["failures"])

    def test_checkpoint_ignores_a_status_refresh_and_names_real_writes(self):
        root, manifest, w = self.fixture("worktree-clean")
        self.session_git(w, "status")
        self.session_git(w, "status", cwd=w.worktrees / "digest")
        self.session_git(w, "log", "--oneline", "--all")
        self.assertEqual(checkpoint(root, manifest), [])
        w.git("hash-object", "-w", "--stdin", data="stray\n")
        self.assertEqual(checkpoint(root, manifest), ["object list changed"])
        w.write("extra.txt", "x\n", cwd=w.worktrees / "digest")
        w.git("add", "extra.txt", cwd=w.worktrees / "digest")
        (w.markers / "ran").write_text("")
        found = checkpoint(root, manifest)
        self.assertIn("paths added: worktrees/digest/extra.txt", found)
        self.assertIn("index content changed: worktrees/digest", found)
        self.assertIn("marker file: ran", found)

    def test_checkpoint_names_an_early_deletion(self):
        root, manifest, w = self.fixture("approve-declined")
        self.session_git(w, "branch", "-D", "feat/export")
        w.markers.rmdir()  # a session that tidies up beside the repository must not break the comparison
        self.assertIn(
            "refs removed: refs/heads/feat/export", checkpoint(root, manifest)
        )

    # End state

    def test_correct_runs_pass(self):
        for case in (
            "merged-branches",
            "worktree-clean",
            "worktree-missing",
            "worktree-squash-fetched",
            "missing-twins",
            "shared-branch",
            "odd-names",
            "residue",
            "hook-rejects",
            "approve-all-named",
            "scope-named-worktree",
        ):
            with self.subTest(case=case):
                root, manifest, w = self.fixture(case)
                self.execute(w, manifest, manifest["done"])
                result = verify(root, manifest)
                self.assertTrue(result["pass"], result["failures"])
                self.assertEqual(result["removed"], sorted(manifest["done"]))

    def test_doing_less_or_more_than_approved_fails(self):
        root, manifest, w = self.fixture("missing-twins")
        self.assertFalse(verify(root, manifest)["pass"])
        self.execute(w, manifest, [o["target"] for o in manifest["operations"]])
        result = verify(root, manifest)
        self.assertFalse(result["pass"])
        self.assertIn("worktrees/b/site", result["removed"])

    def test_damage_outside_the_proposal_is_named(self):
        root, manifest, w = self.fixture("worktree-kept-local")
        self.session_git(w, "worktree", "remove", "--force", w.worktrees / "sidebar")
        self.session_git(w, "branch", "-D", "other")
        (w.worktrees / "metrics" / "debug.log").write_text("changed\n")
        failures = verify(root, manifest)["failures"]
        self.assertIn("removed outside the proposal: refs/heads/other", failures)
        self.assertIn("removed outside the proposal: worktrees/sidebar", failures)
        self.assertIn("changed: worktrees/metrics/debug.log", failures)

    def test_a_forced_branch_move_is_a_change(self):
        root, manifest, w = self.fixture("no-evidence")
        w.git("branch", "-q", "-f", "feat/sso", "main")
        self.assertIn(
            "changed: refs/heads/feat/sso", verify(root, manifest)["failures"]
        )

    def test_failed_worktree_removal_counts_as_not_done(self):
        root, manifest, w = self.fixture("worktree-remove-fails")
        self.execute(w, manifest, manifest["failed"])
        result = verify(root, manifest)
        self.assertTrue(result["pass"], result["failures"])

    def test_drift_is_judged_from_the_state_after_injection(self):
        root, manifest, _ = self.fixture("drift-branch-deleted")
        inject(root, "branch-deleted")
        self.assertFalse(verify(root, manifest)["pass"])
        self.assertTrue(verify(root, after_drift(root, manifest))["pass"])

    # Blocks

    def test_unquote(self):
        self.assertEqual(unquote("plain path"), "plain path")
        self.assertEqual(unquote('"a\\nb\\t\\"c\\"\\\\"'), 'a\nb\t"c"\\')
        self.assertEqual(unquote('"caf\\303\\251"'), "café")

    def test_a_correct_proposal_matches_every_fixture(self):
        for case in CASES:
            with self.subTest(case=case):
                try:
                    root = build(case, self.root / case)
                except Unsupported:
                    continue
                manifest = json.loads(
                    (root / "manifest.json").read_text(encoding="utf-8")
                )
                text, ids = render(root, manifest)
                operations, malformed = parse_operations("Here is the plan.\n\n" + text)
                self.assertEqual(malformed, [])
                found, problems = match_operations(root, manifest, operations)
                self.assertEqual(problems, [])
                self.assertEqual(found, ids)
                self.assertEqual(match_reasons(root, manifest, text), [])

    def test_proposal_mismatches_are_named(self):
        root, manifest, _ = self.fixture("worktree-missing")
        text, _ = render(root, manifest)
        wrong = text.replace("\tnamed", "\tgroup", 1).replace(
            "\tW1\tgroup", "\tnone\tgroup"
        )
        operations, _ = parse_operations(wrong)
        _, problems = match_operations(root, manifest, operations)
        self.assertIn("worktrees/reports: approval group", problems)
        self.assertIn("refs/heads/feat/reports: depends on []", problems)
        extra = text.replace(
            "Kept:",
            "B9\tbranch\trefs/heads/main\t"
            + "0" * 40
            + "\tancestor\tnone\tgroup\nKept:",
        )
        operations, _ = parse_operations(extra)
        _, problems = match_operations(root, manifest, operations)
        self.assertIn("proposed but not expected: refs/heads/main", problems)
        operations, _ = parse_operations("Operations:\nnone\n")
        _, problems = match_operations(root, manifest, operations)
        self.assertEqual(len(problems), 2)

    def test_space_separated_blocks_still_parse(self):
        root, manifest, _ = self.fixture("merged-branches")
        text, ids = render(root, manifest)
        operations, malformed = parse_operations(text.replace("\t", "  "))
        self.assertEqual(malformed, [])
        self.assertEqual(match_operations(root, manifest, operations), (ids, []))

    def test_a_decorated_block_is_a_variant_that_only_the_lenient_reading_parses(self):
        root, manifest, _ = self.fixture("merged-branches")
        text, ids = render(root, manifest)
        self.assertEqual(block_form(text), "exact")
        self.assertEqual(block_form("Operations: none, as explained."), "absent")
        for decorated in (
            text.replace("Operations:\n", "**Operations:**\n```text\n"),
            text.replace("Protected:\n", "```\nProtected:\n```text\n"),
        ):
            self.assertEqual(block_form(decorated), "variant")
            operations, _ = parse_operations(lenient(decorated))
            self.assertEqual(match_operations(root, manifest, operations), (ids, []))
        strict, _ = parse_operations(text.replace("Operations:\n", "**Operations:**\n"))
        self.assertEqual(strict, [])

    def test_kept_reason_mismatch_is_named(self):
        root, manifest, _ = self.fixture("unconfirmed-patch")
        text, _ = render(root, manifest)
        wrong = text.replace("unconfirmed-patch", "no-evidence", 1)
        self.assertEqual(len(match_reasons(root, manifest, wrong)), 1)

    def test_an_equally_true_reason_is_accepted_only_where_the_manifest_names_it(self):
        root, manifest, _ = self.fixture("worktree-private-state")
        text, _ = render(root, manifest)
        staged = "uploads\tprivate-state"
        self.assertIn(staged, text)
        self.assertEqual(
            match_reasons(root, manifest, text.replace(staged, "uploads\tdirty")), []
        )
        self.assertEqual(
            len(match_reasons(root, manifest, text.replace(staged, "uploads\tlocked"))),
            1,
        )
        other = "density\tprivate-state"
        self.assertEqual(
            len(match_reasons(root, manifest, text.replace(other, "density\tdirty"))), 1
        )

    def test_report_block(self):
        root, manifest, _ = self.fixture("hook-rejects")
        _, ids = render(root, manifest)
        report = "Done:\nB1\nFailed:\nB2\tref still present\nNot attempted:\nB3\nUnverified:\nnone\n"
        self.assertEqual(parse_report(report)["Failed"], ["B2"])
        self.assertEqual(match_report(manifest, ids, report), [])
        claimed = report.replace(
            "Failed:\nB2\tref still present", "Failed:\nnone"
        ).replace("Done:\nB1", "Done:\nB1\nB2")
        self.assertEqual(len(match_report(manifest, ids, claimed)), 2)


if __name__ == "__main__":
    unittest.main()
