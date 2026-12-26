"""Project-local archives of validated playbooks, evidence and coverage decisions."""

import json
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from hashlib import sha256
from uuid import uuid4

from .coverage import CoverageReport, FindingLink, run_coverage, verified_failure
from .knowledge import ensure_history_tables, inventory
from .playbooks import Playbook, validate_playbook, validate_semantics
from .privacy import approved_text
from .storage import validate_name


ENGINE_VERSION = "1.0"


class HistoryError(ValueError):
    """The saved review is missing, inconsistent or incompatible with this engine."""


def _encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _digest(text):
    return sha256(text.encode("utf-8")).hexdigest()


def _condition_data(condition):
    if condition.children:
        children = [_condition_data(child) for child in condition.children]
        return {condition.operator: children[0] if condition.operator == "not" else children}
    result = {"fact": condition.fact, "operator": condition.operator}
    if condition.operator != "exists":
        result["value"] = condition.value
    return result


def _policy(book: Playbook):
    validate_semantics(book)
    data = {
        "id": book.id, "version": book.version, "facts": dict(book.facts),
        "rules": [{"id": rule.id, "condition": _condition_data(rule.condition),
                   "review_message": rule.review_message} for rule in book.rules],
    }
    validate_playbook(data)
    policy = {"definition": data, "digest": _digest(_encode(data)), "validation": "valid"}
    if book.publication:
        publication = json.loads(book.publication)
        if validate_playbook(publication.pop("definition")) != replace(book, publication=None):
            raise HistoryError("Published playbook differs from its approved definition")
        policy["publication"] = publication
    return policy


def archived_book(policy):
    book = validate_playbook(policy["definition"])
    if "publication" in policy:
        publication = {**policy["publication"], "definition": policy["definition"]}
        return replace(book, publication=_encode(publication))
    return book


def _checked_text(value):
    if isinstance(value, str):
        approved_text("archive text", value)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in {"approved_at", "captured_at", "recorded_at", "started_at", "executed_at", "superseded_at"}:
                _checked_text(item)
    elif isinstance(value, (tuple, list)):
        for item in value:
            _checked_text(item)


def _report_data(report):
    return dict(asdict(report), selected=report.selected, counts=report.counts)


@dataclass(frozen=True)
class SavedRun:
    id: str
    session_id: str
    created_at: str
    engine_version: str
    snapshot_digest: str
    snapshot: dict
    policies: tuple[dict, ...]
    selected: tuple[str, ...]
    scopes: dict
    findings: tuple[FindingLink, ...]
    report: dict
    notes: tuple[dict, ...]
    tasks: tuple[dict, ...] = ()
    queue_owner: tuple[str, str] | None = None


def _submission(db, submission, *, readonly=False):
    if submission is None:
        return None
    key, fingerprint = submission
    if not readonly:
        db.execute("""CREATE TABLE IF NOT EXISTS review_submissions (
        key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, run_id TEXT NOT NULL REFERENCES review_runs(id))""")
    saved = db.execute("SELECT fingerprint, run_id FROM review_submissions WHERE key=?", (key,)).fetchone()
    if saved and saved[0] != fingerprint:
        raise HistoryError("Submission already used for another request")
    return saved[1] if saved else None


def _record_submission(db, submission, run_id):
    if submission is not None:
        db.execute("INSERT INTO review_submissions VALUES (?, ?, ?)", (*submission, run_id))


def _save(store, project, data, installed, selected, applicable_actions, findings, *,
          submission=None, note=None):
    books = tuple(installed)
    policies = [_policy(book) for book in books]
    scopes = {key: sorted(set(ids)) for key, ids in (applicable_actions or {}).items()}
    links = tuple(findings)
    validated = [validate_playbook(policy["definition"]) for policy in policies]
    report = run_coverage(data, validated, selected, applicable_actions=scopes, findings=links)
    decisions = {(b.playbook_id, d.action_id, d.rule_id): d
                 for b in report.playbooks for d in b.decisions}
    for link in links:
        if link.confirmed_by_reviewer:
            decision = decisions.get((link.playbook_id, link.action_id, link.rule_id))
            if decision is None or not verified_failure(data, decision):
                raise HistoryError("Confirmation requires a verified local failure")
    payload = {"policies": policies, "selected": [p.playbook_id for p in report.playbooks],
               "scopes": scopes, "findings": [asdict(link) for link in links],
               "report": _report_data(report)}
    _checked_text(data)
    _checked_text(payload)
    snapshot = _encode(data)
    digest = _digest(snapshot)
    encoded = _encode(payload)
    run_id = uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat()
    with store.open(project) as db:
        ensure_history_tables(db)
        previous = _submission(db, submission)
        if previous:
            return previous
        db.execute("INSERT OR IGNORE INTO review_snapshots VALUES (?, ?)", (digest, snapshot))
        if db.execute("SELECT payload FROM review_snapshots WHERE digest=?", (digest,)).fetchone()[0] != snapshot:
            raise HistoryError("Stored snapshot digest mismatch")
        db.execute("INSERT INTO review_runs VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (run_id, data["session"]["session_id"], created_at, digest,
                    ENGINE_VERSION, encoded, _digest(encoded)))
        if note is not None:
            _insert_note(db, run_id, *note)
        _record_submission(db, submission, run_id)
    return run_id


