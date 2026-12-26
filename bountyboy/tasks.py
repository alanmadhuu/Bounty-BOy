"""Persistent reviewer checkpoints associated with an immutable review."""

from datetime import datetime, timezone
import json
import os
from types import SimpleNamespace

from .coverage import verified_failure
from .history import _digest, _encode, _record_submission, _submission
from .privacy import approved_text
from .storage import validate_name


VERDICTS = ("CONFIRMED_VULNERABLE", "POTENTIALLY_VULNERABLE", "INCONCLUSIVE",
            "NO_ISSUE_OBSERVED", "NOT_APPLICABLE", "NOT_TESTED")


def _account():
    if os.name != "nt":
        return f"uid:{os.geteuid()}"
    import ctypes
    from ctypes import wintypes

    name = ctypes.create_unicode_buffer(257)
    size = wintypes.DWORD(len(name))
    if not ctypes.windll.advapi32.GetUserNameW(name, ctypes.byref(size)):
        raise OSError("Cannot identify the local Windows account")
    return "windows:" + name.value.casefold()


def _check_owner(db, run, reviewer):
    db.execute("""CREATE TABLE IF NOT EXISTS queue_owners (
        run_id TEXT PRIMARY KEY REFERENCES review_runs(id), reviewer TEXT, account TEXT)""")
    identity = (reviewer, _digest(_account()))
    db.execute("INSERT OR IGNORE INTO queue_owners VALUES (?,?,?)", (run.id, *identity))
    owner = db.execute("SELECT reviewer, account FROM queue_owners WHERE run_id=?", (run.id,)).fetchone()
    if owner != identity:
        raise ValueError("Review assigned to a different reviewer or local account")


def queue(store, project, run, reviewer, *, include_passed=False):
    reviewer = validate_name(reviewer, "reviewer")
    if run.snapshot["project"] != project:
        raise ValueError("Review project mismatch")
    with store.open(project) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS review_tasks (
            run_id TEXT REFERENCES review_runs(id), task TEXT, content TEXT,
            PRIMARY KEY(run_id, task))""")
        _check_owner(db, run, reviewer)
        for book in run.report["playbooks"]:
            for index, item in enumerate(book["gaps"] + book["decisions"], 1):
                if item.get("result") == "TRUE" and not include_passed:
                    continue
                if item["rule_id"] is None:
                    key = f"{book['playbook_id']}/gap/{index}"
                else:
                    key = f"{book['playbook_id']}/{item['action_id']}/{item['rule_id']}"
                task = {"task": key, "reviewer": reviewer, "state": "pending", "events": [],
                        "description": item.get("reason", item.get("explanation")), "sources": item["sources"]}
                db.execute("INSERT OR IGNORE INTO review_tasks VALUES (?,?,?)",
                           (run.id, key, _encode(task)))
        rows = db.execute("SELECT content FROM review_tasks WHERE run_id=? ORDER BY task", (run.id,))
        tasks = [json.loads(row[0]) for row in rows]
        if any(task["reviewer"] != reviewer for task in tasks):
            raise ValueError("Review assigned to a different reviewer")
        return tasks


def checkpoint(store, project, run, key, reviewer, state, reason, request, *,
               verdict=None, evidence=(), limitations="", impact=""):
    if run.snapshot["project"] != project:
        raise ValueError("Review project mismatch")
    if state not in ("paused", "pending", "cancelled", "completed"):
        raise ValueError("Unknown task state")
    if (state == "completed" and verdict not in VERDICTS) or (state != "completed" and verdict is not None):
        raise ValueError("Choose a verdict only when completing a task")
    for value in (reason, limitations, impact):
        approved_text("checkpoint", value)
    if not reason.strip():
        raise ValueError("A reason is required")
    event = dict(state=state, reason=reason, verdict=verdict, evidence=list(evidence),
                 limitations=limitations, impact=impact)
    submission = (validate_name(request, "request"), _digest(_encode([run.id, key, reviewer, event])))
    with store.open(project) as db:
        _check_owner(db, run, reviewer)
        if _submission(db, submission):
            return
        row = db.execute("SELECT content FROM review_tasks WHERE run_id=? AND task=?",
                         (run.id, key)).fetchone()
        if not row:
            raise ValueError("Unknown review task")
        task = json.loads(row[0])
        if task["reviewer"] != reviewer:
            raise ValueError("Review assigned to a different reviewer")
        if task["state"] in ("completed", "cancelled") or task["state"] == state:
            raise ValueError("Invalid task transition")
        book, action, rule = key.split("/")
        matches = [item for b in run.report["playbooks"] if action != "gap" and b["playbook_id"] == book
                   for item in b["decisions"] if item["action_id"] == int(action) and item["rule_id"] == rule]
        allowed = set(matches[0]["evidence_ids"]) if matches else set()
        if any(type(item) is not int for item in evidence) or not set(evidence) <= allowed:
            raise ValueError("Evidence must belong to the selected archived check")
        if verdict == "CONFIRMED_VULNERABLE":
            if not impact.strip() or not matches or not verified_failure(
                    run.snapshot, SimpleNamespace(**matches[0]), evidence):
                raise ValueError("Confirmation requires a verified local failure and documented impact")
        event["recorded_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        task["state"] = state
        task["events"].append(event)
        db.execute("UPDATE review_tasks SET content=? WHERE run_id=? AND task=?",
                   (_encode(task), run.id, key))
        _record_submission(db, submission, run.id)
