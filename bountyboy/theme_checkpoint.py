"""Manual checkpoints for a verified, disposable theme export. No network or audit."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

from .history import _digest
from .knowledge import check_version
from .privacy import approved_text
from .regression import RegressionRun, _validate_run
from .storage import validate_name
from .tasks import VERDICTS, _account
from . import theme_report
from .theme_release import check


def preview(pairs):
    verified = check(pairs, matrix=True)
    sessions = []
    for session in verified["sessions"]:
        matrix = session["matrix"]
        sessions.append({
            "source": matrix["source"], "capture": matrix["sha256"],
            "bundle": verified["release"]["sha256"],
            "questions": matrix["questions"], "skipped": matrix["skipped"],
            "posts": [{**row, "state": "pending", "history": []} for row in matrix["rows"]],
        })
    return sessions


def context(session, project, build, role, environment, reviewer):
    for name in (project, role, environment, reviewer):
        validate_name(name)
    check_version(build)
    return dict(project=project, build=build, role=role, environment=environment,
                reviewer=reviewer, account=_digest(_account()), capture=session["capture"],
                bundle=session["bundle"])


def start(path, scope):
    # Only a new journal can acquire an owner. Never initialize an existing database.
    with path.open("xb"):
        pass
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE lab_scope (content TEXT NOT NULL)")
        db.execute("INSERT INTO lab_scope VALUES (?)", (json.dumps(scope),))
        db.execute("""CREATE TABLE lab_events (
            request TEXT PRIMARY KEY, post INTEGER, payload TEXT, recorded TEXT,
            evidence_id TEXT UNIQUE)""")


def attachment(path, scope, post):
    with path.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("Test output exceeds 64 KiB")
    data = json.loads(raw)
    if not isinstance(data, dict) or set(data) != {"project", "capture", "post", "result"}:
        raise ValueError("Expected scoped local test output")
    if (data["project"] != scope["project"] or data["capture"] != scope["capture"]
            or type(data["post"]) is not int or data["post"] != post):
        raise ValueError("Test output belongs to another project or exchange")
    fields = data["result"]
    if not isinstance(fields, dict) or not all(isinstance(v, str) for v in fields.values()):
        raise ValueError("Expected a sanitized test record")
    try:
        run = RegressionRun(**{**fields, "executed_at": datetime.fromisoformat(fields["executed_at"])})
    except (KeyError, TypeError, ValueError):
        raise ValueError("Invalid test fields or timestamp") from None
    _validate_run(run)
    if run.origin != "local_suite" or any(fields[key] != scope[key] for key in ("build", "role", "environment")):
        raise ValueError("Expected a local suite result matching the review context")
    if run.executed_at > datetime.now(timezone.utc):
        raise ValueError("Future test result")
    return {"sha256": sha256(raw).hexdigest(), "result": fields}


def journal(path, scope, session, *, post=None, state=None, reason=None, request=None, result=None,
            verdict=None, limitations=None):
    if (scope["capture"], scope["bundle"]) != (session["capture"], session["bundle"]):
        raise ValueError("Wrong capture or playbook revision")
    rows = {item["post"]: {**item, "history": []} for item in session["posts"]}
    if state is None and any(value is not None for value in (post, reason, request, result, verdict, limitations)):
        raise ValueError("Choose a checkpoint state")
    mode = "rw" if state else "ro"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=" + mode, uri=True)) as db, db:
        db.execute("BEGIN IMMEDIATE" if state else "BEGIN")
        if json.loads(db.execute("SELECT content FROM lab_scope").fetchone()[0]) != scope:
            raise ValueError("Journal context or reviewer mismatch. For new evidence use --start with a new journal.")
        # Position zero is reserved for a review-wide close. XML positions start at one.
        closed = db.execute("SELECT 1 FROM lab_events WHERE post=0").fetchone()
        if state:
            if state == "closed":
                if post is not None:
                    raise ValueError("Close the entire journal without a POST position")
                post = 0
            elif type(post) is not int or post not in rows or state not in STATES:
                raise ValueError("Unknown POST or checkpoint state")
            validate_name(request, "request")
            if not approved_text("reason", reason).strip():
                raise ValueError("A reason or question is required")
            if (state == "attached") != (result is not None):
                raise ValueError("Supply a result only for attached")
            event = dict(state=state, reason=reason)
            if state == "completed":
                if verdict == "CONFIRMED_VULNERABLE":
                    raise ValueError("Confirmation requires verified project evidence outside the XML journal")
                if verdict not in VERDICTS or not approved_text("limitations", limitations).strip():
                    raise ValueError("A supported verdict and limitations are required")
                event.update(verdict=verdict, limitations=limitations)
            elif verdict is not None or limitations is not None:
                raise ValueError("Verdicts require a completed checkpoint")
            key = None
            if result is not None:
                event["attachment"] = attachment(result, scope, post)
                fields = event["attachment"]["result"]
                key = json.dumps([fields["run_id"], fields["case_id"], post])
            payload = json.dumps(event, sort_keys=True)
            prior = db.execute("SELECT post, payload FROM lab_events WHERE request=?", (request,)).fetchone()
            if prior and prior != (post, payload):
                raise ValueError("Request ID already used")
            if not prior:
                if closed:
                    raise ValueError("Review closed. Start a new journal for fresh evidence.")
                last = db.execute("SELECT payload FROM lab_events WHERE post=? ORDER BY rowid DESC LIMIT 1",
                                  (post,)).fetchone()
                current = json.loads(last[0])["state"] if last else "pending"
                if current in ("skipped", "cancelled", "completed") or (state == "pending" and current != "paused"):
                    raise ValueError("Invalid checkpoint transition")
                recorded = datetime.now(timezone.utc).isoformat()
                db.execute("INSERT INTO lab_events VALUES (?,?,?,?,?)", (request, post, payload, recorded, key))
        closure = {}
        for req, index, payload, recorded in db.execute(
                "SELECT request, post, payload, recorded FROM lab_events ORDER BY rowid"):
            event = json.loads(payload)
            if index == 0:
                closure["closure"] = dict(event, request=req, recorded=recorded)
                continue
            rows[index]["history"].append(dict(event, request=req, recorded=recorded))
            rows[index]["state"] = event["state"]
    return {**session, **closure, "posts": list(rows.values()), "scope": {k: v for k, v in scope.items() if k != "account"}}


STATES = ("paused", "pending", "skipped", "cancelled", "attached", "completed", "closed")


def queue(sessions):
    """Derive work from verified positions, independently of the review rule."""
    theme_report._index(sessions)
    queues = []
    for session in sessions:
        rows = session["posts"]
        counts = {state: 0 for state in STATES if state != "closed"}
        for row in rows:
            counts[row["state"]] += 1
        ready = [row for row in rows if row["state"] in ("pending", "attached")]
        paused = [row["post"] for row in rows if row["state"] == "paused"]
        started = [row for row in ready if row["history"]]
        next_post = None
        if "closure" in session:
            status = "closed"
        elif ready:
            status = "active"
            current = max(started, key=lambda row: row["history"][-1]["recorded"]) if started else ready[0]
            next_post = current["post"]
        else:
            status = "paused" if paused else "finished"
        new_evidence = any("attachment" in event for row in rows for event in row["history"])
        queues.append({
            **session, "status": status, "counts": counts, "next_post": next_post,
            "paused_posts": paused, "outstanding": len(ready) + len(paused),
            "fresh_review": ("Use --start with a new journal and the relevant evidence pair. "
                             "The previous journal stays separate.") if new_evidence else None,
        })
    return {"format": "theme-queue-v1", "sessions": queues}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", nargs=2, action="append", required=True, type=Path, metavar=("XML", "ARCHIVE"))
    parser.add_argument("--journal", type=Path)
    parser.add_argument("--start", action="store_true")
    parser.add_argument("--context", nargs=5, metavar=("PROJECT", "BUILD", "ROLE", "ENV", "REVIEWER"))
    parser.add_argument("--post", type=int)
    parser.add_argument("--state", choices=STATES)
    parser.add_argument("--reason")
    parser.add_argument("--request")
    parser.add_argument("--result", type=Path)
    parser.add_argument("--verdict", choices=[v for v in VERDICTS if v != "CONFIRMED_VULNERABLE"])
    parser.add_argument("--limitations")
    parser.add_argument("--queue", action="store_true", help="Read pending and paused work without changing it")
    parser.add_argument("--report", choices=("markdown", "json"))
    parser.add_argument("--compare", type=Path, help="Compare with an earlier JSON review")
    args = parser.parse_args()
    try:
        sessions = preview(args.pair)
        changes = {k: getattr(args, k) for k in ("post", "state", "reason", "request", "result", "verdict", "limitations")}
        editing = any(value is not None for value in changes.values())
        if args.queue and (args.report or args.start or editing):
            parser.error("Read the queue separately from reports or edits")
        if args.compare and not args.report:
            parser.error("Comparison requires --report")
        if args.report and (editing or args.start):
            parser.error("Reports are read-only. Record changes separately.")
        if args.journal:
            if len(sessions) != 1 or not args.context or (args.start and editing):
                parser.error("Use one pair and --context. Start separately from checkpoint changes.")
            scope = context(sessions[0], *args.context)
            if args.start:
                start(args.journal, scope)
            sessions = [journal(args.journal, scope, sessions[0], **changes)]
        elif args.context or args.start or editing:
            parser.error("Use --journal for checkpoints")
        if args.queue:
            output = queue(sessions)
        elif args.report:
            output = theme_report.report(sessions, args.compare)
        else:
            output = {"sessions": sessions}
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(theme_report.markdown(output) if args.report == "markdown" else json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