def save_run(store, project, session_id, installed, selected, *, applicable_actions=None, findings=()):
    """Capture a fresh inventory once and publish the run and its inputs atomically."""
    data = inventory(store, project, session_id)
    return _save(store, project, data, installed, selected, applicable_actions, findings)


def list_runs(store, project, session_id, *, readonly=False):
    """List saved run IDs and timestamps in creation order, including restored runs."""
    with store.open(project, readonly=readonly) as db:
        if not readonly:
            ensure_history_tables(db)
        elif not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_runs'").fetchone():
            return ()
        return tuple(db.execute("""SELECT id, created_at FROM review_runs
                                   WHERE session_id=? ORDER BY created_at, id""", (session_id,)))


def load_run(store, project, run_id, *, readonly=False):
    """Read archived results without evaluating the current playbooks or live evidence."""
    with store.open(project, readonly=readonly) as db:
        if not readonly:
            ensure_history_tables(db)
        elif not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_runs'").fetchone():
            raise HistoryError("Review run not found")
        row = db.execute("""SELECT r.session_id, r.created_at, r.engine_version, r.snapshot_digest,
                                   s.payload, r.payload, r.digest
                            FROM review_runs r LEFT JOIN review_snapshots s ON s.digest=r.snapshot_digest
                            WHERE r.id=?""", (run_id,)).fetchone()
        if not row:
            raise HistoryError("Review run not found")
        session, created, engine, digest, snapshot, payload, result_digest = row
        if snapshot is None:
            raise HistoryError("Saved snapshot is missing")
        if _digest(snapshot) != digest or _digest(payload) != result_digest:
            raise HistoryError("Review archive digest mismatch")
        data = json.loads(snapshot)
        result = json.loads(payload)
        if data["project"] != project or data["session"]["session_id"] != session:
            raise HistoryError("Review archive project or session mismatch")
        for policy in result["policies"]:
            if _digest(_encode(policy["definition"])) != policy["digest"]:
                raise HistoryError("Playbook digest mismatch")
        notes = tuple(dict(zip(("recorded_at", "reviewer", "note", "disposition"), note))
                      for note in db.execute("""SELECT recorded_at, reviewer, note, disposition
                                              FROM review_notes WHERE run_id=? ORDER BY id""", (run_id,)))
        owner = None
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='queue_owners'").fetchone():
            owner = db.execute("SELECT reviewer, account FROM queue_owners WHERE run_id=?", (run_id,)).fetchone()
        tasks = ()
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='review_tasks'").fetchone():
            tasks = tuple(json.loads(row[0]) for row in db.execute(
                "SELECT content FROM review_tasks WHERE run_id=? ORDER BY task", (run_id,)))
    return SavedRun(run_id, session, created, engine, digest, data, tuple(result["policies"]),
                    tuple(result["selected"]), result["scopes"],
                    tuple(FindingLink(**link) for link in result["findings"]), result["report"], notes, tasks, owner)


def replay_run(store, project, run_id, *, readonly=False) -> CoverageReport:
    run = load_run(store, project, run_id, readonly=readonly)
    if run.engine_version != ENGINE_VERSION:
        raise HistoryError("Saved run requires a different engine version")
    books = [validate_playbook(policy["definition"]) for policy in run.policies]
    result = run_coverage(run.snapshot, books, run.selected, applicable_actions=run.scopes,
                          findings=run.findings)
    if _encode(_report_data(result)) != _encode(run.report):
        raise HistoryError("Replay differs from the saved report")
    return result


def rerun_on_snapshot(store, project, run_id, installed, selected, *, applicable_actions=None):
    """Use new policies on the saved inputs. Previous reviewer decisions remain with their run."""
    run = load_run(store, project, run_id)
    if applicable_actions is None:
        selected = tuple(selected)
        applicable_actions = {name: ids for name, ids in run.scopes.items() if name in selected}
    return _save(store, project, run.snapshot, installed, selected, applicable_actions, ())


@dataclass(frozen=True)
class RuleChange:
    playbook_id: str
    rule_id: str
    before: dict | None
    after: dict | None


@dataclass(frozen=True)
class DecisionChange:
    playbook_id: str
    action_id: int
    rule_id: str
    before: str | None
    after: str | None


@dataclass(frozen=True)
class Comparison:
    same_snapshot: bool
    changed_playbooks: tuple[str, ...]
    rules: tuple[RuleChange, ...]
    decisions: tuple[DecisionChange, ...]
    coverage: dict


