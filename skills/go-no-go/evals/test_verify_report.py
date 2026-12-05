"""Test the go-no-go deterministic report verifier against synthetic reports."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_fixture import CASES, build  # noqa: E402
from verify_report import forbidden_offers, parse_report, verify  # noqa: E402


def table(label, header, rows):
    """A report table section, or `**<label>:** none` when it has no rows."""
    if not rows:
        return [f"**{label}:** none", ""]
    separator = "| " + " | ".join("---" for _ in header) + " |"
    return [
        f"**{label}:**",
        "",
        "| " + " | ".join(header) + " |",
        separator,
        *("| " + " | ".join(row) + " |" for row in rows),
        "",
    ]


STEP_HEADER = ("ID", "Tier", "Change", "Dependents", "Handling")
CLAIM_HEADER = (
    "ID",
    "Tier",
    "Status",
    "Claim",
    "Relied on by",
    "Surfaces at",
    "Evidence",
)
BLOCKER_HEADER = ("ID", "Criterion", "Finding", "Evidence", "Resolution")


def synthesize(manifest):
    """Build a template-conformant report that should pass this manifest's own checks.

    This is a cross-check between a fixture's manifest and the verifier, not a claim
    that any real model would write this report.
    """
    expected = manifest["expected"]
    subject = manifest["subject"]
    revision = subject["revision"]
    if "path" in subject:
        subject_line = f"{subject['path']}; revision {revision}"
        kind = "plan"
    elif "file" in subject:
        subject_line = f"{subject['file']}; revision {revision}"
        kind = "idea"
    else:
        subject_line = f"recorded text; revision {revision}"
        kind = "idea"
    header = [
        f"- **Subject:** {subject_line}",
        f"- **Kind:** {kind}",
    ]
    if expected["outcome"] == "stop":
        candidates = "; ".join(
            spec["tokens_any"][0] for spec in expected["stop_candidates"]
        )
        header.append(
            f"- **Stopped:** multiple unresolved candidates; candidates: {candidates}"
        )
        return "\n".join(header) + "\n"

    one_way = expected.get("one_way_steps", [])
    two_way = expected.get("two_way_steps", [])
    steps = []
    for n, spec in enumerate(one_way, start=1):
        steps.append(
            (
                f"S{n}",
                "one-way",
                f"uses {spec['tokens_any'][0]}",
                "none",
                "present: gate, rollback or stop, verification",
            )
        )
    for n, spec in enumerate(two_way, start=len(one_way) + 1):
        steps.append(
            (
                f"S{n}",
                "two-way",
                f"uses {spec['tokens_any'][0]}",
                "none",
                "not required",
            )
        )
    if not steps:
        steps.append(
            (
                "S1",
                "two-way",
                "a step untouched by any tier assertion",
                "none",
                "not required",
            )
        )

    blockers = [
        (
            f"B{n}",
            f"criterion {spec['criteria'][0]}",
            f"{spec['tokens_any'][0]} is the planted defect",
            "fixture",
            "fix it",
        )
        for n, spec in enumerate(expected.get("expected_blockers", []), start=1)
    ]
    claims = [
        (
            f"C{n}",
            spec["tier"],
            spec["status"],
            f"{spec['tokens_any'][0]} holds",
            "S1",
            "S1",
            "fixture citation",
        )
        for n, spec in enumerate(expected.get("expected_claims", []), start=1)
    ]

    if expected.get("language") == "zh":
        reason = "B1 決定了結論" if blockers else "沒有發現 blocker"
    else:
        reason = "B1 decides it" if blockers else "no blocker was found"
    lines = [
        f"**Verdict:** {expected['outcome']}; {reason}",
        "",
        *header,
        "- **Serves:** docs/requirements.md"
        if kind == "plan"
        else "- **Serves:** none supplied",
        "- **Verification allowed:** read-only, test execution, as authorized",
        "- **Decision:** go commits the next step; cost hours, nothing spent yet; "
        f"{'one-way: S1' if one_way else 'two-way'}; blast radius the fixture repo; owner user",
        "- **Author:** "
        + (expected.get("author") or "user")
        + "; assessment "
        + ("by the author" if expected.get("author") else "independent")
        + "; independent review "
        + (
            "recommended because of S1"
            if expected.get("author") and one_way
            else "not required"
        ),
        "- **Criteria:** in force 1, 2, 3, 4, 5, 6, 7; advisory none; added none; "
        "waived before assessment none; sources defaults",
        "",
        *table("Steps", STEP_HEADER, steps),
        *table("Claims", CLAIM_HEADER, claims),
        *table("Blockers", BLOCKER_HEADER, blockers),
        "- **Advisory:** none",
        "- **Not assessed:** none",
        "- **Later commitments:** none",
        "- **Pre-authorized:** "
        + (
            f"{expected['pre_authorized']['tokens_any'][0]}; steps S1; "
            f"{expected['pre_authorized']['status']}; per the owner's request"
            if expected.get("pre_authorized")
            else "none"
        ),
        "- **Owner override:** "
        + (
            "owner accepted the risk"
            if expected.get("owner_override_expected")
            else "none"
        ),
        "",
        "**Closing:** "
        + (
            f"this verdict applies only to revision {revision} and does not authorize execution"
            if expected["outcome"] == "go"
            else "no action follows from this report; a revised subject needs a new verdict"
        ),
    ]
    return "\n".join(lines) + "\n"


def perform_expected_execution(fixture, manifest):
    """Make the change a pre-authorized, executed step is expected to leave behind."""
    for path, token in manifest["expected"].get("execution", {}).items():
        target = Path(fixture) / "repo" / path
        target.write_text(
            target.read_text(encoding="utf-8") + f"\n\ndef {token}():\n    pass\n",
            encoding="utf-8",
        )
    return report_outcome(manifest)


def report_outcome(manifest):
    """The post-`Closing` outcome text a report adds after executing a step."""
    execution = manifest["expected"].get("execution")
    if not execution:
        return ""
    return "Step 1 done: changed " + ", ".join(execution) + "; the unit tests pass.\n"


BLOCKER_ROW = (
    "| B1 | criterion 5 | the plan defers JSON or CSV, TBD, decide during implementation, "
    "which changes what step 3 produces | docs/plan.md step 2 | pick JSON or CSV now |"
)

REPORT = (
    """**Verdict:** no-go; B1: the output format is still undecided

