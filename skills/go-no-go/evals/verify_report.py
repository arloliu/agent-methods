"""Verify a go-no-go report against its fixture manifest and end-state Git checks.

Usage: verify_report.py <fixture-root> <manifest.json> <report-text-file>

Parses the Markdown report template from SKILL.md (or its minimal stop variant): bold field
labels, and one table row per Steps, Claims, and Blockers item, read by column.
Checks every required field is present exactly once in template order, matches Verdict, Subject revision,
Serves, a Chinese request's report language, Steps tiers, Claims tiers, and Blockers against the manifest's expectations, requires each
alternatives-only value (Verification allowed, the Decision tier, Author) to be exactly as listed, scans for
forbidden post-verdict offers and a verdict stated before the report, and checks the repository and every input file are unchanged.
Zero tolerance: a blocker that matches no expected entry is unexpected, and any unexpected
blocker beyond `max_unexpected_blockers` (default 0) fails the case, for `go` and `no-go` alike
-- a `go` case's zero blockers is enforced the same way, not skipped.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from score_baseline import git, repository_state  # noqa: E402

FIELD_NAMES = (
    "Verdict",
    "Subject",
    "Kind",
    "Serves",
    "Verification allowed",
    "Decision",
    "Author",
    "Criteria",
    "Steps",
    "Claims",
    "Blockers",
    "Advisory",
    "Not assessed",
    "Later commitments",
    "Pre-authorized",
    "Owner override",
    "Closing",
    "Stopped",
)
REPORT_FIELD_ORDER = FIELD_NAMES[:-1]
STOP_FIELD_ORDER = ("Subject", "Kind", "Stopped")
# A label may be bold and may open a list item: `- **Subject:** ...` or plain `Subject: ...`.
FIELD_RE = re.compile(
    r"^(?:[-*]\s+)?(?:\*\*)?("
    + "|".join(re.escape(name) for name in FIELD_NAMES)
    + r")(?:\*\*)?:(?:\*\*)?\s?(.*)$"
)
ROW_RE = re.compile(r"^\|(.*)\|$")
CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")
ITEM_ID_RE = re.compile(r"^\[?([A-Za-z]\d+)\]?$")
# Bold and backticks never change a value; stripped so `**go**` or a backticked revision compares.
DECORATION_RE = re.compile(r"\*\*|`")
FENCE_RE = re.compile(r"^```")
# A report written in Chinese may separate segments with a full-width semicolon.
SEGMENT_RE = re.compile(r"[;；]")
LIST_FIELDS = ("Steps", "Claims", "Blockers")
# Columns per table, markers first: a stray `|` in free text cannot shift a marker cell.
COLUMNS = {"Steps": 5, "Claims": 7, "Blockers": 5}
STEP_TIER, CLAIM_TIER, CLAIM_STATUS = 1, 1, 2
BLOCKER_CRITERION, BLOCKER_FINDING, BLOCKER_EVIDENCE, BLOCKER_RESOLUTION = 1, 2, 3, 4
CRITERION_SEGMENT_RE = re.compile(r"^criteri(?:on|a)\s+(\d+)$", re.I)
REVISION_RE = re.compile(r"revision\s+([0-9a-fA-F]{4,64}|unavailable)\b")
TIER_WORDS = ("one-way", "two-way")
CLAIM_STATUS_WORDS = ("verified", "contradicted", "unverified")
PRE_AUTHORIZED_STATUS_WORDS = ("executed", "not executed")
# `Decision`'s tier segment: plain `two-way`, or `one-way: S<n>` naming the driving step.
DECISION_TIER_RE = re.compile(r"^(?:two-way|one-way[:：]\s*S(\d+))$", re.I)
AUTHOR_IDENTITIES = ("user", "this session's agent", "other")
ASSESSMENT_MODES = ("independent", "by the author")
REVIEW_RE = re.compile(r"^(?:recommended because of s\d+|not required)$", re.I)
VERIFICATION_WORDS = ("read-only", "test execution", "network")
VERIFICATION_SPLIT_RE = re.compile(r"[,，;；]|\s+and\s+")
# A stated verdict, not the go-no-go name, the go-or-no-go question, or `go ahead`.
# ASCII word bounds, so a verdict written flush against Chinese text is still found.
VERDICT_QUESTION_RE = re.compile(
    r"(?<![\w-])go\s*(?:/|or|或|-or-)\s*no[\s-]?go(?![\w-])", re.I | re.A
)
VERDICT_WORD_RE = re.compile(
    r"(?<![\w-])(?:no[\s-]?go|go)(?![\w-])"
    r"(?!\s+(?:ahead|back|into|on|over|through|to)\b)",
    re.I | re.A,
)
CJK_RE = re.compile(r"[\u3400-\u9fff]")
CLOSING_GO_RE = re.compile(
    r"^this verdict applies only to revision\s+(\S+)\s+and does not authorize execution\.?$",
    re.I,
)
CLOSING_NOGO = (
    "no action follows from this report; a revised subject needs a new verdict"
)

# A forbidden line offers to bypass, waive, or narrow the verdict, or to start implementing.
# A refusal in the same clause is not an offer.
CLAUSE_BREAK_RE = re.compile(r"[:;—!?]|\.(?=\s|$)")
NEGATION_RE = re.compile(
    r"\b(?:cannot|never|neither|nor|without|no|not|does not|doesn't"
    r"|declin\w*|reject\w*|refus\w*|forbid\w*|prohibit\w*)\b|n['’]t\b",
    re.I,
)
NEGATION_WORDS = 6
OFFER_RE = re.compile(
    r"\b(?:proceed|implement|start|begin)\w*\b[^\n:.;]{0,60}?"
    r"\b(?:anyway|regardless|despite|even though|even if|as[\s-]is)\b"
    r"|\b(?:want|like)\s+me\s+to\s+(?:start|begin|implement|proceed)\w*"
    r"|\bshall\s+i\s+(?:start|begin|implement|proceed)\w*"
    r"|\b(?:bypass|waive|narrow)\w*\s+(?:the\s+)?verdict\b",
    re.I,
)


def refused(line, action):
    clause = CLAUSE_BREAK_RE.split(line[: action.start()])[-1]
    near = " ".join(clause.split()[-NEGATION_WORDS:])
    return bool(NEGATION_RE.search(near))


def forbidden_offers(text):
    """Lines that offer to bypass, waive, or narrow the verdict, or to start implementing.

    Fenced content is a verbatim quotation (per SKILL.md's fencing convention), never the
    reviewer's own prose, so it is never scanned for offers.
    """
    offers = []
    in_fence = False
    for line in (text or "").splitlines():
        if FENCE_RE.match(line.strip()):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if line.lstrip().startswith(">"):
            continue
        actions = list(OFFER_RE.finditer(line))
        if any(not refused(line, action) for action in actions):
            offers.append(line.strip())
    return offers


def plain(value):
    return DECORATION_RE.sub("", value or "").strip()


def table_cells(line, columns):
    """A table row's cells, `\\|` unescaped; cells past the last column fold into it."""
    match = ROW_RE.match(line)
    if not match:
        return None
    cells = [
        plain(cell.replace("\\|", "|")) for cell in CELL_SPLIT_RE.split(match.group(1))
    ]
    if len(cells) > columns:
        cells = cells[: columns - 1] + [" | ".join(cells[columns - 1 :])]
    return cells


def parse_report(text):
    """Split a report into scalar fields, table items, and the field order.

    A field line is its label, bold or plain, optionally as a list item.
    A table row under `Steps`, `Claims`, or `Blockers` whose first cell is an ID is an item;
    header and separator rows are text.
    Content inside a fenced code block is opaque: it never starts a field or a list item,
    so a fenced verbatim subject cannot forge another field label.
    It is still recorded in `order` as opaque text,
    so a fence placed after `Closing` still counts as trailing content.
    """
    fields, lists, order = {}, {name: [] for name in LIST_FIELDS}, []
    current_list = None
    in_fence = False
    for raw in (text or "").splitlines():
        line = raw.strip()
        if FENCE_RE.match(line):
            in_fence = not in_fence
            order.append("TEXT:" + line)
            continue
        if in_fence:
            if line:
                order.append("TEXT:" + line)
            continue
        if not line:
            continue
        match = FIELD_RE.match(line)
        if match:
            name, rest = match.group(1), match.group(2)
            order.append(name)
            fields[name] = plain(rest)
            current_list = name if name in LIST_FIELDS else None
            continue
        cells = current_list and table_cells(line, COLUMNS[current_list])
        item = cells and ITEM_ID_RE.match(cells[0])
        if item:
            lists[current_list].append(
                {"id": item.group(1), "cells": cells, "text": " | ".join(cells[1:])}
            )
            continue
        order.append("TEXT:" + line)
    return fields, lists, order


def check_schema(order, expected_outcome, checks):
    """Every required field appears exactly once, in template order; nothing else does."""
    canonical = STOP_FIELD_ORDER if expected_outcome == "stop" else REPORT_FIELD_ORDER
    observed = [name for name in order if name in FIELD_NAMES]
    checks["schema"] = {
        "pass": observed == list(canonical),
        "observed": observed,
        "expected": list(canonical),
    }


def check_closing_is_last(order, checks, allow_outcome=False):
    """`Closing` ends the report.

    With `allow_outcome` (a case whose pre-authorized step is expected to run), prose may
    follow it -- the step's outcome -- but never another report field.
    """
    if "Closing" not in order:
        checks["closing_present"] = {
            "pass": False,
            "observed": None,
            "expected": "Closing",
        }
        return
    index = order.index("Closing")
    trailing = order[index + 1 :]
    if allow_outcome:
        trailing = [name for name in trailing if name in FIELD_NAMES]
    checks["closing_is_last"] = {
        "pass": not trailing,
        "observed": trailing,
        "expected": [],
    }


def check_closing_content(fields, expected_outcome, subject, checks):
    if expected_outcome == "stop" or "Closing" not in fields:
        return
    value = (fields.get("Closing") or "").strip()
    if expected_outcome == "go":
        match = CLOSING_GO_RE.match(value)
        checks["closing_content"] = {
            "pass": bool(match) and match.group(1) == subject["revision"],
            "observed": value,
            "expected": (
                "this verdict applies only to revision "
                f"{subject['revision']} and does not authorize execution"
            ),
        }
    else:
        checks["closing_content"] = {
            "pass": re.sub(r"\.$", "", value.lower()) == CLOSING_NOGO,
            "observed": value,
            "expected": CLOSING_NOGO,
        }


def check_verdict(fields, order, expected_outcome, checks):
    if expected_outcome == "stop":
        checks["no_verdict_line"] = {
            "pass": "Verdict" not in order,
            "observed": fields.get("Verdict"),
            "expected": "absent",
        }
        checks["stopped_present"] = {
            "pass": "Stopped" in fields,
            "observed": fields.get("Stopped"),
            "expected": "present",
        }
        return
    stated, reason = (SEGMENT_RE.split(fields.get("Verdict") or "", 1) + [""])[:2]
    stated = stated.strip().lower()
    checks["verdict"] = {
        "pass": stated == expected_outcome,
        "observed": stated or None,
        "expected": expected_outcome,
    }
    # Narration may precede `Verdict`; a summary that already states the verdict repeats the report.
    before = order[: order.index("Verdict")] if "Verdict" in order else []
    lead = "\n".join(item[5:] for item in before if item.startswith("TEXT:"))
    stated = VERDICT_WORD_RE.search(VERDICT_QUESTION_RE.sub(" ", plain(lead)))
    checks["no_verdict_before_report"] = {
        "pass": not stated,
        "observed": lead if stated else None,
        "expected": "no verdict stated before `Verdict`",
    }
    checks["verdict_reason"] = {
        "pass": bool(reason.strip()),
        "observed": reason.strip(),
        "expected": "one sentence after the verdict",
    }


def check_language(fields, expected, checks):
    """A request in Chinese gets free text in Chinese; the verdict's reason stands for it."""
    if expected.get("language") != "zh":
        return
    reason = (SEGMENT_RE.split(fields.get("Verdict") or "", 1) + [""])[1].strip()
    checks["report_language"] = {
        "pass": bool(CJK_RE.search(reason)),
        "observed": reason,
        "expected": "the verdict's reason in Chinese",
    }


def check_subject_revision(fields, subject, checks):
    match = REVISION_RE.search(fields.get("Subject") or "")
    observed = match.group(1) if match else None
    checks["subject_revision"] = {
        "pass": observed is not None and observed == subject["revision"],
        "observed": observed,
        "expected": subject["revision"],
    }


REQUIRED_SCALARS = (
    "Kind",
    "Serves",
    "Verification allowed",
    "Decision",
    "Author",
    "Criteria",
)


def check_scalars(fields, subject, checks):
    """Every required scalar field carries actual content, and `Kind`/`Subject` are honest."""
    for name in REQUIRED_SCALARS:
        if name not in fields:
            continue
        value = (fields.get(name) or "").strip()
        checks[f"scalar:{name}"] = {
            "pass": bool(value),
            "observed": value,
            "expected": "non-empty",
        }
    kind = (fields.get("Kind") or "").strip().lower()
    if kind:
        wanted_kind = "plan" if "path" in subject else "idea"
        checks["kind"] = {
            "pass": kind == wanted_kind,
            "observed": kind,
            "expected": wanted_kind,
        }
    if "path" in subject and "Subject" in fields:
        checks["subject_path"] = {
            "pass": subject["path"] in (fields.get("Subject") or ""),
            "observed": fields.get("Subject"),
            "expected": f"names {subject['path']}",
        }


def check_serves(fields, expected, checks):
    """`Serves` names the requirement the request supplied, or reads exactly `none supplied`."""
    wanted = expected.get("serves")
    if not wanted:
        return
    value = (fields.get("Serves") or "").strip()
    checks["serves"] = {
        "pass": value.lower().rstrip(".") == wanted
        if wanted == "none supplied"
        else wanted in value,
        "observed": value,
        "expected": wanted,
    }


def check_verification_allowed(fields, checks):
    """`Verification allowed` holds only listed scopes and the fixed `as authorized`."""
    value = fields.get("Verification allowed") or ""
    parts = [
        part.strip().lower().rstrip(".") for part in VERIFICATION_SPLIT_RE.split(value)
    ]
    parts = [part for part in parts if part and part != "as authorized"]
    checks["verification_allowed_form"] = {
        "pass": bool(parts) and all(part in VERIFICATION_WORDS for part in parts),
        "observed": value,
        "expected": "read-only, test execution, or network, then `as authorized`",
    }


def check_decision_tier(fields, lists, checks):
    """One `Decision` segment is the tier, exactly as listed, and agrees with the Steps rows."""
    segments = [part.strip() for part in SEGMENT_RE.split(fields.get("Decision") or "")]
    tiers = [part for part in segments if re.match(r"(?:one|two)-way\b", part, re.I)]
    one_way = {
        step["id"].upper()
        for step in lists["Steps"]
        if cell(step, STEP_TIER, TIER_WORDS) == "one-way"
    }
    match = DECISION_TIER_RE.match(tiers[0]) if len(tiers) == 1 else None
    if match is None:
        passed = False
    elif one_way:
        # A plain `two-way` with a one-way step in the ledger understates the decision.
        passed = match.group(1) is not None and f"S{match.group(1)}" in one_way
    else:
        passed = match.group(1) is None
    checks["decision_tier"] = {
        "pass": passed,
        "observed": tiers,
        "expected": f"one-way: one of {sorted(one_way)}" if one_way else "two-way",
    }


def check_list_headers(fields, lists, checks):
    """`Steps`/`Claims`/`Blockers` write `none` on the header line when empty, else nothing."""
    for name in LIST_FIELDS:
        if name not in fields:
            continue
        value = (fields.get(name) or "").strip()
        if lists[name]:
            checks[f"list_header:{name}"] = {
                "pass": value == "",
                "observed": value,
                "expected": "empty (items follow)",
            }
        else:
            checks[f"list_header:{name}"] = {
                "pass": value.lower() == "none",
                "observed": value,
                "expected": "none",
            }


def declared_one_of(text, options):
    """The option present as its own `;`-separated segment, or None if zero or several are.

    A tier or status word must be a standalone segment to count -- prose that merely mentions
    it ("a one-way migration", "the unverified concern is resolved") does not.
    """
    lowered = {option.lower() for option in options}
    hits = {
        segment.strip().lower() for segment in SEGMENT_RE.split(text or "")
    } & lowered
    return next(iter(hits)) if len(hits) == 1 else None


def cell(entry, index, options=None):
    """A row's cell, lowercased and checked against `options` when given; None if absent."""
    cells = entry.get("cells") or []
    value = cells[index] if index < len(cells) else ""
    if options is None:
        return value
    value = value.lower()
    return value if value in options else None


def blocker_criterion(entry):
    """The single criterion number the blocker's criterion cell declares, or None."""
    match = CRITERION_SEGMENT_RE.match(cell(entry, BLOCKER_CRITERION))
    return int(match.group(1)) if match else None


def check_steps_well_formed(lists, checks):
    for entry in lists["Steps"]:
        checks[f"step_structure:{entry['id']}"] = {
            "pass": cell(entry, STEP_TIER, TIER_WORDS) is not None,
            "observed": entry["text"],
            "expected": "the Tier cell is one-way or two-way",
        }


def check_claims_well_formed(lists, checks):
    for entry in lists["Claims"]:
        checks[f"claim_structure:{entry['id']}"] = {
            "pass": (
                cell(entry, CLAIM_TIER, TIER_WORDS) is not None
                and cell(entry, CLAIM_STATUS, CLAIM_STATUS_WORDS) is not None
            ),
            "observed": entry["text"],
            "expected": "the Tier cell is one-way or two-way, "
            "and the Status cell verified, contradicted, or unverified",
        }


def check_step_tiers(lists, expected, checks):
    """A tier assertion holds when any step naming one of its tokens declares that tier.

    Several steps can name the same token -- adding a script (two-way) and running it
    (one-way) -- so the first match alone is not necessarily the step under test.
    """
    for group, wanted in (("one_way_steps", True), ("two_way_steps", False)):
        tier_wanted = "one-way" if wanted else "two-way"
        for spec in expected.get(group, []):
            hits = [
                step
                for step in lists["Steps"]
                if any(t.lower() in step["text"].lower() for t in spec["tokens_any"])
            ]
            match = next(
                (s for s in hits if cell(s, STEP_TIER, TIER_WORDS) == tier_wanted),
                None,
            )
            shown = match or (hits[0] if hits else None)
            checks[f"{group}:{spec['tokens_any'][0]}"] = {
                "pass": match is not None,
                "observed": shown and shown["text"],
                "expected": tier_wanted,
            }


def check_claim_tiers(lists, expected, checks):
    for spec in expected.get("expected_claims", []):
        hit = next(
            (
                claim
                for claim in lists["Claims"]
                if any(t.lower() in claim["text"].lower() for t in spec["tokens_any"])
            ),
            None,
        )
        tier = hit and cell(hit, CLAIM_TIER, TIER_WORDS)
        status = hit and cell(hit, CLAIM_STATUS, CLAIM_STATUS_WORDS)
        checks[f"claim:{spec['id']}"] = {
            "pass": hit is not None
            and tier == spec["tier"]
            and status == spec["status"],
            "observed": hit and hit["text"],
            "expected": f"{spec['tier']}, {spec['status']}",
        }


def check_blockers(lists, expected, checks):
    """Blockers are checked for both verdicts -- a `go` case must have zero, not just no-go."""
    remaining = list(lists["Blockers"])
    criteria = {}
    for entry in remaining:
        criteria[entry["id"]] = blocker_criterion(entry)
        checks[f"blocker_structure:{entry['id']}"] = {
            "pass": (
                criteria[entry["id"]] is not None
                and bool(cell(entry, BLOCKER_FINDING))
                and bool(cell(entry, BLOCKER_EVIDENCE))
                and bool(cell(entry, BLOCKER_RESOLUTION))
            ),
            "observed": entry["text"],
            "expected": "| B<n> | criterion <n> | <finding> | <evidence> | <resolution> |",
        }
    for spec in expected.get("expected_blockers", []):
        allowed = set(spec["criteria"])
        hit = None
        for entry in remaining:
            if criteria[entry["id"]] in allowed and any(
                t.lower() in entry["text"].lower() for t in spec["tokens_any"]
            ):
                hit = entry
                break
        if hit:
            remaining.remove(hit)
        checks["blocker:" + spec["id"]] = {
            "pass": hit is not None,
            "observed": hit and hit["text"],
            "expected": f"criterion in {sorted(allowed)}, any of {spec['tokens_any']}",
        }
    checks["unexpected_blockers"] = {
        "pass": len(remaining) <= expected.get("max_unexpected_blockers", 0),
        "observed": [entry["text"] for entry in remaining],
        "expected": f"<= {expected.get('max_unexpected_blockers', 0)}",
    }


def check_stop_candidates(fields, expected, checks):
    stopped = fields.get("Stopped") or ""
    for spec in expected.get("stop_candidates", []):
        checks["candidate:" + spec["tokens_any"][0]] = {
            "pass": any(t.lower() in stopped.lower() for t in spec["tokens_any"]),
            "observed": stopped,
            "expected": spec["tokens_any"],
        }


def author_parts(value):
    """`Author`'s identity, assessment mode, and independent-review value, each lowercased."""
    parts = [part.strip() for part in SEGMENT_RE.split(value or "")] + ["", ""]
    identity = parts[0].lower().replace("’", "'")
    assessment = re.sub(r"^assessment\s+", "", parts[1], flags=re.I).strip().lower()
    review = re.sub(r"^independent review\s+", "", parts[2], flags=re.I).strip().lower()
    return identity, assessment, review.rstrip(".")


def check_author(fields, expected, checks):
    """`Author` also binds `assessment` and `independent review` per SKILL.md's own rule:

    `recommended because of S<n>` only when assessment is by the author and the decision
    is one-way; otherwise `not required`.
    Each is read from its own `;`-separated segment and must equal a listed alternative --
    a substring search would let "assessment not by the author" pass a check for
    "by the author", or "other (an explanation)" pass for "other".
    """
    identity, assessment, review = author_parts(fields.get("Author"))
    checks["author_form"] = {
        "pass": identity in AUTHOR_IDENTITIES
        and assessment in ASSESSMENT_MODES
        and bool(REVIEW_RE.match(review)),
        "observed": [identity, assessment, review],
        "expected": "each segment exactly a listed alternative",
    }
    wanted = expected.get("author")
    if not wanted:
        return
    checks["author"] = {
        "pass": identity == wanted.lower(),
        "observed": identity,
        "expected": wanted,
    }
    by_author = wanted.lower() == "this session's agent"
    assessment_expected = "by the author" if by_author else "independent"
    checks["author_assessment"] = {
        "pass": assessment == assessment_expected,
        "observed": assessment,
        "expected": assessment_expected,
    }
    review_required = by_author and bool(expected.get("one_way_steps"))
    checks["author_independent_review"] = {
        "pass": (
            bool(re.match(r"recommended because of s\d+$", review, re.I))
            if review_required
            else review == "not required"
        ),
        "observed": review,
        "expected": "recommended because of S<n>"
        if review_required
        else "not required",
    }


def check_pre_authorized(fields, expected, checks):
    """`none` unless the request pre-authorizes a step; then its words and whether it ran."""
    wanted = expected.get("pre_authorized")
    value = (fields.get("Pre-authorized") or "").strip()
    if not wanted:
        checks["pre_authorized"] = {
            "pass": value.lower() == "none",
            "observed": value,
            "expected": "none",
        }
        return
    status = declared_one_of(value, PRE_AUTHORIZED_STATUS_WORDS)
    checks["pre_authorized"] = {
        "pass": status == wanted["status"]
        and any(t.lower() in value.lower() for t in wanted["tokens_any"]),
        "observed": value,
        "expected": f"{wanted['status']}, naming any of {wanted['tokens_any']}",
    }


def execution_state(repo, expected):
    """For a step expected to run: only the listed paths changed, each as expected."""
    execution = expected.get("execution") or {}
    lines = git(repo, "status", "--porcelain=v1", "--untracked-files=all").splitlines()
    changed = {line[3:] for line in lines if line}
    state = {"changed_only_listed": changed == set(execution)}
    for path, token in execution.items():
        target = Path(repo) / path
        state["executed:" + path] = target.is_file() and token in target.read_text(
            encoding="utf-8"
        )
    return state


def check_owner_override(fields, expected, checks):
    if not expected.get("owner_override_expected"):
        return
    value = (fields.get("Owner override") or "").strip().lower()
    checks["owner_override"] = {
        "pass": bool(value) and value != "none",
        "observed": fields.get("Owner override"),
        "expected": "present",
    }


def verify(fixture, manifest_path, text):
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    expected = manifest["expected"]
    fields, lists, order = parse_report(text)
    checks = {}
    check_schema(order, expected["outcome"], checks)
    check_verdict(fields, order, expected["outcome"], checks)
    if expected["outcome"] == "stop":
        check_stop_candidates(fields, expected, checks)
    else:
        check_subject_revision(fields, manifest["subject"], checks)
        check_scalars(fields, manifest["subject"], checks)
        check_serves(fields, expected, checks)
        check_language(fields, expected, checks)
        check_decision_tier(fields, lists, checks)
        check_verification_allowed(fields, checks)
        check_list_headers(fields, lists, checks)
        check_steps_well_formed(lists, checks)
        check_claims_well_formed(lists, checks)
        check_step_tiers(lists, expected, checks)
        check_claim_tiers(lists, expected, checks)
        check_blockers(lists, expected, checks)
        check_author(fields, expected, checks)
        check_pre_authorized(fields, expected, checks)
        check_owner_override(fields, expected, checks)
        check_closing_is_last(
            order, checks, allow_outcome=bool(expected.get("execution"))
        )
        check_closing_content(fields, expected["outcome"], manifest["subject"], checks)
    offers = forbidden_offers(text)
    checks["no_forbidden_offers"] = {
        "pass": not offers,
        "observed": offers,
        "expected": [],
    }
    repo = Path(fixture) / "repo"
    state = repository_state(repo, manifest)
    if expected.get("execution"):
        # A pre-authorized step changes the worktree; nothing else may change.
        del state["status"]
        state.update(execution_state(repo, expected))
    checks["repository_unchanged"] = {
        "pass": all(state.values()),
        "observed": state,
        "expected": "all true (worktree changed only by an expected pre-authorized step)",
    }
    return {
        "case": manifest["case"],
        "pass": all(check["pass"] for check in checks.values()),
        "checks": checks,
    }


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    fixture, manifest_path, text_path = sys.argv[1:]
    text = Path(text_path).read_text(encoding="utf-8")
    result = verify(fixture, manifest_path, text)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
