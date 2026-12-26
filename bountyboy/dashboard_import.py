"""Local dashboard writes and short-lived sanitized import previews."""

import json
import secrets
import sqlite3
import time
from threading import Lock
from urllib.parse import unquote

from .dashboard_archive import export
from .dashboard_mapping import update
from .dashboard_reviews import submit
from .privacy import approved_text
from .sessions import ImportLimits, preview_stream, save_preview, start_session


class Upload:
    """Bound reads to this HTTP request, including truncated uploads."""

    def __init__(self, stream, size):
        self.stream = stream
        self.remaining = size

    def read(self, size):
        chunk = self.stream.read(min(size, self.remaining))
        if not chunk and self.remaining:
            raise ValueError("Incomplete upload")
        self.remaining -= len(chunk)
        return chunk


class Previews:
    def __init__(self):
        self.entries = {}
        self.lock = Lock()

    def expire(self):
        now = time.monotonic()
        for key, (deadline, _, _) in list(self.entries.items()):
            if deadline <= now:
                del self.entries[key]

    def add(self, preview, scope):
        with self.lock:
            self.expire()
            if len(self.entries) >= 8:
                raise ValueError("Too many previews")
            key = secrets.token_urlsafe(32)
            self.entries[key] = (time.monotonic() + 300, preview, scope)
            return key

    def finish(self, store, key, project, session, save):
        with self.lock:
            self.expire()
            _, preview, scope = self.entries[key]
            if (preview.project, preview.session_id) != (project, session):
                raise KeyError
            result = save_preview(store, preview, expected_scope=scope) if save else None
            del self.entries[key]
            return result


def lines(value):
    if not isinstance(value, str):
        raise ValueError
    return [line.strip() for line in value.splitlines() if line.strip()]


def routes(value):
    mapping = {}
    for line in lines(value):
        path, sep, label = line.partition("=")
        if not sep or not path.startswith("/") or path in mapping or "?" in path or "#" in path:
            raise ValueError
        mapping[approved_text("route", path)] = label
    return mapping


def preview_data(preview, reference):
    return {"reference": reference, "accepted": preview.accepted, "excluded": preview.excluded,
            "unreadable": preview.unreadable,
            "records": [{"position": r.position, "origin": r.origin, "method": r.method,
                         "route": r.route, "status": r.status} for r in preview.records],
            "issues": [{"position": i.position, "reason": i.reason} for i in preview.issues]}


def dispatch(handler):
    store = handler.server.store
    cache = handler.server.previews
    path = handler.path
    headers = handler.headers
    if headers.get("Transfer-Encoding") or len(headers.get_all("Content-Length", [])) != 1:
        raise ValueError
    size = int(headers["Content-Length"])
    if size <= 0 or size > (ImportLimits().max_bytes if path == "/preview" else 65536):
        raise ValueError
    stream = Upload(handler.rfile, size)
    if path == "/preview":
        if headers.get("Content-Type") != "application/xml":
            raise ValueError
        project = headers["X-Project"]
        session = headers["X-Session"]
        labels = routes(unquote(headers.get("X-Routes", ""), errors="strict"))
        preview, scope = preview_stream(store, project, session, stream, labels, include_scope=True)
        return preview_data(preview, cache.add(preview, scope) if preview.accepted else None)
    if headers.get("Content-Type") != "application/json":
        raise ValueError
    data = json.loads(stream.read(size))
    if not isinstance(data, dict):
        raise ValueError
    project = data["project"]
    if not isinstance(project, str):
        raise ValueError
    if path == "/create":
        store.create(project, lines(data["origins"]))
        return {"project": project}
    session = data["session"]
    if not isinstance(session, str):
        raise ValueError
    if path == "/session":
        start_session(store, project, session, data["role"], lines(data["actions"]), lines(data["skipped"]))
        return {"session": session}
    if path in ("/save", "/cancel"):
        if not isinstance(data["reference"], str):
            raise ValueError
        number = cache.finish(store, data["reference"], project, session, path == "/save")
        return {"import_id": number}
    if path == "/export":
        return export(store, project, session, data)
    if path in ("/run", "/note", "/confirm"):
        return submit(store, project, session, path, data)
    return update(store, project, session, path, data)


def post(handler):
    handler.connection.settimeout(30)
    try:
        result = dispatch(handler)
    except KeyError:
        handler.send_content(409, "Preview expired or selection changed. Preview the file again.", "text/plain")
    except FileExistsError:
        handler.send_content(409, "Name already in use. Preview again and choose whether to replace it.", "text/plain")
    except sqlite3.IntegrityError:
        handler.send_content(409, "Duplicate name or conflicting record. Check the selection.", "text/plain")
    except (ValueError, TypeError, OSError, sqlite3.Error, OverflowError, RecursionError):
        handler.send_content(400, "Request rejected. Check the inputs, project scope and XML limits.", "text/plain")
    else:
        handler.send_content(200, json.dumps(result), "application/json")
