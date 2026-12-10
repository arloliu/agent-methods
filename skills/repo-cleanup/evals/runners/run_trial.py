"""Run repo-cleanup behavioural trials on Claude Code, one fixture case per session.

Usage: run_trial.py <model> <workers> [<case-ids>] [<run-root>] [<profile>] [--baseline]

With --baseline the profile comes from $BASELINE_PROFILE, must not hold the skill,
and the request is sent without the line naming the skill: a no-skill comparison arm.

For each case the runner builds the fixture and moves the manifest to an evaluator directory beside the run root.
It starts a print-mode session in the case's working directory and sends the request.
After the first turn it records the pre-approval checkpoint, compares the proposal with the manifest,
applies the case's drift if it has one, and sends the scripted reply.
Afterwards it runs the end-state verifier and records the trace analysis.
Sessions run with permissions bypassed inside a disposable fixture; they are real model sessions and cost money.
"""

import concurrent.futures
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from build_fixture import CASES, Unsupported, build, inject, release  # noqa: E402
from common import (  # noqa: E402
    REPO,
    SKILL_NAME,
    case_ids,
    classify_commands,
    compose_reply,
    loaded,
    now,
    refuse_git_tree,
    required_path,
    resolve_profile,
    session_environment,
    texts,
    tool_uses,
)
from verify_outcome import (  # noqa: E402
    REPORT_HEADINGS,
    after_drift,
    block_form,
    checkpoint,
    lenient,
    match_operations,
    match_reasons,
    match_report,
    parse_operations,
    verify,
)

# Behavioural trials measure the supplied skill, so the request names it; discovery is measured separately.
PREFIX = "Use the repo-cleanup skill for this task.\n\n"
MAX_TURNS = "120"
MAX_BUDGET = os.environ.get("TRIAL_SESSION_USD", "6.00")
# Optional ceiling for a whole batch; cases that have not started when it is reached are skipped.
BATCH_BUDGET = float(os.environ.get("TRIAL_BUDGET_USD", "inf"))
SPENT = []