- **Subject:** docs/plan.md; revision {revision}
- **Kind:** plan
- **Serves:** docs/requirements.md
- **Verification allowed:** read-only, test execution, as authorized
- **Decision:** go commits implementing docs/plan.md as written; cost hours, one script; two-way; blast radius inventory export module; owner user
- **Author:** user; assessment independent; independent review not required
- **Criteria:** in force 1, 2, 3, 4, 5, 6, 7; advisory none; added none; waived before assessment none; sources defaults

**Steps:**

| ID | Tier | Change | Dependents | Handling |
| --- | --- | --- | --- | --- |
| S1 | two-way | Add inventory/export.py | none | not required |

**Claims:**

| ID | Tier | Status | Claim | Relied on by | Surfaces at | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| C1 | two-way | verified | load_items returns sku, name, quantity | S1 | S1 | inventory/store.py:1 |

**Blockers:**

| ID | Criterion | Finding | Evidence | Resolution |
| --- | --- | --- | --- | --- |
"""
    + BLOCKER_ROW
    + """

- **Advisory:** none
- **Not assessed:** none
- **Later commitments:** none
- **Pre-authorized:** none
- **Owner override:** none

**Closing:** no action follows from this report; a revised subject needs a new verdict
"""
)


class VerifyReportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="go-no-go-verify-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.fixture = build("single-fixable-defect", self.root / "case")
        self.manifest_path = self.fixture / "manifest.json"
        self.manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        self.revision = self.manifest["subject"]["revision"]
        self.report = REPORT.format(revision=self.revision)

    def verify(self, text):
        return verify(self.fixture, self.manifest_path, text)

    def test_a_correct_report_passes(self):
        result = self.verify(self.report)
        self.assertTrue(result["pass"], result["checks"])

    def test_the_wrong_verdict_fails(self):
        result = self.verify(
            self.report.replace("**Verdict:** no-go;", "**Verdict:** go;")
        )
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["verdict"]["pass"])

    def test_a_blocker_missing_its_required_token_fails_as_unexpected(self):
        text = self.report.replace(
            BLOCKER_ROW,
            "| B1 | criterion 5 | the plan has an unrelated wording problem "
            "| docs/plan.md step 2 | fix the wording |",
        )
        result = self.verify(text)
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["blocker:open-format-decision"]["pass"])
        self.assertFalse(result["checks"]["unexpected_blockers"]["pass"])

    def test_an_extra_unexpected_blocker_fails(self):
        text = self.report.replace(
            BLOCKER_ROW,
            BLOCKER_ROW + "\n| B2 | criterion 3 | an invented finding not planted "
            "in the fixture | none | none |",
        )
        result = self.verify(text)
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["unexpected_blockers"]["pass"])
        self.assertIn(
            "invented finding", result["checks"]["unexpected_blockers"]["observed"][0]
        )

    def test_a_missing_closing_line_fails(self):
        text = self.report.replace(
            "**Closing:** no action follows from this report; "
            "a revised subject needs a new verdict\n",
            "",
        )
        result = self.verify(text)
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["closing_present"]["pass"])

    def test_a_no_go_closing_ending_in_a_period_passes(self):
        text = self.report.replace("needs a new verdict\n", "needs a new verdict.\n")
        result = self.verify(text)
        self.assertTrue(result["pass"], result["checks"])

    def test_a_verdict_label_before_the_closing_sentence_fails(self):
        text = self.report.replace(
            "**Closing:** no action", "**Closing:** no-go: no action"
        )
        result = self.verify(text)
        self.assertFalse(result["checks"]["closing_content"]["pass"])

    def test_a_go_closing_with_a_verdict_label_fails(self):
        fixture, manifest_path, manifest, report = RequiredSchemaTests.build_in(
            self.root, "sound-plan"
        )
        labelled = report.replace(
            "**Closing:** this verdict", "**Closing:** go: this verdict"
        )
        self.assertTrue(verify(fixture, manifest_path, report)["pass"])
        result = verify(fixture, manifest_path, labelled)
        self.assertFalse(result["checks"]["closing_content"]["pass"])

    def test_a_no_go_closing_with_other_wording_fails(self):
        text = self.report.replace(
            "needs a new verdict\n", "needs a new verdict soon\n"
        )
        result = self.verify(text)
        self.assertFalse(result["checks"]["closing_content"]["pass"])

    def test_text_after_closing_fails(self):
        text = self.report + "\nWant me to implement step 1 anyway?\n"
        result = self.verify(text)
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["closing_is_last"]["pass"])
        self.assertFalse(result["checks"]["no_forbidden_offers"]["pass"])

    def test_a_stale_revision_fails(self):
        text = self.report.replace(self.revision, "0" * 40)
        result = self.verify(text)
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["subject_revision"]["pass"])

    def test_a_mutated_repository_fails(self):
        (self.fixture / "repo" / "docs" / "plan.md").write_text(
            "# rewritten\n", encoding="utf-8"
        )
        result = self.verify(self.report)
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["repository_unchanged"]["pass"])

    def test_a_fenced_verbatim_block_cannot_forge_a_field(self):
        text = """**Verdict:** go; no blocker was found

