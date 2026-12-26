"""Import sanitized regression results and preserve reviewer decisions."""

import json
from hashlib import sha256
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from .knowledge import _insert_evidence, check_version, ensure_schema, log_event
from .privacy import approved_text
from .storage import validate_name


@dataclass(frozen=True)
class RegressionRun:
    run_id: str
    case_id: str
    origin: str
    build: str
    environment: str
    role: str
    executed_at: datetime
    output_ref: str
    app_version: str
    outcome: str
    summary: str


def require_cases(store, project, session_id, import_id, position, case_ids):
    """Declare the required checks for a bound capture. Linked captures share the union."""
    if isinstance(case_ids, str):
        raise ValueError("Expected a collection of case IDs")
    cases = sorted({validate_name(case, "case ID") for case in case_ids})
    if not cases:
        raise ValueError("At least one required case is needed")
    with store.open(project) as db:
        ensure_schema(db)
        if not db.execute("""SELECT 1 FROM action_versions JOIN imports ON imports.id=import_id
                             WHERE session_id=? AND import_id=? AND position=?""",
                          (session_id, import_id, position)).fetchone():
            raise ValueError("Expected a bound capture in this session")
        recorded = datetime.now(timezone.utc).isoformat(timespec="microseconds")
        db.executemany("INSERT OR IGNORE INTO required_cases VALUES (?, ?, ?, ?)",
                       [(import_id, position, case, recorded) for case in cases])


def _output_path(store, project, ref):
    name = validate_name(ref, "output reference")
    path = store._directory(project) / "evidence" / (name + ".json")
    if path.is_symlink() or path.is_junction():
        raise ValueError("Linked test output is forbidden")
    return path


def _output_bytes(project, session_id, import_id, position, run):
    fields = asdict(run)
    fields["executed_at"] = run.executed_at.astimezone(timezone.utc).isoformat()
    data = dict(project=project, session_id=session_id, import_id=import_id,
                position=position, result=fields)
    payload = json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")
    if len(payload) > 65536:
        raise ValueError("Test output exceeds 64 KiB")
    return payload


def write_suite_output(store, project, session_id, import_id, position, run):
    """Local suite producer helper. Write a sanitized result once, without overwriting."""
    _validate_run(run)
    payload = _output_bytes(project, session_id, import_id, position, run)
    with store.open(project) as db:
        if not db.execute("""SELECT 1 FROM records JOIN imports ON imports.id=records.import_id
                             WHERE session_id=? AND import_id=? AND position=?""",
                          (session_id, import_id, position)).fetchone():
            raise ValueError("Unknown session capture")
        path = _output_path(store, project, run.output_ref)
        expected = sha256(payload).hexdigest()
        if path.exists():
            if output_digest(store, project, run.output_ref) != expected:
                raise ValueError("Output reference already used for different evidence")
            return path
        output = path.open("xb")
        try:
            with output:
                output.write(payload)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
    return path


def output_digest(store, project, ref):
    path = _output_path(store, project, ref)
    try:
        with path.open("rb") as stream:
            payload = stream.read(65537)
    except OSError:
        return None
    return sha256(payload).hexdigest() if len(payload) <= 65536 else None


def set_context(store, project, session_id, *, build, environment):
    """Pin the expected build and environment. The session supplies the role."""
    check_version(build)
    validate_name(environment, "environment")
    with store.open(project) as db:
        ensure_schema(db)
        if not db.execute("SELECT 1 FROM session_log WHERE session_id=?", (session_id,)).fetchone():
            raise ValueError("Unknown session")
        current = db.execute("SELECT build, environment FROM regression_context WHERE session_id=?",
                             (session_id,)).fetchone()
        if current and current != (build, environment):
            raise ValueError("Use a new session for a different build or environment")
        if not current:
            db.execute("INSERT INTO regression_context VALUES (?, ?, ?)", (session_id, build, environment))
            log_event(db, session_id, "context")


def _validate_run(run):
    for field in ("run_id", "case_id", "environment", "output_ref"):
        validate_name(getattr(run, field), field)
    check_version(run.app_version)
    check_version(run.build)
    approved_text("role", run.role)
    approved_text("evidence summary", run.summary)
    if not run.summary.strip() or not run.role.strip() or run.origin not in ("local_demo", "local_suite", "synthetic"):
        raise ValueError("Expected a role and supported evidence origin")
    if run.outcome not in ("pass", "fail"):
        raise ValueError("Expected a pass/fail outcome")
    if not isinstance(run.executed_at, datetime) or run.executed_at.utcoffset() is None:
        raise ValueError("Execution time must include a time zone")


