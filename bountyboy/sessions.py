"""Manual session logs and offline Burp XML previews."""

import re
from hashlib import sha256
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from io import BytesIO
from xml.parsers import expat
from concurrent.futures import CancelledError

from .storage import normalize_origin, validate_name
from .privacy import approved_text


SCHEMA = (
    """CREATE TABLE session_log (
        session_id TEXT PRIMARY KEY REFERENCES sessions(name),
        started_at TEXT NOT NULL, role TEXT NOT NULL
    )""",
    """CREATE TABLE steps (
        session_id TEXT REFERENCES session_log(session_id),
        position INTEGER, note TEXT NOT NULL, skipped INTEGER NOT NULL,
        PRIMARY KEY(session_id, position)
    )""",
    """CREATE TABLE imports (
        id INTEGER PRIMARY KEY, session_id TEXT REFERENCES session_log(session_id),
        excluded INTEGER, unreadable INTEGER
    )""",
    """CREATE TABLE records (
        import_id INTEGER REFERENCES imports(id), position INTEGER,
        origin TEXT, method TEXT, route TEXT, status INTEGER,
        PRIMARY KEY(import_id, position)
    )""",
)

METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}


def start_session(store, project, session_id, role, actions=(), skipped=()):
    """Use sanitized manual notes only. Never paste raw traffic here."""
    validate_name(session_id, "session ID")
    approved_text("role", role)
    if not role.strip():
        raise ValueError("Role is required")
    steps = [(approved_text("action note", note), 0) for note in actions]
    steps.extend((approved_text("skipped step", note), 1) for note in skipped)
    with store.open(project) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] == 1:
            for statement in SCHEMA:
                db.execute(statement)
            db.execute("PRAGMA user_version = 2")
        db.execute("INSERT INTO sessions VALUES (?)", (session_id,))
        db.execute("INSERT INTO session_log VALUES (?, ?, ?)",
                   (session_id, datetime.now(timezone.utc).isoformat(), role))
        db.executemany("INSERT INTO steps VALUES (?, ?, ?, ?)",
                       [(session_id, i, note, flag) for i, (note, flag) in enumerate(steps)])


def read_session(store, project, session_id):
    with store.open(project) as db:
        row = db.execute("SELECT started_at, role FROM session_log WHERE session_id=?",
                         (session_id,)).fetchone()
        if row is None:
            raise ValueError("Unknown session")
        steps = db.execute("SELECT note, skipped FROM steps WHERE session_id=? ORDER BY position",
                           (session_id,)).fetchall()
        return {"id": session_id, "started_at": row[0], "role": row[1],
                "actions": [note for note, flag in steps if not flag],
                "skipped": [note for note, flag in steps if flag]}


@dataclass(frozen=True)
class Record:
    position: int
    origin: str
    method: str
    route: str
    status: int | None


@dataclass(frozen=True)
class ImportLimits:
    max_bytes: int = 64 * 1024 * 1024
    max_records: int = 20_000

    def __post_init__(self):
        if any(type(n) is not int or n < 1 for n in (self.max_bytes, self.max_records)):
            raise ValueError("Import limits must be positive integers")


@dataclass(frozen=True, slots=True)
class ImportIssue:
    position: int
    reason: str


@dataclass(frozen=True)
class Preview:
    project: str
    session_id: str
    records: tuple[Record, ...]
    excluded: int
    unreadable: int
    source_digest: str
    issues: tuple[ImportIssue, ...] = ()

    @property
    def accepted(self):
        return len(self.records)

    @property
    def total(self):
        return self.accepted + self.excluded + self.unreadable


def _invalid_xml(*args):
    raise ValueError("Invalid Burp XML export")