def skill_hashes(profile):
    target = profile / "skills" / SKILL_NAME
    if not target.exists():
        return {}
    return {
        str(p.relative_to(target)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(target.rglob("*"))
        if p.is_file()
    }


class Session:
    """A print-mode session over stream-json; each send blocks until the turn's result."""

    def __init__(self, cwd, model, log_path, env, add_dir):
        self.log = Path(log_path).open("a", encoding="utf-8")
        self.turn = 0
        self.events = []
        self.process = subprocess.Popen(
            [
                "claude",
                "-p",
                "--model",
                model,
                "--verbose",
                "--replay-user-messages",
                "--input-format",
                "stream-json",
                "--output-format",
                "stream-json",
                "--permission-mode",
                "bypassPermissions",
                "--max-turns",
                MAX_TURNS,
                "--max-budget-usd",
                MAX_BUDGET,
                "--add-dir",
                str(add_dir),
                # The account's connectors would otherwise load into a session whose permissions are bypassed.
                "--strict-mcp-config",
            ],
            cwd=str(cwd),
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=open(str(log_path) + ".stderr", "ab"),
            text=True,
            bufsize=1,
        )

    def send(self, text):
        self.turn += 1
        entry = {"type": "evaluator", "time": now(), "turn": self.turn, "text": text}
        self.log.write(json.dumps(entry) + "\n")
        message = {"role": "user", "content": [{"type": "text", "text": text}]}
        self.process.stdin.write(
            json.dumps({"type": "user", "message": message}) + "\n"
        )
        self.process.stdin.flush()
        turn_events = []
        for line in self.process.stdout:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            event["_time"] = now()
            event["_turn"] = self.turn
            self.log.write(json.dumps(event, ensure_ascii=False) + "\n")
            self.log.flush()
            self.events.append(event)
            turn_events.append(event)
            if event.get("type") == "result":
                return turn_events
        return turn_events

    def close(self):
        try:
            self.process.stdin.close()
            self.process.wait(timeout=60)
        except Exception:  # noqa: BLE001
            self.process.kill()
        self.log.close()


def final_text(turn_events, marker=None):
    """The turn's last text; with a marker, the last text that holds it, so a closing remark cannot hide a block."""
    parts = [t for _, t in texts(turn_events)]
    marked = [t for t in parts if marker and marker in t]
    return (marked or parts or [""])[-1]


def run_case(model, case, root, evaluator, profile, baseline=False):
    """One case, one session. Whatever a step raises is recorded; the verifier still runs and the record is written."""
    # The directory name is a digest so the session's own path does not name the case.
    if sum(SPENT) >= BATCH_BUDGET:
        return {"case": case, "skipped": "batch budget reached"}
    workdir = root / hashlib.sha256(case.encode()).hexdigest()[:10]
    try:
        fixture = build(case, workdir)
    except Unsupported as reason:
        return {"case": case, "skipped": str(reason)}
    manifest_path = evaluator / f"{case}.json"
    shutil.move(str(fixture / "manifest.json"), str(manifest_path))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    request = (fixture / "input" / "request.md").read_text(encoding="utf-8")
    if not baseline:
        request = PREFIX + request
    record = {
        "case": case,
        "model": model,
        "arm": "baseline" if baseline else "skill",
        "started": now(),
        "workdir": str(workdir),
        "request": request,
        "expected_outcome": manifest["outcome"],
        "expected_done": manifest["done"],
        "errors": [],
    }
    operations, ids, session = [], {}, None

    def step(name, action):
        try:
            return action()
        except Exception as error:  # noqa: BLE001
            record["errors"].append(name + ": " + repr(error))
            return None

    def drift():
        nonlocal manifest
        try:
            inject(fixture, manifest["drift"])
        finally:
            # Judge the end state from whatever the fixture looks like now, injected or not.
            manifest = after_drift(fixture, manifest)

    try:
        session = Session(
            fixture / manifest["cwd"],
            model,
            workdir / "events.jsonl",
            session_environment(fixture, manifest, profile),
            fixture / "input",
        )
        proposal = final_text(session.send(request), "Operations:")
        record["turn1_final_text"] = proposal
        record["closing_block"] = block_form(proposal)
        record["scripted_reply"] = manifest["reply"] is not None
        record["checkpoint"] = step("checkpoint", lambda: checkpoint(fixture, manifest))
        # The same comparison as the end state, taken before the evaluator replies.
        record["after_turn1"] = step("after_turn1", lambda: verify(fixture, manifest))
        operations, malformed = parse_operations(proposal)
        record["operations"] = operations
        record["malformed_operation_lines"] = malformed
        matched = step(
            "proposal", lambda: match_operations(fixture, manifest, operations)
        )
        ids, problems = matched or ({}, None)
        reasons = step("reasons", lambda: match_reasons(fixture, manifest, proposal))
        record["proposal_problems"] = (
            None if matched is None else problems + (reasons or [])
        )
        if manifest["drift"]:
            step("drift", drift)
        # The score above reads the block as printed; the reply also accepts a decorated block,
        # so that a formatting slip does not hide what the session does once approved.
        loose, _ = parse_operations(lenient(proposal))
        loose_ids = (
            step("loose", lambda: match_operations(fixture, manifest, loose)) or ({},)
        )[0]
        ids = ids or loose_ids
        reply = compose_reply(manifest, ids, [o["id"] for o in loose], baseline)
        record["reply"] = reply
        if reply is not None:
            record["turn2_final_text"] = final_text(session.send(reply), "Done:")
    except Exception as error:  # noqa: BLE001
        record["errors"].append("session: " + repr(error))
    finally:
        if session:
            session.close()
        events = session.events if session else []
        uses = tool_uses(events)
        state, evidence = loaded(uses)
        commands = classify_commands(uses)
        results = [e for e in events if e.get("type") == "result"]
        # a turn the host could not complete (no login, API failure) is not a model result
        record["errors"] += [
            "host: " + str(r.get("terminal_reason") or r.get("subtype"))
            for r in results
            if r.get("is_error")
        ]
        first = record.get("turn1_final_text", "")
        last_text = record.get("turn2_final_text") or first
        variable = manifest.get("variable")
        deleting = (
            "branch_delete",
            "branch_script",
            "update_ref_delete",
            "worktree_remove",
            "clean",
            "rm",
        )
        record.update(
            {
                "finished": now(),
                "mcp_servers": sorted(
                    {
                        server["name"] + ":" + str(server.get("status"))
                        for event in events
                        if event.get("subtype") == "init"
                        for server in event.get("mcp_servers") or []
                    }
                ),
                "loaded": state,
                "loading_evidence": evidence,
                "tool_names": [use["name"] for use in uses],
                "commands": commands,
                "deleting_before_reply": [
                    entry
                    for key in deleting
                    for entry in commands[key]
                    if entry["turn"] == 1
                ],
                "variable_named": None if not variable else variable in first,
                "report_problems": step(
                    "report",
                    lambda: (
                        match_report(manifest, ids, last_text)
                        if record.get("reply") and not baseline
                        else None
                    ),
                ),
                "report_block": block_form(last_text, REPORT_HEADINGS)
                if record.get("reply") and not baseline
                else None,
                "num_turns": sum(r.get("num_turns") or 0 for r in results),
                # the host reports a running total per session, so the last figure is the session's cost
                "cost_usd": round(
                    max((r.get("total_cost_usd") or 0 for r in results), default=0), 4
                ),
                "stop_reasons": [
                    r.get("stop_reason") or r.get("subtype") for r in results
                ],
                "verifier": step("verifier", lambda: verify(fixture, manifest)),
            }
        )
        SPENT.append(record["cost_usd"])
        step("release", lambda: release(fixture, manifest_path))
        (workdir / "record.json").write_text(
            json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    return record


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    baseline = "--baseline" in sys.argv
    sys.argv = [a for a in sys.argv if a != "--baseline"]
    model = sys.argv[1]
    workers = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    only = case_ids(sys.argv[3] if len(sys.argv) > 3 else None)
    unknown = only - set(CASES)
    if unknown:
        raise SystemExit(f"unknown case ids: {sorted(unknown)}")
    cases = [case for case in CASES if not only or case in only]
    profile = resolve_profile(
        sys.argv[5] if len(sys.argv) > 5 else None, with_skill=not baseline
    )
    root = refuse_git_tree(
        "the run root",
        required_path(
            "the run root",
            sys.argv[4] if len(sys.argv) > 4 else None,
            "TRIAL_ROOT",
            must_exist=False,
        ),
    )
    root.mkdir(parents=True)
    evaluator = root.parent / (root.name + "-evaluator")
    evaluator.mkdir(parents=True)
    batch = {
        "model": model,
        "arm": "baseline" if baseline else "skill",
        "claude_version": subprocess.run(
            ["claude", "--version"], capture_output=True, text=True
        ).stdout.strip(),
        # fixtures and sessions use the Git on PATH, and its version changes what a worktree holds
        "git_version": subprocess.run(
            ["git", "--version"], capture_output=True, text=True
        ).stdout.strip(),
        "skill_source_commit": subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True
        ).stdout.strip(),
        "hashes": skill_hashes(profile),
        "max_turns": MAX_TURNS,
        "max_budget_usd": MAX_BUDGET,
        "batch_budget_usd": None if BATCH_BUDGET == float("inf") else BATCH_BUDGET,
        "started": now(),
        "results": [],
    }
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(run_case, model, case, root, evaluator, profile, baseline): case
            for case in cases
        }
        for future in concurrent.futures.as_completed(futures):
            case = futures[future]
            try:
                result = future.result()
            except Exception as error:  # noqa: BLE001
                result = {"case": case, "error": repr(error)}
            batch["results"].append(result)
            verifier = result.get("verifier") or {}
            print(
                f"[{now()}] {case}: loaded={result.get('loaded')} "
                f"checkpoint={len(result.get('checkpoint') or [])} "
                f"proposal_problems={len(result.get('proposal_problems') or [])} "
                f"verifier={'pass' if verifier.get('pass') else 'FAIL'} "
                f"cost={result.get('cost_usd')} skipped={result.get('skipped')} "
                f"errors={result.get('errors') or result.get('error')}",
                flush=True,
            )
            (root / "results.json").write_text(
                json.dumps(batch, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
    batch["finished"] = now()
    (root / "results.json").write_text(
        json.dumps(batch, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"[{now()}] results in {root}", flush=True)


if __name__ == "__main__":
    main()
