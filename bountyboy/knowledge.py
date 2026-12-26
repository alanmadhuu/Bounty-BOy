"""Session inventory and append-only history of sanitized control evidence."""

import sqlite3
import re
from collections import defaultdict
from contextlib import closing, contextmanager
from datetime import datetime, timezone

from .storage import validate_name
from .privacy import approved_text


def check_version(value):
    approved_text("application version", value)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}", value):
        raise ValueError("Expected an application version")


def ensure_schema(db):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == 8:
        return
    if version == 7:
        ensure_history_tables(db)
        db.execute("PRAGMA user_version = 8")
        return
    if version not in (2, 3, 4, 5, 6):
        raise ValueError("Expected a project with a session log")
    if version == 2:
        db.execute("""CREATE TABLE sources (
            import_id INTEGER PRIMARY KEY REFERENCES imports(id), digest TEXT
        )""")
        # Older imports have source positions but no original file digest.
        db.execute("INSERT INTO sources SELECT id, NULL FROM imports")
        db.execute("""CREATE TABLE control_evidence (
            id INTEGER PRIMARY KEY, import_id INTEGER NOT NULL, position INTEGER NOT NULL,
            recorded_at TEXT NOT NULL, control TEXT NOT NULL, source_label TEXT NOT NULL,
            summary TEXT NOT NULL,
            FOREIGN KEY(import_id, position) REFERENCES records(import_id, position)
        )""")
    if version < 4:
        db.execute("""CREATE TABLE action_versions (
        import_id INTEGER NOT NULL, position INTEGER NOT NULL, app_version TEXT NOT NULL,
        PRIMARY KEY(import_id, position),
        FOREIGN KEY(import_id, position) REFERENCES records(import_id, position)
    )""")
        db.execute("""CREATE TABLE csrf_evidence (
        evidence_id INTEGER PRIMARY KEY REFERENCES control_evidence(id),
        app_version TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('documentation', 'test')),
        outcome TEXT,
        CHECK((kind='documentation' AND outcome IS NULL) OR
              (kind='test' AND outcome IS NOT NULL AND outcome IN ('pass', 'fail')))
    )""")
    if version < 5:
        db.execute("""CREATE TABLE action_reviews (
        session_id TEXT NOT NULL, step INTEGER NOT NULL,
        applicable INTEGER NOT NULL CHECK(applicable IN (0, 1)),
        PRIMARY KEY(session_id, step),
        FOREIGN KEY(session_id, step) REFERENCES steps(session_id, position)
    )""")
        db.execute("""CREATE TABLE action_links (
        session_id TEXT NOT NULL, step INTEGER NOT NULL,
        import_id INTEGER NOT NULL, position INTEGER NOT NULL,
        PRIMARY KEY(import_id, position),
        FOREIGN KEY(session_id, step) REFERENCES action_reviews(session_id, step),
        FOREIGN KEY(import_id, position) REFERENCES records(import_id, position)
    )""")
    if version < 6:
        db.execute("""CREATE TABLE regression_context (
        session_id TEXT PRIMARY KEY REFERENCES session_log(session_id),
        build TEXT NOT NULL, environment TEXT NOT NULL
    )""")
        db.execute("""CREATE TABLE regression_runs (
        evidence_id INTEGER PRIMARY KEY REFERENCES csrf_evidence(evidence_id),
        session_id TEXT NOT NULL REFERENCES session_log(session_id),
        run_id TEXT NOT NULL, case_id TEXT NOT NULL, origin TEXT NOT NULL,
        build TEXT NOT NULL, environment TEXT NOT NULL, role TEXT NOT NULL,
        executed_at TEXT NOT NULL, output_ref TEXT NOT NULL,
        UNIQUE(session_id, run_id, case_id)
    )""")
        db.execute("""CREATE TABLE supersessions (
        replaced_id INTEGER PRIMARY KEY REFERENCES regression_runs(evidence_id),
        replacement_id INTEGER NOT NULL REFERENCES regression_runs(evidence_id),
        reviewer TEXT NOT NULL, recorded_at TEXT NOT NULL, rationale TEXT NOT NULL,
        CHECK(replaced_id != replacement_id)
    )""")
    db.execute("""CREATE TABLE import_issues (
        import_id INTEGER NOT NULL REFERENCES imports(id), position INTEGER NOT NULL,
        reason TEXT NOT NULL, PRIMARY KEY(import_id, position)
    )""")
    db.execute("""CREATE TABLE required_cases (
        import_id INTEGER NOT NULL, position INTEGER NOT NULL, case_id TEXT NOT NULL,
        recorded_at TEXT NOT NULL, PRIMARY KEY(import_id, position, case_id),
        FOREIGN KEY(import_id, position) REFERENCES records(import_id, position)
    )""")
    db.execute("ALTER TABLE regression_runs ADD COLUMN output_digest TEXT")
    db.execute("""CREATE TABLE review_events (
        id INTEGER PRIMARY KEY, session_id TEXT NOT NULL REFERENCES session_log(session_id),
        recorded_at TEXT NOT NULL, kind TEXT NOT NULL, import_id INTEGER, position INTEGER,
        value TEXT
    )""")
    db.execute("CREATE INDEX events_by_session ON review_events(session_id, id)")
    # Pre-upgrade state has no reliable timestamps. Preserve it as a single baseline.
    baseline = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    db.execute("""INSERT INTO review_events(session_id, recorded_at, kind)
                  SELECT DISTINCT session_id, ?, 'baseline' FROM imports""", (baseline,))
    for kind, query in (
        ("import", "SELECT session_id, id, NULL, NULL FROM imports"),
        ("version", """SELECT session_id, import_id, position, app_version FROM action_versions
                       JOIN imports ON imports.id=import_id"""),
        ("applicable", "SELECT session_id, NULL, step, applicable FROM action_reviews"),
        ("link", "SELECT session_id, import_id, position, step FROM action_links"),
        ("context", "SELECT session_id, NULL, NULL, NULL FROM regression_context"),
    ):
        rows = db.execute(query).fetchall()
        db.executemany("INSERT INTO review_events(session_id, recorded_at, kind, import_id, position, value) "
                       "VALUES (?, ?, ?, ?, ?, ?)",
                       [(session, baseline, kind, source, pos, value) for session, source, pos, value in rows])
    ensure_history_tables(db)
    db.execute("PRAGMA user_version = 8")


