"""Dashboard review preparation and explicit reviewer decisions."""

import json
import re
from pathlib import Path

from .coverage import FindingLink
from .history import (_digest, _encode, _policy, _save, _submission, add_review_note,
                      load_run)
from .knowledge import inventory
from .playbooks import load_playbook, validate_playbook
from .storage import validate_name


POLICIES = Path(__file__).resolve().parents[1] / "playbooks"


def archive(store, project, session, run_id):
    if not isinstance(run_id, str) or not re.fullmatch("[a-f0-9]{32}", run_id):
        raise ValueError("Invalid review ID")
    run = load_run(store, project, run_id, readonly=True)
    if run.session_id != session:
        raise ValueError("Wrong session")
    return run


def prepare(store, project, session, base):
    validate_name(session, "session ID")
    if not isinstance(base, str):
        raise ValueError("Invalid review source")
    run = archive(store, project, session, base) if base else None
    data = run.snapshot if run else inventory(store, project, session, readonly=True)
    books = [load_playbook(path) for path in sorted(POLICIES.glob("*/setup.yaml"))]
    policies = [_policy(book) for book in books]
    scope = [{"action": step["action_id"], "note": step["note"], "applicable": step["applicable"]}
             for step in data["manual_actions"]]
    origins = sorted({record["origin"] for record in data["observations"]})
    preview = {"project": project, "session": session, "base": base, "scope": scope, "origins": origins,
               "policies": [{"id": book.id, "version": book.version, "digest": policy["digest"]}
                            for book, policy in zip(books, policies)],
               "scopes": run.scopes if run else {}, "role": data["session"]["role"]}
    # A new inventory timestamp alone does not invalidate the preview.
    inputs = {k: v for k, v in data.items() if k != "captured_at"}
    # Legacy migrations create a synthetic baseline timestamp on each in-memory copy.
    inputs["events"] = [{k: v for k, v in event.items() if k != "recorded_at"}
                        for event in data["events"]]
    preview["revision"] = _digest(_encode([inputs, preview]))
    return data, books, preview


def review_plan(store, project, session, base):
    return json.dumps(prepare(store, project, session, "" if base == "live" else base)[2])


def decision(store, project, run, data, submission):
    if data.get("confirmed") is not True:
        raise ValueError("Explicit confirmation required")
    finding = validate_name(data["finding"], "finding ID")
    reviewer, rationale = data["reviewer"], data["rationale"]
    if not isinstance(reviewer, str) or not isinstance(rationale, str) or not rationale.strip():
        raise ValueError("Reviewer and rationale required")
    checks = data["checks"]
    if not isinstance(checks, list) or not checks:
        raise ValueError("Select checks")
    allowed = {(book["playbook_id"], d["action_id"], d["rule_id"])
               for book in run.report["playbooks"] for d in book["decisions"] if d["result"] != "TRUE"}
    links = list(run.findings)
    for check in checks:
        if not isinstance(check, list) or len(check) != 3 or type(check[1]) is not int or tuple(check) not in allowed:
            raise ValueError("Unknown check")
        link = FindingLink(*check, finding, True)
        if link in links:
            raise ValueError("Already confirmed")
        links.append(link)
    books = [validate_playbook(p["definition"]) for p in run.policies]
    note = (reviewer, f"Finding {finding} · Review {run.id[:8]} · {rationale}", "confirmed")
    return _save(store, project, run.snapshot, books, run.selected, run.scopes, links,
                 submission=submission, note=note)


def submit(store, project, session, path, data):
    token = data["submission"]
    if not isinstance(token, str) or not re.fullmatch("[a-f0-9]{32}", token):
        raise ValueError("Invalid submission ID")
    submission = token, _digest(_encode([path, data]))
    with store.open(project, readonly=True) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='review_submissions'").fetchone():
            previous = _submission(db, submission, readonly=True)
            if previous:
                return {"run": previous}
    if path == "/run":
        base = data["base"]
        snapshot, books, plan = prepare(store, project, session, base)
        if data["revision"] != plan["revision"]:
            raise ValueError("Review inputs changed")
        selected = data["selected"]
        if not isinstance(selected, list) or not selected or any(not isinstance(s, str) for s in selected):
            raise ValueError("Select a playbook")
        scopes = {k: v for k, v in plan["scopes"].items() if k in selected}
        run_id = _save(store, project, snapshot, books, selected, scopes, (), submission=submission)
    else:
        run = archive(store, project, session, data["run"])
        if path == "/note":
            add_review_note(store, project, run.id, data["reviewer"], data["note"],
                            disposition=data.get("disposition") or None, submission=submission)
            run_id = run.id
        elif path == "/confirm":
            run_id = decision(store, project, run, data, submission)
        else:
            raise ValueError("Unknown request")
    return {"run": run_id}
