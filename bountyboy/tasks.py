"""Persistent reviewer checkpoints associated with an immutable review."""

from datetime import datetime, timezone
import json

from .history import _digest, _encode, _record_submission, _submission
from .privacy import approved_text
from .storage import validate_name


VERDICTS = ("CONFIRMED_VULNERABLE", "POTENTIALLY_VULNERABLE", "INCONCLUSIVE",
            "NO_ISSUE_OBSERVED", "NOT_APPLICABLE", "NOT_TESTED")


def queue(store, project, run, reviewer):
    reviewer = validate_name(reviewer, "reviewer")
    if run.snapshot["project"] != project:
        raise ValueError("Review project mismatch")
    with store.open(project) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS review_tasks (
            run_id TEXT REFERENCES review_runs(id), task TEXT, content TEXT,
            PRIMARY KEY(run_id, task))""")
        for book in run.report["playbooks"]:
            for item in book["gaps"] + book["decisions"]:
                if not item["rule_id"] or item.get("result") == "TRUE":
                    continue
                key = f"{book['playbook_id']}/{item['action_id']}/{item['rule_id']}"
                task = {"task": key, "reviewer": reviewer, "state": "pending", "events": []}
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
        matches = [item for b in run.report["playbooks"] if b["playbook_id"] == book
                   for item in b["decisions"] if item["action_id"] == int(action) and item["rule_id"] == rule]
        allowed = set(matches[0]["evidence_ids"]) if matches else set()
        if any(type(item) is not int for item in evidence) or not set(evidence) <= allowed:
            raise ValueError("Evidence must belong to the selected archived check")
        if verdict == "CONFIRMED_VULNERABLE":
            verified = [item for record in run.snapshot["observations"] for item in record["evidence"]
                        if item["id"] in evidence and item["evidence_origin"] == "local_suite"
                        and item["output_verified"] and item["outcome"] == "fail"]
            if not verified or not impact.strip() or matches[0]["result"] != "FALSE":
                raise ValueError("Confirmation requires a verified local failure and documented impact")
        event["recorded_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        task["state"] = state
        task["events"].append(event)
        db.execute("UPDATE review_tasks SET content=? WHERE run_id=? AND task=?",
                   (_encode(task), run.id, key))
        _record_submission(db, submission, run.id)