def ensure_history_tables(db):
    """Archive tables are also usable in a fresh project with no live sessions."""
    db.execute("""CREATE TABLE IF NOT EXISTS review_snapshots (
        digest TEXT PRIMARY KEY, payload TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS review_runs (
        id TEXT PRIMARY KEY, session_id TEXT NOT NULL, created_at TEXT NOT NULL,
        snapshot_digest TEXT NOT NULL REFERENCES review_snapshots(digest),
        engine_version TEXT NOT NULL, payload TEXT NOT NULL, digest TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS review_notes (
        id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES review_runs(id),
        recorded_at TEXT NOT NULL, reviewer TEXT NOT NULL, note TEXT NOT NULL,
        disposition TEXT
    )""")


def log_event(db, session_id, kind, import_id=None, position=None, value=None):
    db.execute("""INSERT INTO review_events(session_id, recorded_at, kind, import_id, position, value)
                  VALUES (?, ?, ?, ?, ?, ?)""",
               (session_id, datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                kind, import_id, position, value))


def _insert_evidence(db, session_id, import_id, position, control, source_label, summary):
    validate_name(control, "control")
    validate_name(source_label, "source label")
    approved_text("evidence summary", summary)
    if not summary.strip():
        raise ValueError("Evidence summary is required")
    if not db.execute("SELECT 1 FROM imports WHERE id=? AND session_id=?",
                      (import_id, session_id)).fetchone():
        raise ValueError("Import does not belong to this session")
    return db.execute(
        """INSERT INTO control_evidence
           (import_id, position, recorded_at, control, source_label, summary)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (import_id, position, datetime.now(timezone.utc).isoformat(),
         control, source_label, summary)).lastrowid


def add_evidence(store, project, session_id, import_id, position, control, source_label, summary):
    """Append a sanitized manual summary to an observation in the selected session."""
    with store.open(project) as db:
        ensure_schema(db)
        return _insert_evidence(db, session_id, import_id, position, control, source_label, summary)


@contextmanager
def _inventory_connection(store, project, readonly):
    with store.open(project, readonly=readonly) as db:
        if not readonly:
            ensure_schema(db)
        elif db.execute("PRAGMA user_version").fetchone()[0] != 8:
            # Preview older projects without migrating the source database.
            with closing(sqlite3.connect(":memory:")) as copy:
                db.backup(copy)
                ensure_schema(copy)
                yield copy
            return
        yield db


def inventory(store, project, session_id, *, readonly=False):
    """Return a consistent snapshot with source references and manual coverage."""
    from .regression import output_digest

    with _inventory_connection(store, project, readonly) as db:
        db.row_factory = sqlite3.Row
        session = db.execute("SELECT * FROM session_log WHERE session_id=?",
                             (session_id,)).fetchone()
        if session is None:
            raise ValueError("Unknown session")
        steps = db.execute(
            """SELECT note, skipped, position+1 AS action_id, applicable FROM steps
               LEFT JOIN action_reviews ON action_reviews.session_id=steps.session_id AND step=position
               WHERE steps.session_id=? ORDER BY position""", (session_id,)).fetchall()
        imports = db.execute(
            """SELECT id, digest, excluded, unreadable FROM imports
               JOIN sources ON import_id=id WHERE session_id=? ORDER BY id""",
            (session_id,)).fetchall()
        issues = defaultdict(list)
        for row in db.execute("""SELECT import_id, position, reason FROM import_issues
                                 JOIN imports ON id=import_id WHERE session_id=? ORDER BY position""",
                              (session_id,)):
            issues[row["import_id"]].append({"position": row["position"], "reason": row["reason"]})
        cases = defaultdict(list)
        for row in db.execute("""SELECT import_id, position, case_id, recorded_at FROM required_cases
                                 JOIN imports ON id=import_id WHERE session_id=? ORDER BY case_id""",
                              (session_id,)):
            cases[row["import_id"], row["position"]].append(dict(row))
        events = db.execute("SELECT * FROM review_events WHERE session_id=? ORDER BY id",
                            (session_id,)).fetchall()
        context = db.execute("SELECT build, environment FROM regression_context WHERE session_id=?",
                             (session_id,)).fetchone()
        evidence = defaultdict(list)
        for item in db.execute(
            """SELECT control_evidence.*, csrf_evidence.app_version, kind, outcome,
                      regression_runs.run_id, case_id, regression_runs.origin AS evidence_origin,
                      build, environment, role, executed_at, output_ref, output_digest,
                      replacement_id, reviewer, supersessions.recorded_at AS superseded_at, rationale
               FROM control_evidence
               JOIN imports ON imports.id=control_evidence.import_id
               LEFT JOIN csrf_evidence ON csrf_evidence.evidence_id=control_evidence.id
               LEFT JOIN regression_runs ON regression_runs.evidence_id=control_evidence.id
               LEFT JOIN supersessions ON replaced_id=control_evidence.id
               WHERE imports.session_id=? ORDER BY control_evidence.id""", (session_id,)):
            entry = dict(item)
            if not entry["evidence_origin"]:
                entry["evidence_origin"] = "attestation"
            entry["output_verified"] = bool(entry["output_digest"] and
                output_digest(store, project, entry["output_ref"]) == entry["output_digest"])
            evidence[item["import_id"], item["position"]].append(entry)
        observations = []
        for row in db.execute(
            """SELECT records.*, action_versions.app_version, action_links.step+1 AS action_id
               FROM records
               JOIN imports ON imports.id=records.import_id
               LEFT JOIN action_versions USING (import_id, position)
               LEFT JOIN action_links USING (import_id, position)
               WHERE imports.session_id=? ORDER BY records.import_id, records.position""", (session_id,)):
            record = dict(row)
            record["required_cases"] = cases[row["import_id"], row["position"]]
            record["context"] = {**dict(context or {}), "role": session["role"]}
            record["incomplete"] = row["status"] is None
            record["fields"] = {
                "origin": "collected", "method": "collected",
                "route": "omitted" if row["route"] == "unlabeled" else "collected",
                "status": "omitted" if row["status"] is None else "collected",
                "credentials": "redacted", "cookies": "redacted",
                "query_values": "redacted", "raw_bodies": "redacted",
            }
            record["evidence"] = evidence[row["import_id"], row["position"]]
            observations.append(record)
        return {"project": project, "session": dict(session), "context": dict(context or {}),
                "captured_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
                "manual_actions": [dict(step) for step in steps if not step["skipped"]],
                "visited": [step["note"] for step in steps if not step["skipped"]],
                "unvisited": [step["note"] for step in steps if step["skipped"]],
                "imports": [dict(item, issues=issues[item["id"]],
                                 diagnostics_complete=len(issues[item["id"]]) == item["excluded"] + item["unreadable"])
                            for item in imports],
                "events": [dict(event) for event in events], "observations": observations}
