"""Shared control definitions and explicitly published playbook revisions."""

import json
import re
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from .playbooks import _fields, _identifier, read_yaml, validate_playbook
from .privacy import approved_text


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected nonempty library text")
    return approved_text("library", value)


def _citation(value):
    relative, _, anchor = value.partition("#")
    root = Path(__file__).resolve().parents[1]
    target = (root / relative).resolve()
    if not target.is_relative_to(root) or not target.is_file() or target.suffix not in (".md", ".yaml"):
        raise ValueError("Expected a local knowledge citation")
    if anchor:
        headings = (line.lstrip("# ").strip().lower() for line in target.read_text(encoding="utf8").splitlines()
                    if line.startswith("#"))
        if not any(re.sub(r"[^a-z0-9 -]", "", heading).replace(" ", "-") == anchor
                   for heading in headings):
            raise ValueError("Unknown citation heading")


def definition(path):
    data = read_yaml(path)
    _fields(data, ("id", "version", "owner", "citations", "purpose", "assumptions",
                   "limitations", "evidence"), "knowledge")
    _identifier(data["id"], "knowledge.id")
    if type(data["version"]) is not int or data["version"] < 1:
        raise ValueError("Expected a positive knowledge version")
    for key in ("owner", "purpose"):
        _text(data[key])
    for key in ("citations", "assumptions", "limitations"):
        if not isinstance(data[key], list) or not data[key]:
            raise ValueError(f"Expected at least one {key} entry")
        for item in data[key]:
            _text(item)
    for citation in data["citations"]:
        _citation(citation)
    if not isinstance(data["evidence"], dict) or not data["evidence"]:
        raise ValueError("Expected rule evidence requirements")
    for rule, requirement in data["evidence"].items():
        _identifier(rule, "rule")
        _text(requirement)
    return data


def _encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False)


def register(path, draft):
    data = definition(draft)
    if Path(path).name.casefold() == "project.db":
        raise ValueError("Choose a separate library database")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS controls (
            id TEXT, version INTEGER, content TEXT, retired INTEGER DEFAULT 0,
            PRIMARY KEY(id, version))""")
        db.execute("""CREATE TABLE IF NOT EXISTS publications (
            id TEXT, version INTEGER, control_id TEXT, revision INTEGER,
            content TEXT, retired INTEGER DEFAULT 0, PRIMARY KEY(id, version))""")
        try:
            db.execute("INSERT INTO controls(id, version, content) VALUES (?,?,?)",
                       (data["id"], data["version"], _encode(data)))
        except sqlite3.IntegrityError as exc:
            raise ValueError("Duplicate knowledge revision") from exc
    return data


def _existing(path):
    return sqlite3.connect(Path(path).resolve().as_uri() + "?mode=rw", uri=True)


def publish(path, draft, control, revision, reviewer):
    data = read_yaml(draft)
    book = validate_playbook(data)
    with closing(_existing(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT content FROM controls WHERE id=? AND version=? AND retired=0",
                         (control, revision)).fetchone()
        if not row:
            raise ValueError("Unknown or retired knowledge revision")
        knowledge = json.loads(row[0])
        for citation in knowledge["citations"]:
            _citation(citation)
        if set(knowledge["evidence"]) != {rule.id for rule in book.rules}:
            raise ValueError("Knowledge evidence must match the playbook rules")
        content = {"knowledge": knowledge, "definition": data, "reviewer": _text(reviewer),
                   "approved_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
        try:
            db.execute("""INSERT INTO publications(id, version, control_id, revision, content)
                          VALUES (?,?,?,?,?)""", (book.id, book.version, control, revision, _encode(content)))
        except sqlite3.IntegrityError as exc:
            raise ValueError("Duplicate playbook version") from exc
    return content


def retire_control(path, name, version):
    with closing(_existing(path)) as db, db:
        changed = db.execute("UPDATE controls SET retired=1 WHERE id=? AND version=? AND retired=0",
                             (name, version))
        if not changed.rowcount:
            raise ValueError("Unknown or retired knowledge revision")


def published(path, name, version):
    with closing(_existing(path)) as db:
        row = db.execute("""SELECT p.content FROM publications p JOIN controls c
            ON c.id=p.control_id AND c.version=p.revision
            WHERE p.id=? AND p.version=? AND p.retired=0 AND c.retired=0""",
            (name, version)).fetchone()
    if not row:
        raise ValueError("Unknown, unapproved or retired publication")
    content = json.loads(row[0])
    if (content["definition"]["id"], content["definition"]["version"]) != (name, version):
        raise ValueError("Publication identity mismatch")
    return replace(validate_playbook(content["definition"]), publication=row[0])


def retire(path, name, version):
    with closing(_existing(path)) as db, db:
        changed = db.execute("UPDATE publications SET retired=1 WHERE id=? AND version=? AND retired=0",
                             (name, version))
        if not changed.rowcount:
            raise ValueError("Unknown or retired publication")