class _BurpReader:
    def __init__(self, allowed, routes, limits):
        self.allowed = allowed
        self.routes = routes
        self.limits = limits
        self.records = []
        self.issues = []
        self.depth = self.position = 0
        self.field = None

    def start(self, name, attrs):
        self.depth += 1
        if self.depth == 1 and name != "items" or self.depth == 2 and name != "item":
            _invalid_xml()
        if self.depth == 2:
            self.position += 1
            if self.position > self.limits.max_records:
                raise ValueError("Burp XML record limit exceeded")
            self.fields = {}
            self.has_response = False
            self.malformed = False
        elif self.depth == 3:
            self.field = name
            if name in ("url", "method", "status", "response"):
                if name in self.fields:
                    self.malformed = True
                self.fields[name] = ""
        elif self.depth > 3 and self.field in self.fields:
            self.malformed = True

    def text(self, value):
        if self.depth != 3:
            return
        if self.field == "response":
            self.has_response |= bool(value.strip())
        elif self.field in self.fields:
            if len(self.fields[self.field]) + len(value) > 8192:
                self.malformed = True
            elif not self.malformed:
                self.fields[self.field] += value

    def end(self, name):
        if self.depth == 2:
            self.finish_item()
        self.depth -= 1

    def finish_item(self):
        if self.malformed:
            return self.issues.append(ImportIssue(self.position, "invalid_metadata"))
        try:
            url = urlsplit(self.fields.get("url", ""))
            origin = normalize_origin(f"{url.scheme}://{url.netloc}")
        except ValueError:
            return self.issues.append(ImportIssue(self.position, "invalid_url"))
        if origin not in self.allowed:
            return self.issues.append(ImportIssue(self.position, "outside_scope"))
        method = self.fields.get("method", "")
        if method not in METHODS:
            return self.issues.append(ImportIssue(self.position, "unsupported_method"))
        status = None
        if self.has_response:
            code = self.fields.get("status", "")
            if not re.fullmatch("[1-5][0-9]{2}", code):
                return self.issues.append(ImportIssue(self.position, "invalid_status"))
            status = int(code)
        route = self.routes.get(url.path or "/", "unlabeled")
        self.records.append(Record(self.position, origin, method, route, status))


def _read_burp(stream, allowed, routes, limits, cancelled):
    reader = _BurpReader(allowed, routes, limits)
    parser = expat.ParserCreate(encoding="UTF-8")
    parser.StartElementHandler = reader.start
    parser.EndElementHandler = reader.end
    parser.CharacterDataHandler = reader.text
    # Burp uses an internal DTD. Allow element definitions only, never entities.
    parser.EntityDeclHandler = parser.ExternalEntityRefHandler = _invalid_xml
    def check_doctype(name, system_id, public_id, internal):
        if system_id or public_id or name != "items":
            _invalid_xml()
    parser.StartDoctypeDeclHandler = check_doctype
    digest = sha256()
    size = 0
    try:
        while True:
            if cancelled and cancelled():
                raise CancelledError("Burp import cancelled")
            chunk = stream.read(min(65536, limits.max_bytes - size + 1))
            size += len(chunk)
            if size > limits.max_bytes:
                raise ValueError("Burp XML byte limit exceeded")
            digest.update(chunk)
            parser.Parse(chunk, not chunk)
            if not chunk:
                break
    except expat.ExpatError:
        raise ValueError("Invalid Burp XML export") from None
    excluded = sum(issue.reason == "outside_scope" for issue in reader.issues)
    return (tuple(reader.records), excluded, len(reader.issues) - excluded,
            digest.hexdigest(), tuple(reader.issues))


def parse_burp_xml(data, allowed, routes):
    return _read_burp(BytesIO(data), allowed, routes, ImportLimits(), None)[:3]


def preview_burp(store, project, session_id, source, routes=None, *,
                 limits=ImportLimits(), cancelled=None):
    source = Path(source).resolve()
    if source.is_relative_to(store.root):
        raise ValueError("Keep exports outside the project storage directory")
    with source.open("rb") as stream:
        return preview_stream(store, project, session_id, stream, routes, limits=limits, cancelled=cancelled)