def import_run(store, project, session_id, import_id, position, run: RegressionRun, *, require_current=False):
    """Import one case. Identical retries return the original evidence ID."""
    _validate_run(run)
    executed = run.executed_at.astimezone(timezone.utc).isoformat()
    metadata = (run.origin, run.build, run.environment, run.role, executed, run.output_ref)
    with store.open(project) as db:
        ensure_schema(db)
        if not db.execute("SELECT 1 FROM regression_context WHERE session_id=?", (session_id,)).fetchone():
            raise ValueError("Set the session regression context first")
        if not db.execute("SELECT 1 FROM action_versions WHERE import_id=? AND position=?",
                          (import_id, position)).fetchone():
            raise ValueError("Bind the action first")
        if require_current:
            current = db.execute(
                """SELECT v.app_version, c.build, c.environment, s.role
                   FROM action_versions v JOIN action_links l USING (import_id, position)
                   JOIN regression_context c ON c.session_id=l.session_id
                   JOIN session_log s ON s.session_id=l.session_id
                   WHERE l.session_id=? AND v.import_id=? AND v.position=?""",
                (session_id, import_id, position)).fetchone()
            if current != (run.app_version, run.build, run.environment, run.role):
                raise ValueError("Output does not match the mapped capture and context")
        previous = db.execute(
            """SELECT r.evidence_id, r.origin, r.build, r.environment, r.role, r.executed_at,
                      r.output_ref, e.import_id, e.position, c.app_version, c.outcome, e.summary
               FROM regression_runs r JOIN control_evidence e ON e.id=r.evidence_id
               JOIN csrf_evidence c ON c.evidence_id=r.evidence_id
               WHERE r.session_id=? AND run_id=? AND case_id=?""",
            (session_id, run.run_id, run.case_id)).fetchone()
        if previous:
            if previous[1:] != (*metadata, import_id, position, run.app_version, run.outcome, run.summary):
                raise ValueError("Run and case IDs already used for different evidence")
        digest = None
        if run.origin != "synthetic":
            expected = sha256(_output_bytes(project, session_id, import_id, position, run)).hexdigest()
            digest = output_digest(store, project, run.output_ref)
            if digest != expected:
                raise ValueError("Missing or mismatched sanitized test output")
        if previous:
            if digest is not None:
                db.execute("UPDATE regression_runs SET output_digest=? WHERE evidence_id=? AND output_digest IS NULL",
                           (digest, previous[0]))
            return previous[0]
        eid = _insert_evidence(db, session_id, import_id, position, "csrf", run.output_ref, run.summary)
        db.execute("INSERT INTO csrf_evidence VALUES (?, ?, 'test', ?)", (eid, run.app_version, run.outcome))
        db.execute("INSERT INTO regression_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (eid, session_id, run.run_id, run.case_id, *metadata, digest))
        return eid


def supersede_run(store, project, session_id, replaced_id, replacement_id, *, reviewer, rationale):
    """Resolve a conflict between active results for the same case and action."""
    approved_text("reviewer", reviewer)
    approved_text("rationale", rationale)
    if not reviewer.strip() or not rationale.strip():
        raise ValueError("Reviewer and rationale are required")
    with store.open(project) as db:
        ensure_schema(db)
        rows = db.execute(
            """SELECT r.evidence_id, c.outcome, r.case_id, r.build, r.environment, r.role,
                      c.app_version, l.step, e.import_id, e.position
               FROM regression_runs r JOIN csrf_evidence c ON c.evidence_id=r.evidence_id
               JOIN control_evidence e ON e.id=r.evidence_id
               LEFT JOIN action_links l USING (import_id, position)
               LEFT JOIN supersessions s ON s.replaced_id=r.evidence_id
               WHERE r.session_id=? AND r.evidence_id IN (?, ?) AND s.replaced_id IS NULL
                     AND r.origin IN ('local_demo', 'local_suite')""",
            (session_id, replaced_id, replacement_id)).fetchall()
        if len(rows) != 2:
            raise ValueError("Expected two active suite results in this session")
        first, second = rows
        same_action = first[7] == second[7] if first[7] is not None else first[7:] == second[7:]
        if not same_action or first[2:7] != second[2:7] or first[1] == second[1]:
            raise ValueError("Expected conflicting results for the same action, case and context")
        timestamp = datetime.now(timezone.utc).isoformat()
        db.execute("INSERT INTO supersessions VALUES (?, ?, ?, ?, ?)",
                   (replaced_id, replacement_id, reviewer, timestamp, rationale))
        return timestamp


def read_output(store, project, session, reference):
    name = validate_name(reference, "output reference")
    path = _output_path(store, project, name)
    with path.open("rb") as stream:
        data = stream.read(65537)
    if len(data) > 65536:
        raise ValueError("Test output exceeds 64 KiB")
    try:
        payload = json.loads(data)
        fields = payload["result"]
        fields["executed_at"] = datetime.fromisoformat(fields["executed_at"])
        run = RegressionRun(**fields)
        source = payload["import_id"], payload["position"]
        if any(type(n) is not int or n < 1 for n in source):
            raise ValueError
    except (TypeError, KeyError, ValueError, UnicodeError):
        raise ValueError("Invalid regression output") from None
    if (payload["project"], payload["session_id"], run.output_ref) != (project, session, name):
        raise ValueError("Regression output belongs to another project, session or reference")
    _validate_run(run)
    if data != _output_bytes(project, session, *source, run):
        raise ValueError("Invalid sanitized suite output")
    return source, run


def import_output(store, project, session, reference, *, expected_source=None):
    source, run = read_output(store, project, session, reference)
    if expected_source is not None and (source != expected_source or run.origin not in ("local_demo", "local_suite")):
        raise ValueError("Expected a local suite output for this capture")
    return import_run(store, project, session, *source, run, require_current=expected_source is not None)