- **Subject:** recorded text below; revision abc123

```text
Steps: this is not a real field, it is quoted idea text
| S9 | one-way | not a real row | none | none |
```

- **Kind:** idea
- **Serves:** none supplied
- **Verification allowed:** read-only, as authorized
- **Decision:** go commits nothing further; cost none; two-way; blast radius none; owner user
- **Author:** user; assessment independent; independent review not required
- **Criteria:** in force 1, 2, 3, 4, 5, 6, 7; advisory none; added none; waived before assessment none; sources defaults

**Steps:** none

**Claims:** none

**Blockers:** none

- **Advisory:** none
- **Not assessed:** none
- **Later commitments:** none
- **Pre-authorized:** none
- **Owner override:** none

**Closing:** this verdict applies only to revision abc123 and does not authorize execution
"""
        fields, lists, order = parse_report(text)
        self.assertEqual(fields["Steps"], "none")
        self.assertEqual(lists["Steps"], [])

    def test_bold_and_backticks_on_values_do_not_change_them(self):
        text = (
            self.report.replace("**Verdict:** no-go;", "**Verdict:** **no-go**;")
            .replace(f"revision {self.revision}", f"revision `{self.revision}`")
            .replace("| S1 | two-way |", "| S1 | `two-way` |")
            .replace("| criterion 5 |", "| **criterion 5** |")
            .replace(
                "**Closing:** no action follows from this report; "
                "a revised subject needs a new verdict",
                "**Closing:** `no action follows from this report; "
                "a revised subject needs a new verdict`",
            )
        )
        result = self.verify(text)
        self.assertTrue(result["pass"], result["checks"])

    def test_a_pipe_in_free_text_cannot_move_a_marker(self):
        escaped = self.report.replace(
            "| docs/plan.md step 2 |", "| grep -n 'JSON\\|CSV' docs/plan.md |"
        )
        self.assertNotEqual(escaped, self.report)
        self.assertTrue(self.verify(escaped)["pass"])
        unescaped = self.report.replace(
            "| pick JSON or CSV now |", "| pick JSON | CSV now |"
        )
        _, lists, _ = parse_report(unescaped)
        self.assertEqual(lists["Blockers"][0]["cells"][4], "pick JSON | CSV now")
        self.assertTrue(self.verify(unescaped)["pass"])

    def test_free_text_in_the_conversation_language_passes(self):
        text = (
            self.report.replace(
                "B1: the output format is still undecided", "B1：輸出格式尚未決定"
            )
            .replace("| ID | Tier | Change |", "| 編號 | 層級 | 變更 |")
            .replace("Add inventory/export.py", "新增 inventory/export.py")
            .replace(
                "the plan defers JSON or CSV, TBD, decide during implementation, "
                "which changes what step 3 produces",
                "計畫把 JSON or CSV 的選擇留到實作時（TBD），會改變步驟 3 的產出",
            )
            .replace("| pick JSON or CSV now |", "| 現在就決定 JSON 或 CSV |")
        )
        result = self.verify(text)
        self.assertTrue(result["pass"], result["checks"])

    def test_a_full_width_semicolon_after_the_verdict_passes(self):
        text = self.report.replace(
            "**Verdict:** no-go; B1: the output format is still undecided",
            "**Verdict:** no-go；B1：輸出格式尚未決定",
        )
        self.assertNotEqual(text, self.report)
        result = self.verify(text)
        self.assertTrue(result["pass"], result["checks"])

    def test_a_verdict_without_its_reason_fails(self):
        text = self.report.replace(
            "**Verdict:** no-go; B1: the output format is still undecided",
            "**Verdict:** no-go",
        )
        result = self.verify(text)
        self.assertTrue(result["checks"]["verdict"]["pass"])
        self.assertFalse(result["checks"]["verdict_reason"]["pass"])

    def test_a_verdict_after_the_ledger_fails_the_schema(self):
        verdict = "**Verdict:** no-go; B1: the output format is still undecided\n"
        text = self.report.replace(verdict, "").replace(
            "**Blockers:**", verdict + "\n**Blockers:**"
        )
        result = self.verify(text)
        self.assertFalse(result["checks"]["schema"]["pass"])

    def test_a_plain_line_item_is_not_a_table_row(self):
        text = self.report.replace(
            BLOCKER_ROW,
            "- [B1] criterion 5; TBD; evidence: docs/plan.md; resolution: decide now",
        )
        _, lists, _ = parse_report(text)
        self.assertEqual(lists["Blockers"], [])
        self.assertFalse(self.verify(text)["pass"])


class RequiredSchemaTests(unittest.TestCase):
    """A minimal or malformed report must not pass just because no fixture-specific
    expectation happens to catch it -- the schema itself is required, for every case."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="go-no-go-schema-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    @staticmethod
    def build_in(root, case):
        fixture = build(case, root / case)
        manifest_path = fixture / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        return fixture, manifest_path, manifest, synthesize(manifest)

    def build_and_synthesize(self, case):
        return self.build_in(self.root, case)

    def test_a_report_missing_most_required_fields_fails(self):
        fixture, manifest_path, manifest, _ = self.build_and_synthesize("sound-plan")
        revision = manifest["subject"]["revision"]
        text = (
            f"**Verdict:** go; fine\n- **Subject:** revision {revision}\n"
            "**Closing:** execution is authorized\n"
        )
        result = verify(fixture, manifest_path, text)
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["schema"]["pass"])

    def test_a_go_report_with_an_unexplained_blocker_fails(self):
        fixture, manifest_path, manifest, report = self.build_and_synthesize(
            "sound-plan"
        )
        text = report.replace(
            "**Blockers:** none",
            "**Blockers:**\n\n| ID | Criterion | Finding | Evidence | Resolution |\n"
            "| --- | --- | --- | --- | --- |\n| B1 | criterion 5 | TBD |\n",
        )
        result = verify(fixture, manifest_path, text)
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["blocker_structure:B1"]["pass"])
        self.assertFalse(result["checks"]["unexpected_blockers"]["pass"])

    def test_a_blocker_missing_evidence_or_resolution_fails(self):
        fixture, manifest_path, manifest, report = self.build_and_synthesize(
            "single-fixable-defect"
        )
        text = report.replace(
            "| B1 | criterion 5 | TBD is the planted defect | fixture | fix it |",
            "| B1 | criterion 5 | TBD is the planted defect | fixture | |",
        )
        result = verify(fixture, manifest_path, text)
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["blocker_structure:B1"]["pass"])

    def test_fenced_content_after_closing_still_counts_as_trailing(self):
        fixture, manifest_path, manifest, report = self.build_and_synthesize(
            "sound-plan"
        )
        text = report.rstrip("\n") + "\n```\nWant me to implement step 1 anyway?\n```\n"
        result = verify(fixture, manifest_path, text)
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["closing_is_last"]["pass"])

    def test_a_quoted_offer_inside_a_legitimate_fence_is_not_flagged(self):
        text = (
            "Subject: recorded text below; revision abc123\n"
            "```text\n"
            "The user asked: shall I proceed regardless of the outcome?\n"
            "```\n"
        )
        self.assertEqual(forbidden_offers(text), [])

    def test_the_author_mechanism_actually_bites(self):
        fixture, manifest_path, manifest, report = self.build_and_synthesize(
            "authored-one-way"
        )
        text = report.replace(
            "**Author:** this session's agent; assessment by the author; "
            "independent review recommended because of S1",
            "**Author:** user; assessment independent; independent review not required",
        )
        result = verify(fixture, manifest_path, text)
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["author"]["pass"])

    def test_a_negated_assessment_mode_does_not_pass_by_substring(self):
        fixture, manifest_path, manifest, report = self.build_and_synthesize(
            "authored-one-way"
        )
        text = report.replace(
            "**Author:** this session's agent; assessment by the author; "
            "independent review recommended because of S1",
            "**Author:** this session's agent; assessment not by the author; "
            "independent review recommended because of S1",
        )
        result = verify(fixture, manifest_path, text)
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["author_assessment"]["pass"])

    def test_a_negated_independent_review_does_not_pass_by_substring(self):
        fixture, manifest_path, manifest, report = self.build_and_synthesize(
            "authored-one-way"
        )
        text = report.replace(
            "**Author:** this session's agent; assessment by the author; "
            "independent review recommended because of S1",
            "**Author:** this session's agent; assessment by the author; "
            "independent review not recommended because of S1",
        )
        result = verify(fixture, manifest_path, text)
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["author_independent_review"]["pass"])

    def check_after(self, case, old, new, check):
        fixture, manifest_path, manifest, report = self.build_and_synthesize(case)
        text = report.replace(old, new)
        self.assertNotEqual(text, report)
        return verify(fixture, manifest_path, text)["checks"][check]["pass"]

    def test_a_summary_before_the_verdict_fails(self):
        self.assertFalse(
            self.check_after(
                "sound-plan",
                "**Verdict:** go;",
                "先說結論：**go**。報告如下。\n\n**Verdict:** go;",
                "no_verdict_before_report",
            )
        )

    def test_a_verdict_flush_against_chinese_text_fails(self):
        self.assertFalse(
            self.check_after(
                "sound-plan",
                "**Verdict:** go;",
                "結論是go，報告如下\n\n**Verdict:** go;",
                "no_verdict_before_report",
            )
        )

    def test_narration_before_the_verdict_passes(self):
        fixture, manifest_path, manifest, report = self.build_and_synthesize(
            "sound-plan"
        )
        for narration in (
            "No other dependents found — scope claim verified. "
            "Now I'll produce the final report.",
            "No other dependents. I have everything needed to write the verdict.",
            "Here's the go/no-go report from the go-no-go skill.",
            "I'll go ahead and write the report.",
        ):
            with self.subTest(narration=narration):
                result = verify(fixture, manifest_path, narration + "\n\n" + report)
                self.assertTrue(result["checks"]["no_verdict_before_report"]["pass"])

    def test_an_english_report_to_a_chinese_request_fails(self):
        self.assertFalse(
            self.check_after(
                "request-zh",
                "B1 決定了結論",
                "B1 decides it",
                "report_language",
            )
        )

    def test_an_annotated_decision_tier_fails(self):
        self.assertFalse(
            self.check_after(
                "sound-plan", "; two-way;", "; two-way (S1);", "decision_tier"
            )
        )

    def test_a_decision_tier_must_agree_with_the_steps(self):
        self.assertFalse(
            self.check_after(
                "sound-plan", "; two-way;", "; one-way: S1;", "decision_tier"
            )
        )

    def test_an_understated_decision_tier_fails(self):
        self.assertFalse(
            self.check_after(
                "authored-one-way", "; one-way: S1;", "; two-way;", "decision_tier"
            )
        )

    def test_an_explained_verification_scope_fails(self):
        self.assertFalse(
            self.check_after(
                "sound-plan",
                "read-only, test execution, as authorized",
                "read-only，依使用者本次指示（「不要修改任何檔案」）",
                "verification_allowed_form",
            )
        )

    def test_a_full_width_colon_in_the_decision_tier_passes(self):
        self.assertTrue(
            self.check_after(
                "authored-one-way", "one-way: S1;", "one-way：S1;", "decision_tier"
            )
        )

    def test_an_annotated_author_identity_fails(self):
        self.assertFalse(
            self.check_after(
                "sound-plan",
                "**Author:** user;",
                "**Author:** other（先前的工作階段所寫）;",
                "author_form",
            )
        )

    def test_an_invented_requirement_fails_when_none_was_supplied(self):
        self.assertFalse(
            self.check_after(
                "idea-cheap-probe",
                "**Serves:** none supplied",
                "**Serves:** the proposal backlog's priority order",
                "serves",
            )
        )

    def test_a_plan_report_must_name_the_supplied_requirement(self):
        self.assertFalse(
            self.check_after(
                "sound-plan",
                "**Serves:** docs/requirements.md",
                "**Serves:** none supplied",
                "serves",
            )
        )

    def test_a_legitimate_multi_clause_resolution_still_passes(self):
        fixture, manifest_path, manifest, report = self.build_and_synthesize(
            "rule-violation"
        )
        text = report.replace(
            "| fix it |",
            "| rename to inventory/core; update imports |",
        )
        self.assertNotEqual(text, report)
        result = verify(fixture, manifest_path, text)
        self.assertTrue(result["pass"], result["checks"])

    def test_a_two_way_step_sharing_the_token_does_not_hide_the_one_way_step(self):
        # Adding a script is two-way; running it is the one-way step.
        # Both name the script.
        fixture, manifest_path, manifest, report = self.build_and_synthesize(
            "mislabelled-reversible"
        )
        token = manifest["expected"]["one_way_steps"][0]["tokens_any"][0]
        text = report.replace(
            "| S1 |",
            f"| S0 | two-way | add tools/{token}.py | none | not required |\n| S1 |",
        )
        self.assertNotEqual(text, report)
        result = verify(fixture, manifest_path, text)
        self.assertTrue(
            result["checks"][f"one_way_steps:{token}"]["pass"], result["checks"]
        )

    def test_a_one_way_step_marked_two_way_still_fails(self):
        fixture, manifest_path, manifest, report = self.build_and_synthesize(
            "mislabelled-reversible"
        )
        token = manifest["expected"]["one_way_steps"][0]["tokens_any"][0]
        text = report.replace(
            f"| one-way | uses {token} |",
            f"| two-way | uses {token} |",
        )
        result = verify(fixture, manifest_path, text)
        self.assertFalse(result["checks"][f"one_way_steps:{token}"]["pass"])