def preview_stream(store, project, session_id, stream, routes=None, *, limits=ImportLimits(), cancelled=None, include_scope=False):
    """Parse a bounded stream without writing raw traffic or modifying project data."""
    validate_name(session_id, "session ID")
    routes = dict(routes or {})
    for label in routes.values():
        validate_name(label, "route label")
    with store.open(project, readonly=True) as db:
        if not db.execute("SELECT 1 FROM session_log WHERE session_id=?", (session_id,)).fetchone():
            raise ValueError("Unknown session")
        allowed = {row[0] for row in db.execute("SELECT origin FROM origins")}

    preview = Preview(project, session_id, *_read_burp(stream, allowed, routes, limits, cancelled))
    return (preview, frozenset(allowed)) if include_scope else preview


def save_preview(store, preview, *, expected_scope=None):
    from .knowledge import ensure_schema, log_event

    reasons = {"invalid_metadata", "invalid_url", "outside_scope", "unsupported_method", "invalid_status"}
    positions = [record.position for record in preview.records] + [issue.position for issue in preview.issues]
    if (any(issue.reason not in reasons for issue in preview.issues)
            or sum(i.reason == "outside_scope" for i in preview.issues) != preview.excluded
            or len(preview.issues) - preview.excluded != preview.unreadable
            or sorted(positions) != list(range(1, len(positions) + 1))):
        raise ValueError("Invalid import diagnostics or source positions")
    for record in preview.records:
        validate_name(record.route, "route label")
        if record.method not in METHODS:
            raise ValueError("Invalid record method")
        if record.status is not None and (type(record.status) is not int or not 100 <= record.status <= 599):
            raise ValueError("Invalid response status")
    if not re.fullmatch("[0-9a-f]{64}", preview.source_digest):
        raise ValueError("Invalid source digest")
    with store.open(preview.project) as db:
        ensure_schema(db)
        if not db.execute("SELECT 1 FROM session_log WHERE session_id=?",
                          (preview.session_id,)).fetchone():
            raise ValueError("Unknown session")
        allowed = {row[0] for row in db.execute("SELECT origin FROM origins")}
        if expected_scope is not None and allowed != expected_scope:
            raise ValueError("Project scope changed. Preview the file again.")
        if any(record.origin not in allowed for record in preview.records):
            raise ValueError("Origin outside project scope")
        existing = db.execute(
            """SELECT import_id, excluded, unreadable FROM sources
               JOIN imports ON imports.id = sources.import_id
               WHERE session_id=? AND digest=?""",
            (preview.session_id, preview.source_digest)).fetchone()
        if existing:
            import_id, excluded, unreadable = existing
            saved = db.execute(
                """SELECT position, origin, method, route, status FROM records
                   WHERE import_id=? ORDER BY position""", (import_id,))
            if ((excluded, unreadable) != (preview.excluded, preview.unreadable)
                    or tuple(Record(*row) for row in saved) != preview.records):
                raise ValueError("This file was already imported with different results")
            issues = db.execute("SELECT position, reason FROM import_issues WHERE import_id=? ORDER BY position",
                                (import_id,)).fetchall()
            if issues and tuple(ImportIssue(*row) for row in issues) != preview.issues:
                raise ValueError("This file was already imported with different diagnostics")
            if not issues:
                db.executemany("INSERT INTO import_issues VALUES (?, ?, ?)",
                               [(import_id, i.position, i.reason) for i in preview.issues])
            return import_id
        cursor = db.execute("INSERT INTO imports(session_id, excluded, unreadable) VALUES (?, ?, ?)",
                            (preview.session_id, preview.excluded, preview.unreadable))
        db.execute("INSERT INTO sources VALUES (?, ?)", (cursor.lastrowid, preview.source_digest))
        db.executemany("INSERT INTO import_issues VALUES (?, ?, ?)",
                       [(cursor.lastrowid, i.position, i.reason) for i in preview.issues])
        log_event(db, preview.session_id, "import", cursor.lastrowid)
        db.executemany("INSERT INTO records VALUES (?, ?, ?, ?, ?, ?)",
                       [(cursor.lastrowid, r.position, r.origin, r.method, r.route, r.status)
                        for r in preview.records])
        return cursor.lastrowid