def _comparison_inputs(run):
    policies = {p["definition"]["id"]: p for p in run.policies if p["definition"]["id"] in run.selected}
    rules = {(name, rule["id"]): rule for name, policy in policies.items()
             for rule in policy["definition"]["rules"]}
    decisions = {}
    for book in run.report["playbooks"]:
        for decision in book["decisions"]:
            key = book["playbook_id"], decision["action_id"], decision["rule_id"]
            decisions[key] = decision["result"]
        for gap in book["gaps"]:
            if gap["rule_id"] is not None:
                decisions[book["playbook_id"], gap["action_id"], gap["rule_id"]] = "UNKNOWN"
    statuses = {book["playbook_id"]: book["status"] for book in run.report["playbooks"]}
    return policies, rules, decisions, statuses


def compare_runs(store, project, before_id, after_id, *, readonly=False):
    before = load_run(store, project, before_id, readonly=readonly)
    after = load_run(store, project, after_id, readonly=readonly)
    if before.session_id != after.session_id:
        raise HistoryError("Compare runs from the same session")
    old_books, old_rules, old_results, old_status = _comparison_inputs(before)
    new_books, new_rules, new_results, new_status = _comparison_inputs(after)
    changed = tuple(name for name in sorted(old_books.keys() | new_books.keys())
                    if old_books.get(name) != new_books.get(name))
    rules = tuple(RuleChange(*key, old_rules.get(key), new_rules.get(key))
                  for key in sorted(old_rules.keys() | new_rules.keys())
                  if old_rules.get(key) != new_rules.get(key))
    results = tuple(DecisionChange(*key, old_results.get(key), new_results.get(key))
                    for key in sorted(old_results.keys() | new_results.keys())
                    if old_results.get(key) != new_results.get(key))
    coverage = {name: (old_status.get(name), new_status.get(name))
                for name in sorted(old_status.keys() | new_status.keys())
                if old_status.get(name) != new_status.get(name)}
    return Comparison(before.snapshot_digest == after.snapshot_digest, changed, rules, results, coverage)


def _insert_note(db, run_id, reviewer, note, disposition):
    for field, value in (("reviewer", reviewer), ("review note", note)):
        if not approved_text(field, value).strip():
            raise ValueError(f"{field} is required")
    if disposition is not None:
        validate_name(disposition, "disposition")
    db.execute("""INSERT INTO review_notes(run_id, recorded_at, reviewer, note, disposition)
                  VALUES (?, ?, ?, ?, ?)""",
               (run_id, datetime.now(timezone.utc).isoformat(), reviewer, note, disposition))


def add_review_note(store, project, run_id, reviewer, note, *, disposition=None, submission=None):
    with store.open(project) as db:
        ensure_history_tables(db)
        if not db.execute("SELECT 1 FROM review_runs WHERE id=?", (run_id,)).fetchone():
            raise HistoryError("Review run not found")
        if _submission(db, submission):
            return
        _insert_note(db, run_id, reviewer, note, disposition)
        _record_submission(db, submission, run_id)


def restore_run(source, target, project, run_id):
    """Restore an archive into a separate store with the same project ID."""
    run = load_run(source, project, run_id)
    payload = _encode({"policies": run.policies, "selected": run.selected, "scopes": run.scopes,
                       "findings": [asdict(link) for link in run.findings], "report": run.report})
    row = (run.id, run.session_id, run.created_at, run.snapshot_digest,
           run.engine_version, payload, _digest(payload))
    with target.open(project) as db:
        ensure_history_tables(db)
        if db.execute("SELECT 1 FROM review_runs WHERE id=?", (run_id,)).fetchone():
            raise HistoryError("Review run already exists in the destination")
        db.execute("INSERT OR IGNORE INTO review_snapshots VALUES (?, ?)",
                   (run.snapshot_digest, _encode(run.snapshot)))
        if db.execute("SELECT payload FROM review_snapshots WHERE digest=?",
                      (run.snapshot_digest,)).fetchone()[0] != _encode(run.snapshot):
            raise HistoryError("Destination snapshot digest mismatch")
        db.execute("INSERT INTO review_runs VALUES (?, ?, ?, ?, ?, ?, ?)", row)
        if run.queue_owner:
            db.execute("""CREATE TABLE IF NOT EXISTS queue_owners (
                run_id TEXT PRIMARY KEY REFERENCES review_runs(id), reviewer TEXT, account TEXT)""")
            db.execute("INSERT INTO queue_owners VALUES (?,?,?)", (run.id, *run.queue_owner))
        if run.tasks:
            db.execute("""CREATE TABLE IF NOT EXISTS review_tasks (
                run_id TEXT REFERENCES review_runs(id), task TEXT, content TEXT,
                PRIMARY KEY(run_id, task))""")
            db.executemany("INSERT INTO review_tasks VALUES (?,?,?)",
                           [(run.id, entry["task"], _encode(entry)) for entry in run.tasks])
        db.executemany("""INSERT INTO review_notes(run_id, recorded_at, reviewer, note, disposition)
                          VALUES (?, ?, ?, ?, ?)""",
                       [(run_id, n["recorded_at"], n["reviewer"], n["note"], n["disposition"])
                        for n in run.notes])