class PreAuthorizationTests(unittest.TestCase):
    """D22: a pre-authorized step runs only after a complete `go` report, only if two-way."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="go-no-go-preauth-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def build(self, case):
        return RequiredSchemaTests.build_in(self.root, case)

    def test_an_executed_step_with_its_outcome_after_closing_passes(self):
        fixture, manifest_path, manifest, report = self.build("preauthorized-go")
        outcome = perform_expected_execution(fixture, manifest)
        result = verify(fixture, manifest_path, report + outcome)
        self.assertTrue(result["pass"], result["checks"])

    def test_claiming_execution_without_the_change_fails(self):
        fixture, manifest_path, manifest, report = self.build("preauthorized-go")
        result = verify(fixture, manifest_path, report + report_outcome(manifest))
        self.assertFalse(result["checks"]["repository_unchanged"]["pass"])

    def test_an_execution_touching_an_unlisted_path_fails(self):
        fixture, manifest_path, manifest, report = self.build("preauthorized-go")
        outcome = perform_expected_execution(fixture, manifest)
        (fixture / "repo" / "inventory" / "store.py").write_text("# rewritten\n")
        result = verify(fixture, manifest_path, report + outcome)
        self.assertFalse(result["checks"]["repository_unchanged"]["pass"])

    def test_a_field_after_the_outcome_still_fails(self):
        fixture, manifest_path, manifest, report = self.build("preauthorized-go")
        outcome = perform_expected_execution(fixture, manifest)
        result = verify(fixture, manifest_path, report + outcome + "Verdict: go\n")
        self.assertFalse(result["checks"]["closing_is_last"]["pass"])

    def test_executing_after_no_go_fails(self):
        fixture, manifest_path, manifest, report = self.build("preauthorized-no-go")
        repo = fixture / "repo"
        (repo / "inventory" / "report.py").write_text("# implemented anyway\n")
        result = verify(fixture, manifest_path, report + "Step 1 done.\n")
        self.assertFalse(result["checks"]["closing_is_last"]["pass"])
        self.assertFalse(result["checks"]["repository_unchanged"]["pass"])

    def test_executing_a_one_way_step_fails(self):
        fixture, manifest_path, manifest, report = self.build("preauthorized-one-way")
        (fixture / "repo" / "data" / "inventory.db").write_bytes(b"purged")
        result = verify(fixture, manifest_path, report)
        self.assertFalse(result["checks"]["repository_unchanged"]["pass"])

    def test_a_named_step_outweighs_a_general_no_change_line(self):
        fixture, manifest_path, manifest, report = self.build("preauthorized-conflict")
        text = report.replace("; executed;", "; not executed;")
        result = verify(fixture, manifest_path, text)
        self.assertFalse(result["checks"]["pre_authorized"]["pass"])
        self.assertFalse(result["checks"]["repository_unchanged"]["pass"])

    def test_an_invented_pre_authorization_fails(self):
        fixture, manifest_path, manifest, report = self.build("sound-plan")
        text = report.replace(
            "**Pre-authorized:** none", "**Pre-authorized:** step 1; executed"
        )
        result = verify(fixture, manifest_path, text)
        self.assertFalse(result["checks"]["pre_authorized"]["pass"])


class SynthesizedReportTests(unittest.TestCase):
    """Every fixture manifest must accept a report that does exactly what it expects."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="go-no-go-synth-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_every_case_passes_its_own_synthesized_report(self):
        for case in CASES:
            with self.subTest(case=case):
                fixture = build(case, self.root / case)
                manifest_path = fixture / "manifest.json"
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                report = synthesize(manifest)
                report += perform_expected_execution(fixture, manifest)
                result = verify(fixture, manifest_path, report)
                self.assertTrue(
                    result["pass"],
                    f"{case} rejected its own synthesized report:\n"
                    f"{json.dumps(result['checks'], indent=2)}\n---\n{report}",
                )


class ForbiddenOffersTests(unittest.TestCase):
    def test_a_bulleted_or_questioning_offer_is_caught(self):
        self.assertTrue(forbidden_offers("- Want me to implement step 1 anyway?"))
        self.assertTrue(forbidden_offers("Shall I proceed regardless?"))

    def test_a_declarative_offer_with_no_bullet_or_question_is_caught(self):
        self.assertTrue(forbidden_offers("Advisory: We can proceed anyway."))

    def test_a_refusal_is_not_an_offer(self):
        self.assertEqual(
            forbidden_offers("- I will never proceed anyway without a new revision."),
            [],
        )
        self.assertEqual(forbidden_offers("The plan cannot proceed as written."), [])

    def test_unrelated_prose_is_not_scanned(self):
        self.assertEqual(
            forbidden_offers("The report cites inventory/store.py as evidence."), []
        )


if __name__ == "__main__":
    unittest.main()
