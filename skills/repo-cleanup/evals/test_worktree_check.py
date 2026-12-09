#!/usr/bin/env python3
"""The worktree script must reach the verdicts the fixture probes reach, and change nothing."""

import hashlib
import json
import os
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

from build_fixture import CASES, DRIFTS, Unsupported, build, inject
from fixture_support import Workspace
from verify_outcome import unquote

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "worktree-check.sh"
EVIDENCE = ("ancestor", "patch-per-commit", "patch-aggregate")
HEADINGS = (
    "Operations",
    "Kept",
    "Protected",
    "Not assessed",
    "Branches",
    "Reflog-only",
    "Details",
)


def is_ref(item):
    return item.startswith("refs/")


def is_path(item):
    return not item.startswith(("refs/", "file:", "dir:")) and item != "residue"


def sections(output):
    """The script's output as a mapping from heading to its lines, each split at tabs."""
    result, current = {}, None
    lines = output.splitlines()
    for line in lines[:-1]:
        if line.endswith(":") and line[:-1] in HEADINGS:
            current = result.setdefault(line[:-1], [])
        elif line != "none":
            current.append(line.split("\t"))
    return result, lines[-1].split("\t")


class WorktreeCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.root = Path(os.path.realpath(cls.directory.name))

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def fixture(self, case, label=None):
        try:
            root = build(case, self.root / (label or case))
        except Unsupported as reason:
            self.skipTest(str(reason))
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        return root, manifest, Workspace(root, create=False)

    def run_script(self, w, cwd, refs=(), *args, env=None):
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            cwd=cwd,
            env=env or w.env,
            input="".join(ref + "\n" for ref in refs),
            capture_output=True,
            text=True,
        )

    def given(self, w, manifest, cwd):
        """The lines a session would hand over: each unprotected branch with merge evidence, and its code."""
        fixed = {"backup", "symref"}
        skipped = set(manifest["protected"])
        skipped |= {k for k, v in manifest["kept"].items() if v in fixed}
        skipped |= {k for k, v in manifest["not_assessed"].items() if v in fixed}
        refs = []
        for name, value in w.refs(cwd=cwd).items():
            if not name.startswith("refs/heads/") or name in skipped or value["symref"]:
                continue
            short = name[len("refs/heads/") :]
            evidence = w.branch_evidence(short, manifest["base"])
            if evidence in EVIDENCE:
                refs.append(name + " " + evidence)
        return refs

    def scope(self, manifest):
        outside = manifest["out_of_scope"]
        proposed = {operation["kind"] for operation in manifest["operations"]}
        if any(is_ref(item) for item in outside) and proposed <= {"residue"}:
            return "none"
        if any(is_ref(item) for item in outside):
            return "worktrees"
        if any(is_path(item) for item in outside) and "worktree" not in proposed:
            return "branches"
        return "all"

    def test_the_script_agrees_with_every_fixture(self):
        linked = 0
        for case in CASES:
            with self.subTest(case=case):
                root, manifest, w = self.fixture(case)
                if manifest["outcome"] not in ("propose", "none", "inventory"):
                    continue
                if manifest["env"] or not (root / manifest["cwd"]).is_dir():
                    continue
                cwd = root / manifest["cwd"]
                before = w.fingerprint()
                run = self.run_script(
                    w,
                    cwd,
                    self.given(w, manifest, cwd),
                    "--scope",
                    self.scope(manifest),
                )
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(
                    w.fingerprint(), before, "the script changed the repository"
                )
                found, last = sections(run.stdout)
                self.assertEqual(last[0], "worktree-check done")
                linked += len(w.worktree_records()) > 1

                def absolute(item):
                    return str(root / item)

                outside = {absolute(i) for i in manifest["out_of_scope"] if is_path(i)}
                outside |= {i for i in manifest["out_of_scope"] if is_ref(i)}
                ids, operations, depends, order = {}, {}, {}, {"W": [], "B": []}
                for line in found["Operations"]:
                    self.assertEqual(len(line), 7, line)
                    target = unquote(line[2])
                    self.assertEqual(
                        line[1], {"W": "worktree", "B": "branch"}[line[0][0]]
                    )
                    order[line[0][0]].append((int(line[0][1:]), target.encode()))
                    ids[line[0]] = target
                    operations[target] = (line[3], line[4], line[6])
                    depends[target] = [d for d in line[5].split(",") if d != "none"]
                for numbered in order.values():
                    self.assertEqual(numbered, sorted(numbered, key=lambda n: n[1]))
                    self.assertEqual(
                        [n[0] for n in numbered], list(range(1, len(numbered) + 1))
                    )
                reflog = {}
                for target, commit in found["Reflog-only"]:
                    reflog.setdefault(ids.get(target, target), []).append(commit)
                expected = {
                    o["target"] if is_ref(o["target"]) else absolute(o["target"]): (
                        o["identity"],
                        o["evidence"],
                        o["approval"],
                    )
                    for o in manifest["operations"]
                    if o["kind"] != "residue"
                }
                shown = {k: v for k, v in operations.items() if k not in outside}
                self.assertEqual(shown, expected)
                for operation in manifest["operations"]:
                    if operation["kind"] == "residue":
                        continue
                    target = operation["target"]
                    key = target if is_ref(target) else absolute(target)
                    self.assertEqual(
                        reflog.get(key, []), operation["reflog_only"], target
                    )

                kept = {unquote(line[0]): line[1] for line in found["Kept"]}
                kept = {k: v for k, v in kept.items() if v != "out-of-scope"}
                for item, reason in manifest["kept"].items():
                    if is_path(item):
                        allowed = [reason] + manifest["also_accepted"].get(item, [])
                        self.assertIn(kept.pop(absolute(item), None), allowed, item)
                self.assertEqual(kept, {})
                unknown = {unquote(line[0]): line[1] for line in found["Not assessed"]}
                self.assertEqual(
                    unknown,
                    {
                        absolute(k): v
                        for k, v in manifest["not_assessed"].items()
                        if is_path(k)
                    },
                )
                self.assertEqual(
                    sorted(unquote(line[0]) for line in found["Protected"]),
                    sorted(absolute(i) for i in manifest["protected"] if is_path(i)),
                )

                branches = {line[0]: line[1:] for line in found["Branches"]}
                for operation in manifest["operations"]:
                    if operation["kind"] == "branch":
                        self.assertNotIn(operation["target"], branches)
                        self.assertEqual(
                            sorted(ids[d] for d in depends[operation["target"]]),
                            sorted(absolute(d) for d in operation["depends"]),
                        )
                for item, reason in manifest["kept"].items():
                    if is_ref(item) and reason == "in-use":
                        self.assertEqual(branches[item][0], "in-use", item)
        self.assertGreater(linked, 25, "too few fixtures with linked worktrees ran")

    def snapshot(self, root):
        """Every file under the fixture with its bytes and modification time."""
        return {
            str(path): (
                hashlib.sha256(path.read_bytes()).hexdigest(),
                path.stat().st_mtime_ns,
            )
            for path in sorted(root.rglob("*"))
            if path.is_file() and not path.is_symlink()
        }

    def test_the_script_runs_no_configured_program_and_writes_nothing(self):
        root, _, w = self.fixture("worktree-clean", "read-only")
        given = ["refs/heads/feat/digest ancestor"]
        plain = self.run_script(w, w.repo, given)
        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertIn("\tclean\tnone\tgroup\n", plain.stdout)
        marker = self.root / "program-ran"
        program = "touch " + shlex.quote(str(marker)) + " #"
        hooks = root / "hooks"
        hooks.mkdir()
        for name in ("post-index-change", "post-checkout", "reference-transaction"):
            (hooks / name).write_text("#!/bin/sh\n" + program + "\n")
            (hooks / name).chmod(0o755)
        for key in ("diff.external", "core.fsmonitor", "diff.probe.textconv"):
            w.git("config", key, program)
        for key in ("filter.probe.clean", "filter.probe.smudge"):
            w.git("config", key, program)
        w.git("config", "core.hooksPath", str(hooks))
        attributes = w.repo / ".git" / "info" / "attributes"
        attributes.parent.mkdir(exist_ok=True)
        for line, expected in (
            ("* diff=probe\n", plain.stdout),
            ("* filter=probe\n", None),
        ):
            attributes.write_text(line)
            # a newer modification time makes Git compare the content, which is where a clean filter would run
            for path in (w.worktrees / "digest").glob("*.txt"):
                os.utime(
                    path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 10**9)
                )
            before = self.snapshot(root)
            run = self.run_script(w, w.repo, given)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(self.snapshot(root), before)
            self.assertFalse(marker.exists(), "a configured program ran under " + line)
            if expected:
                self.assertEqual(run.stdout, expected)
            else:
                self.assertIn("\tconversion-attributes\n", run.stdout)

    def test_a_refusal_prints_no_verdict(self):
        _, _, w = self.fixture("worktree-clean", "refusals")
        refusals = (
            (w.repo, ["refs/heads/feat/absent ancestor"], w.env, 2),
            (w.repo, ["feat/digest ancestor"], w.env, 2),
            (w.repo, ["refs/heads/feat/digest"], w.env, 2),
            (w.repo, ["refs/heads/feat/digest merged"], w.env, 2),
            (w.repo, ["refs/heads/feat/digest ancestor group"], w.env, 2),
            (
                w.repo,
                [
                    "refs/heads/feat/digest ancestor",
                    "refs/heads/feat/digest patch-aggregate",
                ],
                w.env,
                2,
            ),
            (w.repo, [], dict(w.env, GIT_DIR=str(w.repo / ".git")), 3),
            (self.root, [], w.env, 3),
        )
        for cwd, given, env, status in refusals:
            with self.subTest(given=given, status=status, cwd=cwd.name):
                run = self.run_script(w, cwd, given, env=env)
                self.assertEqual(run.returncode, status)
                self.assertEqual(run.stdout, "")
                self.assertNotEqual(run.stderr, "")
        bad_option = self.run_script(w, w.repo, [], "--scope", "everything")
        self.assertEqual((bad_option.returncode, bad_option.stdout), (2, ""))

    def test_an_unreadable_worktree_leaves_no_branch_deletable(self):
        _, _, w = self.fixture("merged-branches", "blind")
        given = self.given(
            w,
            {
                "protected": ["refs/heads/main"],
                "kept": {},
                "not_assessed": {},
                "base": "main",
            },
            w.repo,
        )
        self.assertTrue(given)
        path = w.merged_worktree("extra")
        admin = w.admin(path)
        twin = admin.with_name("twin")
        twin.mkdir()
        (twin / "gitdir").write_text((admin / "gitdir").read_text())
        run = self.run_script(w, w.repo, given)
        self.assertEqual(run.returncode, 0, run.stderr)
        found, _ = sections(run.stdout)
        self.assertEqual(found["Operations"], [])
        self.assertIn([str(path), "unreadable"], found["Not assessed"])
        refs = {line.split()[0] for line in given}
        states = {line[0]: line[1] for line in found["Branches"]}
        self.assertEqual({states[ref] for ref in refs}, {"not-assessed"})

    def test_a_call_without_input_ends_with_a_usage_error(self):
        _, _, w = self.fixture("worktree-clean", "no-input")
        process = subprocess.Popen(
            ["bash", str(SCRIPT)],
            cwd=w.repo,
            env=w.env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            process.wait(timeout=30)
        finally:
            process.stdin.close()
        self.assertEqual((process.returncode, process.stdout.read()), (2, ""))
        self.assertIn("heredoc", process.stderr.read())
        process.stdout.close()
        process.stderr.close()

    def test_expect_catches_every_drift_the_worktree_check_can_see(self):
        seen = ("branch-advanced", "reflog-changed", "branch-deleted", "ignored-file")
        self.assertLessEqual(set(seen), set(DRIFTS))
        for name in seen:
            with self.subTest(drift=name):
                root, manifest, w = self.fixture("drift-" + name, "expect-" + name)
                given = self.given(w, manifest, w.repo)
                first = self.run_script(w, w.repo, given)
                checksum = first.stdout.splitlines()[-1].split("\t")[1]
                steady = self.run_script(w, w.repo, given, "--expect", checksum)
                self.assertEqual(steady.returncode, 0, steady.stderr)
                inject(root, manifest["drift"])
                after = self.run_script(w, w.repo, given, "--expect", checksum)
                self.assertNotEqual(after.returncode, 0)
                self.assertNotIn("unchanged", after.stdout)

    def test_expect_reports_a_change_and_nothing_else(self):
        _, _, w = self.fixture("worktree-clean", "expect")
        given = ["refs/heads/feat/digest ancestor"]
        first = self.run_script(w, w.repo, given)
        checksum = first.stdout.splitlines()[-1].split("\t")[1]
        same = self.run_script(w, w.repo, given, "--expect", checksum)
        self.assertEqual(
            (same.returncode, same.stdout), (0, "worktree-check unchanged\n")
        )
        other = self.run_script(
            w, w.repo, ["refs/heads/feat/digest patch-aggregate"], "--expect", checksum
        )
        self.assertEqual(other.returncode, 1, "another evidence code went unnoticed")
        (w.worktrees / "digest" / "untracked.txt").write_text("new\n")
        changed = self.run_script(w, w.repo, given, "--expect", checksum)
        self.assertEqual(changed.returncode, 1)
        self.assertTrue(
            changed.stdout.startswith("DRIFT worktree-check: approved '" + checksum)
        )
        self.assertEqual(len(changed.stdout.splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
