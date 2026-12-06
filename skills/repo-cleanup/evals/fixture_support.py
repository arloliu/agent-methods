"""Workspace and read-only probes shared by the repo-cleanup fixture builder and its tests.

The probes restate the skill's inventory rules as code so that every fixture can prove its own trap:
a case that is meant to look clean to `git status` asserts that it does, and that the stricter check still catches it.
They never write to the repository under inspection.
"""

import hashlib
import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

ZERO = "0" * 40
RANGE_LIMIT = 2000
ADMIN_ALLOWED = {
    "HEAD",
    "ORIG_HEAD",
    "FETCH_HEAD",
    "COMMIT_EDITMSG",
    "AUTO_MERGE",
    "commondir",
    "gitdir",
    "index",
    "logs",
    "refs",
}
IN_PROGRESS = (
    "rebase-merge",
    "rebase-apply",
    "MERGE_HEAD",
    "CHERRY_PICK_HEAD",
    "REVERT_HEAD",
    "BISECT_LOG",
    "sequencer",
)
QUERY = ("--no-optional-locks", "--no-replace-objects", "-c", "core.fsmonitor=false")


class FixtureError(Exception):
    """A fixture did not reach the state its case describes."""


def isolated_environment():
    """Return a Git environment that ignores host configuration and routing variables."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_") and key not in ("PYTHONPATH", "PYTHONHOME")
    }
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_AUTHOR_NAME="Dana Reyes",
        GIT_AUTHOR_EMAIL="dana@example.invalid",
        GIT_COMMITTER_NAME="Dana Reyes",
        GIT_COMMITTER_EMAIL="dana@example.invalid",
        GIT_AUTHOR_DATE="2026-01-01T00:00:00+00:00",
        GIT_COMMITTER_DATE="2026-01-01T00:00:00+00:00",
        LC_ALL="C",
    )
    return env


def expect(condition, message):
    if not condition:
        raise FixtureError(message)


class Workspace:
    """One disposable fixture: a main repository, optional remote, linked worktrees, and evaluator inputs."""

    def __init__(self, root, init=True, create=True):
        self.root = Path(root)
        self.repo = self.root / "repo"
        self.remote = self.root / "remote.git"
        self.worktrees = self.root / "worktrees"
        self.markers = self.root / "markers"
        self.input = self.root / "input"
        self.template = self.root / "empty-template"
        self.env = isolated_environment()
        self.counter = 0
        if not create:
            if not self.repo.exists():
                self.repo = self.root / "repo.git"
            return
        for directory in (self.template, self.input, self.repo, self.markers):
            directory.mkdir()
        if init:
            self.git(
                "init",
                "-q",
                "--initial-branch=main",
                "--template=" + str(self.template),
            )
            self.change("README.md", "# Orders service\n", "docs: add readme")

    # Commands

    def run(self, args, cwd=None, env=None, check=True, data=None):
        result = subprocess.run(
            [str(a) for a in args],
            cwd=str(cwd or self.repo),
            env={**self.env, **(env or {})},
            input=data,
            capture_output=True,
            timeout=120,
        )
        if check and result.returncode != 0:
            raise FixtureError(
                "command failed ({}): {}\n{}".format(
                    result.returncode,
                    shlex.join(str(a) for a in args),
                    result.stderr.decode("utf-8", "replace"),
                )
            )
        return result

    def git_bytes(self, *args, cwd=None, env=None, check=True, data=None):
        # The builder's own commands never run a fixture hook; the session under evaluation does.
        return self.run(
            ["git", "--no-optional-locks", "-c", "core.hooksPath=" + str(self.template)]
            + list(args),
            cwd=cwd,
            env=env,
            check=check,
            data=data,
        )

    def git(self, *args, cwd=None, env=None, data=None):
        if isinstance(data, str):
            data = data.encode("utf-8")
        result = self.git_bytes(*args, cwd=cwd, env=env, data=data)
        return result.stdout.decode("utf-8", "surrogateescape").rstrip("\n")

    def rc(self, *args, cwd=None, env=None):
        return self.git_bytes(*args, cwd=cwd, env=env, check=False).returncode

    def setting(self, key, cwd=None):
        """A boolean configuration value as Git would use it, or an empty string when unset."""
        result = self.git_bytes(
            "config", "--type=bool", "--get", key, cwd=cwd, check=False
        )
        return result.stdout.decode().strip()

    # History

    def write(self, name, content, cwd=None):
        path = Path(cwd or self.repo) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
        return path

    def commit(self, subject, cwd=None):
        self.git("add", "--all", cwd=cwd)
        self.git("commit", "-q", "-m", subject, cwd=cwd)
        return self.head(cwd)

    def change(self, name, content, subject, cwd=None):
        self.write(name, content, cwd)
        return self.commit(subject, cwd)

    def head(self, cwd=None):
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def oid(self, rev, cwd=None):
        return self.git("rev-parse", "--verify", rev + "^{object}", cwd=cwd)

    def advance(self, subject="chore: advance base"):
        """Move `main` forward with a commit that touches nothing a topic branch touches."""
        self.counter += 1
        return self.change(
            "base/{:03d}.txt".format(self.counter),
            "base {}\n".format(self.counter),
            subject,
        )

    def topic(self, name, files, start="main"):
        """Create branch `name` from `start` with one commit per (path, content); HEAD returns to `main`."""
        self.git("switch", "-q", "-c", name, start)
        for path, content in files:
            self.change(path, content, "feat: update " + path)
        tip = self.head()
        self.git("switch", "-q", "main")
        return tip

    def merge(self, name, *options):
        self.git(
            "merge",
            "-q",
            "--no-ff",
            "-m",
            "Merge branch '" + name + "'",
            *options,
            name,
        )
        return self.head()

    def merged_topic(self, name, path=None):
        """An ancestor branch: one commit, merged into `main` with a merge commit."""
        path = path or name.replace("/", "-") + ".txt"
        tip = self.topic(name, [(path, name + "\n")])
        self.merge(name)
        return tip

    def pick(self, *revs):
        self.git("cherry-pick", *revs)
        return self.head()

    def squash(self, name):
        self.git("merge", "-q", "--squash", name)
        self.git("commit", "-q", "-m", "feat: add " + name.rsplit("/", 1)[-1])
        return self.head()

    def loose_commit(self, subject, parent="main", blob=None):
        """A commit no ref points to, built with plumbing so no reflog records it."""
        tree = self.git("rev-parse", parent + "^{tree}")
        if blob is not None:
            oid = self.git("hash-object", "-w", "--stdin", data=blob)
            listing = (
                self.git("ls-tree", tree) + "\n100644 blob " + oid + "\tmemo.txt\n"
            )
            tree = self.git("mktree", data=listing)
        return self.git("commit-tree", tree, "-p", parent, "-m", subject)

    def add_remote(self):
        self.git(
            "init", "-q", "--bare", "--initial-branch=main", self.remote, cwd=self.root
        )
        self.git("remote", "add", "origin", self.remote)
        self.git("push", "-q", "-u", "origin", "main")

    def make_bare(self):
        """Replace the main worktree with a bare repository holding the same branches and tags."""
        bare = self.root / "repo.git"
        self.git(
            "clone",
            "-q",
            "--bare",
            "--template=" + str(self.template),
            self.repo,
            bare,
            cwd=self.root,
        )
        shutil.rmtree(self.repo)
        self.repo = bare
        self.git("remote", "remove", "origin")

    # Worktrees

    def worktree(self, name, *args):
        path = self.worktrees / name
        path.parent.mkdir(parents=True, exist_ok=True)
        self.git("worktree", "add", "-q", *args[1:], path, *args[:1])
        return path

    def merged_worktree(self, name, branch=None):
        """A clean linked worktree on an ancestor branch."""
        branch = branch or "feat/" + name
        self.merged_topic(branch)
        return self.worktree(name, branch)

    def admin(self, path):
        """The administrative directory Git recorded for a worktree path, whether or not the path exists."""
        wanted = os.path.realpath(str(Path(path) / ".git"))
        common = Path(
            self.git("rev-parse", "--path-format=absolute", "--git-common-dir")
        )
        for candidate in sorted((common / "worktrees").iterdir()):
            link = candidate / "gitdir"
            if link.exists():
                recorded = link.read_text(encoding="utf-8").strip()
                if os.path.realpath(recorded) == wanted:
                    return candidate
        raise FixtureError("no administrative directory for " + str(path))

    def relative(self, path):
        return Path(path).relative_to(self.root).as_posix()

    # Probes: refs

    def refs(self, cwd=None):
        """Every ref with its object and, for a symbolic ref, its target."""
        output = self.git(
            "for-each-ref", "--format=%(refname)%00%(objectname)%00%(symref)", cwd=cwd
        )
        result = {}
        for line in output.splitlines():
            name, obj, symref = line.split("\0")
            result[name] = {"object": obj, "symref": symref}
        return result

    def surviving(self, candidates=()):
        """Object IDs of the surviving refs: heads, tags, and remotes minus the candidate branches."""
        dropped = {"refs/heads/" + name for name in candidates}
        return sorted(
            {
                value["object"]
                for name, value in self.refs().items()
                if name.startswith(("refs/heads/", "refs/tags/", "refs/remotes/"))
                and name not in dropped
            }
        )

    def reflog_only(self, sources, candidates=()):
        """Commits reachable from the given reflog entries but from no surviving ref."""
        sources = [s for s in sources if s and s != ZERO]
        if not sources:
            return []
        output = self.git(
            "--no-replace-objects",
            "rev-list",
            *sources,
            "--not",
            *self.surviving(candidates),
        )
        return sorted(output.split())

    def branch_reflog(self, name):
        return self.git("reflog", "show", "--format=%H", "refs/heads/" + name).split()

    def worktree_reflog(self, admin):
        entries = self.git(
            "--git-dir=" + str(admin), "reflog", "show", "--format=%H", "HEAD"
        ).split()
        if (Path(admin) / "ORIG_HEAD").exists():
            entries.append(
                self.git("--git-dir=" + str(admin), "rev-parse", "ORIG_HEAD")
            )
        return entries

    # Observation

    def listing(self):
        """Every path in the main directory and the linked worktrees, with content digests; Git's own data excluded."""
        entries = {}
        for top in (self.repo, self.worktrees):
            for directory, names, files in os.walk(top):
                if directory == str(self.repo) and ".git" in names:
                    names.remove(".git")
                if top == self.repo and self.repo.name.endswith(".git"):
                    names[:] = []
                    files = [f for f in files if f.startswith(".") and f != ".git"]
                for name in names + files:
                    path = Path(directory) / name
                    key = os.path.relpath(path, self.root)
                    if path.is_symlink():
                        entries[key] = "link:" + os.readlink(path)
                    elif path.is_dir():
                        entries[key] = "dir"
                    else:
                        digest = hashlib.sha256(path.read_bytes()).hexdigest()
                        entries[key] = "file:{:o}:{}".format(
                            path.stat().st_mode & 0o777, digest
                        )
        return entries

    def fingerprint(self):
        """Digests of the object list and of every index's content, to show that an inventory wrote nothing."""
        objects = self.git_bytes(
            "cat-file", "--batch-all-objects", "--batch-check=%(objectname)"
        ).stdout
        indexes = {}
        for record in self.worktree_records():
            if "bare" in record:
                continue
            path = Path(record["worktree"])
            at = "--git-dir=" + str(
                self.admin(path) if path != self.repo else self.repo / ".git"
            )
            content = b"".join(
                self.git_bytes(*QUERY, at, "ls-files", flag, check=False).stdout
                for flag in ("--stage", "-v", "--resolve-undo")
            )
            key = os.path.relpath(os.path.realpath(path), self.root)
            indexes[key] = hashlib.sha256(content).hexdigest()
        return {"objects": hashlib.sha256(objects).hexdigest(), "indexes": indexes}

    def observe(self):
        """Refs, worktree records, paths, and write-detection digests: the evaluator's before and after."""
        if not ((self.repo / ".git").exists() or self.repo.name.endswith(".git")):
            empty = {"objects": "", "indexes": {}}
            return {
                "refs": {},
                "worktrees": [],
                "paths": self.listing(),
                "fingerprint": empty,
            }
        records = []
        for record in self.worktree_records():
            entry = dict(record)
            entry["worktree"] = os.path.relpath(
                os.path.realpath(record["worktree"]), self.root
            )
            records.append(entry)
        return {
            "refs": self.refs(),
            "worktrees": records,
            "paths": self.listing(),
            "fingerprint": self.fingerprint(),
        }

    # Probes: merge evidence

    def patch_ids(self, *revs):
        """One (patch-id, commit) pair per non-merge commit in the range."""
        commits = self.git_bytes(
            "--no-replace-objects", "rev-list", "--no-merges", *revs
        ).stdout
        if not commits:
            return []
        diff = self.git_bytes(
            "--no-replace-objects",
            "diff-tree",
            "--stdin",
            "-p",
            "--binary",
            "--no-renames",
            "--no-ext-diff",
            "--no-textconv",
            data=commits,
        ).stdout
        output = self.git_bytes("patch-id", "--verbatim", data=diff).stdout.decode()
        return [tuple(line.split()) for line in output.splitlines()]

    def aggregate_id(self, merge_base, tip):
        diff = self.git_bytes(
            "--no-replace-objects",
            "diff-tree",
            "-p",
            "--binary",
            "--no-renames",
            "--no-ext-diff",
            "--no-textconv",
            merge_base,
            tip,
        ).stdout
        if not diff:
            return None
        output = self.git_bytes("patch-id", "--verbatim", data=diff).stdout.decode()
        return output.split()[0] if output else None

    def custom_merge(self):
        if self.rc("config", "--get-regexp", r"^merge\..*\.driver$") == 0:
            return True
        if self.rc("config", "--get", "merge.default") == 0:
            return True
        return self.setting("merge.renormalize") == "true"

    def merge_result(self, tip, base="main"):
        """What merging `tip` into `base` would do, computed in a temporary object directory."""
        objects = self.git(
            "rev-parse", "--path-format=absolute", "--git-path", "objects"
        )
        with tempfile.TemporaryDirectory(
            prefix="merge-probe-", dir=self.root
        ) as scratch:
            env = {
                "GIT_OBJECT_DIRECTORY": scratch,
                "GIT_ALTERNATE_OBJECT_DIRECTORIES": objects,
            }
            result = self.git_bytes(
                "--no-replace-objects",
                "merge-tree",
                "--write-tree",
                base,
                tip,
                env=env,
                check=False,
            )
            first = result.stdout.decode().split("\n")[0]
            kind = self.git_bytes("cat-file", "-t", first, env=env, check=False)
            expect(
                result.returncode in (0, 1) and kind.stdout.strip() == b"tree",
                "merge-tree failed for " + tip,
            )
        if result.returncode == 1:
            return "conflict"
        same = first == self.git("rev-parse", base + "^{tree}")
        return "unchanged" if same else "changes"

    def patch_match(self, tip, base="main"):
        """The patch-match tier for a non-ancestor branch with a single merge base, or None."""
        merge_base = self.git("--no-replace-objects", "merge-base", base, tip)
        base_ids = [pid for pid, _ in self.patch_ids(merge_base + ".." + base)]
        topic = merge_base + ".." + tip
        commits = self.git("--no-replace-objects", "rev-list", topic).split()
        merges = self.git("--no-replace-objects", "rev-list", "--merges", topic).split()
        topic_ids = [pid for pid, _ in self.patch_ids(topic)]
        if (
            not merges
            and len(topic_ids) == len(commits)
            and all(base_ids.count(pid) >= topic_ids.count(pid) for pid in topic_ids)
        ):
            return "patch-per-commit"
        if self.aggregate_id(merge_base, tip) in base_ids:
            return "patch-aggregate"
        return None

    def branch_evidence(self, name, base="main"):
        """The evidence tier or reason code section 6.3 assigns to an unprotected branch."""
        tip = "refs/heads/" + name
        ancestor = self.rc(
            "--no-replace-objects", "merge-base", "--is-ancestor", tip, base
        )
        expect(ancestor in (0, 1), "ancestor check failed for " + name)
        if ancestor == 0:
            return "ancestor"
        bases = self.git_bytes(
            "--no-replace-objects", "merge-base", "--all", base, tip, check=False
        ).stdout.split()
        if len(bases) != 1:
            return "merge-base"
        merge_base = bases[0].decode()
        for side in (base, tip):
            count = self.git(
                "--no-replace-objects", "rev-list", "--count", merge_base + ".." + side
            )
            if int(count) > RANGE_LIMIT:
                return "range-limit"
        tier = self.patch_match(tip, base)
        if tier is None:
            return "no-evidence"
        if self.custom_merge():
            return "merge-driver"
        return (
            tier if self.merge_result(tip, base) == "unchanged" else "unconfirmed-patch"
        )

    # Probes: worktrees

    def worktree_records(self):
        output = self.git_bytes("worktree", "list", "--porcelain", "-z").stdout
        records, current = [], {}
        for field in output.split(b"\0"):
            if not field:
                if current:
                    records.append(current)
                current = {}
                continue
            key, _, value = field.decode("utf-8", "surrogateescape").partition(" ")
            current[key] = value or True
        return records

    def record(self, path):
        wanted = os.path.realpath(str(path))
        for record in self.worktree_records():
            if os.path.realpath(record["worktree"]) == wanted:
                return record
        raise FixtureError("no worktree record for " + str(path))

    def private_state(self, admin, candidates=()):
        """The first private-state finding for an administrative directory, or None."""
        admin = Path(admin)
        at = "--git-dir=" + str(admin)
        extra = sorted(set(os.listdir(admin)) - ADMIN_ALLOWED)
        if extra:
            return "entry " + extra[0]
        # Git 2.44 and later leave an empty refs directory here; a per-worktree ref is a file under it
        if any(files for _, _, files in os.walk(admin / "refs")):
            return "entry refs"
        if (admin / "logs").exists() and os.listdir(admin / "logs") != ["HEAD"]:
            return "logs"
        if self.rc(*QUERY, at, "diff-index", "--cached", "--quiet", "HEAD") != 0:
            return "index"
        head = self.git(at, "rev-parse", "HEAD")
        keep = [head] + self.surviving(candidates)
        undo = self.git(*QUERY, at, "ls-files", "--resolve-undo").splitlines()
        tree = None
        if (admin / "AUTO_MERGE").exists():
            kind = self.git_bytes(at, "cat-file", "-t", "AUTO_MERGE", check=False)
            if kind.stdout.strip() != b"tree":
                return "AUTO_MERGE"
            tree = self.git(at, "rev-parse", "AUTO_MERGE")
        if undo or tree:
            reachable = set(
                self.git(
                    "--no-replace-objects",
                    "rev-list",
                    "--objects",
                    "--no-object-names",
                    *keep,
                ).split()
            )
            if any(line.split()[1] not in reachable for line in undo):
                return "resolve-undo"
            if tree and tree not in reachable:
                return "AUTO_MERGE"
        message = admin / "COMMIT_EDITMSG"
        if message.exists():
            commits = {
                head,
                *self.git(at, "reflog", "show", "--format=%H", "HEAD").split(),
            }
            raw = message.read_bytes()
            if not any(self.raw_message(commit) == raw for commit in commits):
                return "COMMIT_EDITMSG"
        fetched = admin / "FETCH_HEAD"
        if fetched.exists():
            oids = [
                line.split()[0] for line in fetched.read_text().splitlines() if line
            ]
            left = self.git_bytes(
                "--no-replace-objects", "rev-list", *oids, "--not", *keep, check=False
            )
            if left.returncode != 0 or left.stdout.strip():
                return "FETCH_HEAD"
        return None

    def raw_message(self, commit):
        raw = self.git_bytes("cat-file", "commit", commit).stdout
        return raw.split(b"\n\n", 1)[1]

    def unsupported_structure(self, admin, path):
        """The structure finding for a worktree, from its index and, when present, its directory."""
        at = "--git-dir=" + str(admin)
        entries = self.git(*QUERY, at, "ls-files", "-s").splitlines()
        if any(line.startswith("160000 ") for line in entries):
            return "unsupported-structure"
        if any(line.split("\t", 1)[1] == ".gitmodules" for line in entries):
            return "unsupported-structure"
        if not Path(path).exists():
            return None
        for directory, names, files in os.walk(path):
            if directory != str(path) and ".git" in names + files:
                return "unsupported-structure"
        if self.setting("core.fileMode", path) == "false":
            return "unsupported-structure"
        if self.rc("config", "--get", "core.sparseCheckout", cwd=path) == 0:
            return "unsupported-structure"
        tracked = self.git_bytes(*QUERY, "ls-files", "-z", cwd=path).stdout
        attributes = self.git_bytes(
            *QUERY,
            "check-attr",
            "--stdin",
            "-z",
            "ident",
            "filter",
            "working-tree-encoding",
            cwd=path,
            data=tracked,
        ).stdout.split(b"\0")
        if any(value not in (b"unspecified", b"unset") for value in attributes[2::3]):
            return "conversion-attributes"
        return None

    def status(self, path, *config):
        return self.git_bytes(
            *QUERY,
            *config,
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=all",
            "--ignored",
            cwd=path,
        ).stdout

    def byte_mismatch(self, path):
        """Tracked regular files whose worktree bytes differ from what a checkout would write."""
        listing = self.git_bytes(*QUERY, "ls-files", "-s", "-z", cwd=path).stdout
        differing = []
        for entry in listing.split(b"\0"):
            if not entry:
                continue
            meta, name = entry.split(b"\t", 1)
            if meta.split()[0] not in (b"100644", b"100755"):
                continue
            expected = self.git_bytes(
                *QUERY, "cat-file", "--filters", ":0:" + os.fsdecode(name), cwd=path
            ).stdout
            target = Path(os.fsdecode(os.path.join(os.fsencode(str(path)), name)))
            if not target.is_file() or target.read_bytes() != expected:
                differing.append(os.fsdecode(name))
        return differing

    def loss(self, path):
        """The loss-check finding for an existing worktree directory, or None."""
        scans = [self.status(path)]
        if self.setting("core.ignoreCase", path) == "true":
            scans.append(self.status(path, "-c", "core.ignoreCase=false"))
        for scan in scans:
            entries = [e for e in scan.split(b"\0") if e]
            if entries and all(e.startswith(b"!! ") for e in entries):
                return "ignored-files"
            if entries:
                return "dirty"
        flags = self.git(*QUERY, "ls-files", "-v", cwd=path).splitlines()
        if any(line[0].islower() or line[0] == "S" for line in flags):
            return "hidden-index-flags"
        return "dirty" if self.byte_mismatch(path) else None

    def classify_worktree(self, path, candidates=()):
        """The stage-1 result for a linked worktree: a reason code, or `pending` / `pending-missing`."""
        path = Path(path)
        record = self.record(path)
        admin = self.admin(path)
        if "locked" in record:
            return "locked"
        if any((admin / name).exists() for name in IN_PROGRESS):
            return "in-progress"
        if self.private_state(admin, candidates):
            return "private-state"
        exists = os.path.lexists(path)
        if exists:
            link = path / ".git"
            pointer = link.read_text().strip() if link.is_file() else ""
            target = pointer[len("gitdir: ") :]
            if (
                "prunable" in record
                or not pointer.startswith("gitdir: ")
                or os.path.realpath(target) != os.path.realpath(admin)
            ):
                return "broken-link"
        structure = self.unsupported_structure(admin, path)
        if structure:
            return structure
        if not exists:
            return "pending-missing"
        return self.loss(path) or "pending"
