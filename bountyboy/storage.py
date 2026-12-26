"""Local project storage. Use ProjectStore.open as a transaction context."""

import os
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from .privacy import approved_text


def validate_name(name, field="name"):
    approved_text(field, name)
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name):
        raise ValueError("Use lowercase letters, digits, underscores and hyphens")
    if re.fullmatch(r"con|prn|aux|nul|com[0-9]|lpt[0-9]", name):
        raise ValueError("Reserved device name")
    return name


def normalize_origin(value):
    approved_text("origin", value)
    try:
        url = urlsplit(value)
        port_number = url.port
    except ValueError:
        raise ValueError("Invalid origin") from None
    if (url.scheme not in ("http", "https") or not url.hostname
            or url.username is not None or url.path not in ("", "/")
            or any(c.isspace() or c in "?#\\%" for c in value)
            or url.netloc.endswith(":") or port_number == 0):
        raise ValueError("Expected an HTTP(S) origin")
    host = url.hostname.encode("idna").decode("ascii")
    if ":" in host:
        host = f"[{host}]"
    elif not re.fullmatch(r"[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)*\.?", host):
        raise ValueError("Invalid origin hostname")
    default = 443 if url.scheme == "https" else 80
    port = f":{url.port}" if url.port and url.port != default else ""
    return f"{url.scheme}://{host}{port}"


class ProjectStore:
    def __init__(self, root="projects"):
        self.root = Path(root).resolve()

    def _directory(self, project_id):
        directory = self.root / validate_name(project_id, "project ID")
        for path in (directory, directory / "project.db", directory / "reports",
                     directory / "evidence"):
            if path.is_symlink() or path.is_junction():
                raise ValueError("Linked project paths are forbidden")
        return directory

    def create(self, project_id, origins):
        allowed = sorted({normalize_origin(origin) for origin in origins})
        if not allowed:
            raise ValueError("At least one origin is required")
        directory = self._directory(project_id)
        directory.mkdir(parents=True)
        (directory / "reports").mkdir()
        (directory / "evidence").mkdir()
        with closing(sqlite3.connect(directory / "project.db")) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE project (id TEXT PRIMARY KEY NOT NULL)")
            db.execute("INSERT INTO project VALUES (?)", (project_id,))
            db.execute("CREATE TABLE origins (origin TEXT PRIMARY KEY NOT NULL)")
            db.executemany("INSERT INTO origins VALUES (?)", [(o,) for o in allowed])
            db.execute("CREATE TABLE sessions (name TEXT PRIMARY KEY NOT NULL)")
            db.execute("PRAGMA user_version = 1")

    @contextmanager
    def open(self, project_id, *, readonly=False):
        path = self._directory(project_id) / "project.db"
        mode = "ro" if readonly else "rw"
        with closing(sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True)) as db, db:
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN" if readonly else "BEGIN IMMEDIATE")
            if db.execute("SELECT id FROM project").fetchall() != [(project_id,)]:
                raise ValueError("Project ID mismatch")
            yield db

    def migrate(self, project_id, version, statements):
        with self.open(project_id) as db:
            current = db.execute("PRAGMA user_version").fetchone()[0]
            if type(version) is not int or version != current + 1:
                raise ValueError("Expected next schema version")
            for statement in statements:
                db.execute(statement)
            db.execute(f"PRAGMA user_version = {version}")

    def export_report(self, project_id, name, content, *, extension="md"):
        if extension not in ("md", "json"):
            raise ValueError("Expected a Markdown or JSON report")
        content = approved_text("report content", content)
        filename = validate_name(name, "report name") + "." + extension
        with self.open(project_id):
            folder = self._directory(project_id) / "reports"
            target = folder / filename
            output = NamedTemporaryFile(dir=folder, delete=False)
            try:
                with output:
                    output.write(content.encode("utf-8"))
                os.replace(output.name, target)
            finally:
                Path(output.name).unlink(missing_ok=True)
            return target

    def report_targets(self, project_id, name, documents):
        folder = self._directory(project_id) / "reports"
        stem = validate_name(name, "report name")
        targets = []
        for ext in documents:
            if ext not in ("md", "json"):
                raise ValueError("Invalid report extension")
            target = folder / (stem + "." + ext)
            if target.is_symlink() or target.is_junction() or (target.exists() and not target.is_file()):
                raise ValueError("Invalid report target")
            targets.append(target)
        return tuple(targets)

    def export_report_set(self, project_id, name, documents, *, approved):
        """Stage the complete set and restore previous files on a failed publish."""
        with self.open(project_id):
            targets = self.report_targets(project_id, name, documents)
            if any(path.exists() and path.name not in approved for path in targets):
                raise FileExistsError("Choose whether to replace existing reports")
            staged, backups, published = {}, {}, []
            try:
                for target, content in zip(targets, documents.values()):
                    payload = approved_text("report content", content).encode("utf-8")
                    with NamedTemporaryFile(dir=target.parent, delete=False) as output:
                        staged[target] = Path(output.name)
                        output.write(payload)
                        output.flush()
                        os.fsync(output.fileno())
                for target in targets:
                    if target.exists():
                        if target.name not in approved:
                            raise FileExistsError(target.name)
                        with NamedTemporaryFile(dir=target.parent, delete=False) as backup:
                            original = Path(backup.name)
                        try:
                            os.replace(target, original)
                        except BaseException:
                            original.unlink(missing_ok=True)
                            raise
                        backups[target] = original
                    os.replace(staged[target], target)
                    published.append(target)
            except BaseException:
                for target in reversed(published):
                    target.unlink(missing_ok=True)
                for target, backup in backups.items():
                    os.replace(backup, target)
                raise
            finally:
                for path in staged.values():
                    path.unlink(missing_ok=True)
            for backup in backups.values():
                backup.unlink(missing_ok=True)
            return targets
