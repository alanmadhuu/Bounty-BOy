"""Review versioned CSRF documentation and local regression evidence offline."""

from dataclasses import dataclass, field
from datetime import datetime, timezone

from .actions import ManualAction, Reconciliation, action_records, inventory_at, reconciliation_from_inventory
from .knowledge import _insert_evidence, check_version, ensure_schema, log_event
from .playbooks import Playbook, PlaybookError
from .reasoning import Decision, Truth, current_tests, evaluate, snapshot_from_actions


def bind_action(store, project, session_id, import_id, position, app_version):
    """Pin the observed action to its application version without rewriting history."""
    check_version(app_version)
    with store.open(project) as db:
        ensure_schema(db)
        row = db.execute(
            """SELECT route, app_version FROM records JOIN imports ON imports.id=records.import_id
               LEFT JOIN action_versions USING (import_id, position)
               WHERE session_id=? AND records.import_id=? AND records.position=?""",
            (session_id, import_id, position)).fetchone()
        if row is None or row[0] == "unlabeled":
            raise ValueError("Expected a labeled action in the selected session")
        if row[1] is None:
            db.execute("INSERT INTO action_versions VALUES (?, ?, ?)",
                       (import_id, position, app_version))
            log_event(db, session_id, "version", import_id, position, app_version)
        elif row[1] != app_version:
            raise ValueError("Action already bound to a different version")


def record_csrf_evidence(store, project, session_id, import_id, position, *,
                         app_version, source_label, summary, kind, outcome=None, require_current=False):
    """Attach a sanitized document or a local test result to one observed action."""
    if app_version is not None or kind != "documentation":
        check_version(app_version)
    if (kind, outcome) not in (("documentation", None), ("test", "pass"), ("test", "fail")):
        raise ValueError("Expected documentation or a test with a pass/fail outcome")
    with store.open(project) as db:
        ensure_schema(db)
        if not db.execute("SELECT 1 FROM action_versions WHERE import_id=? AND position=?",
                          (import_id, position)).fetchone():
            raise ValueError("Bind the action before recording CSRF evidence")
        if app_version is None:
            mapped = db.execute(
                """SELECT app_version FROM action_versions JOIN action_links USING (import_id, position)
                   WHERE session_id=? AND import_id=? AND position=?""",
                (session_id, import_id, position)).fetchone()
            if mapped is None:
                raise ValueError("Map the capture before using its version")
            app_version = mapped[0]
            check_version(app_version)
        if require_current and not db.execute(
                """SELECT 1 FROM action_versions JOIN action_links USING (import_id, position)
                   WHERE session_id=? AND import_id=? AND position=? AND app_version=?""",
                (session_id, import_id, position, app_version)).fetchone():
            raise ValueError("Expected a mapped capture at the selected version")
        evidence_id = _insert_evidence(db, session_id, import_id, position,
                                       "csrf", source_label, summary)
        db.execute("INSERT INTO csrf_evidence VALUES (?, ?, ?, ?)",
                   (evidence_id, app_version, kind, outcome))
        return evidence_id


@dataclass(frozen=True)
class ActionReview:
    action: str
    app_version: str | None
    documentation: Decision
    test: Decision
    tasks: tuple[str, ...]
    action_id: int | None
    sources: tuple[tuple[int, int], ...]
    evidence_report: tuple[str, ...]

    @property
    def evidence_complete(self):
        return self.documentation.result == self.test.result == Truth.TRUE

    @property
    def insufficient_evidence(self):
        return Truth.UNKNOWN in (self.documentation.result, self.test.result)


@dataclass(frozen=True)
class Review:
    actions: tuple[ActionReview, ...]
    outside_coverage: tuple[str, ...]
    reconciliation: Reconciliation
    captured_at: str = field(compare=False)

    @property
    def inapplicable(self) -> tuple[ManualAction, ...]:
        return tuple(a for a in self.reconciliation.actions if a.applicable is False)

    def evidence_markdown(self):
        """Render the regression evidence section for ProjectStore.export_report."""
        lines = ["# CSRF regression evidence", "",
                 f"Project {self.reconciliation.project} · Session {self.reconciliation.session_id}",
                 f"Snapshot {self.captured_at.replace('+00:00', 'Z')}", ""]
        for action in self.actions:
            source = ", ".join(f"{i}/{p}" for i, p in action.sources)
            lines.extend([f"## {action.action} · {action.app_version} · {source}",
                          f"Documentation {action.documentation.result} · Test {action.test.result}", ""])
            lines.extend(f"- {entry}" for entry in action.evidence_report)
            lines.append("")
        return "\n".join(lines)


def _tasks(record, documentation, test):
    tasks = []
    if not record["app_version"]:
        tasks.append("Identify the action and its application version.")
    if documentation.result != Truth.TRUE:
        tasks.append(documentation.review_message)
    if test.result == Truth.FALSE:
        tasks.append("Review the failed local regression test.")
    elif test.result == Truth.UNKNOWN:
        tests = [e for e in record["evidence"] if e["control"] == "csrf" and e["kind"] == "test"]
        current = current_tests(record)
        if current and "conflicting" in test.explanation:
            tasks.append("Resolve conflicting local test outcomes for this version.")
        elif current:
            tasks.append("Check the required regression cases. " + test.explanation)
        elif any(e["output_digest"] and not e["output_verified"] for e in tests):
            tasks.append("Restore or verify the missing or changed test output.")
        elif tests and all(e["app_version"] != record["app_version"] for e in tests):
            tasks.append("Run a local regression test for the current version. Available results refer to another version.")
        elif tests:
            tasks.append("Import a suite result matching this build, environment and role.")
        else:
            tasks.append(test.review_message)
    return tuple(tasks)


def _report_evidence(record):
    active = {e["id"] for e in current_tests(record)}
    lines = []
    for entry in sorted(record["evidence"], key=lambda e: e["id"]):
        if entry["kind"] != "test":
            continue
        origin = entry["evidence_origin"]
        label = f"Evidence {entry['id']} · {origin} · {entry['outcome']}"
        if entry["run_id"]:
            label += f" · {entry['run_id']}/{entry['case_id']} · {entry['output_ref']}"
            label += f" · {entry['build']} · {entry['environment']} · {entry['role']}"
        if entry["replacement_id"]:
            label += f" · superseded by evidence {entry['replacement_id']}"
        elif entry["id"] not in active:
            label += " · excluded from decision"
        lines.append(label)
    return tuple(lines)


def review_csrf(inventory, playbook: Playbook, *, as_of=None) -> Review:
    """Replay evidence at a UTC cutoff using the supplied inventory's action mappings."""
    if playbook.id != "csrf":
        raise PlaybookError("Expected the CSRF playbook")
    if as_of is not None:
        cutoff = datetime.fromisoformat(as_of)
        if cutoff.utcoffset() is None:
            raise ValueError("The evidence cutoff must include a time zone")
        as_of = cutoff.astimezone(timezone.utc).isoformat(timespec="microseconds")
        inventory = inventory_at(inventory, as_of)
    mapping = reconciliation_from_inventory(inventory)
    records = action_records(inventory)
    snapshot = snapshot_from_actions(inventory, records)
    decisions = evaluate(playbook, snapshot)
    by_record = {(d.import_id, d.position, d.rule_id): d for d in decisions}
    actions = []
    for record in records:
        action_id, sources = record["action_id"], record["sources"]
        key = sources[0]
        doc = by_record[key + ("CSRF-001",)]
        test = by_record[key + ("CSRF-002",)]
        actions.append(ActionReview(record["route"], record["app_version"], doc, test,
                                    _tasks(record, doc, test), action_id, sources,
                                    _report_evidence(record)))
    return Review(tuple(actions), mapping.skipped, mapping, inventory["captured_at"])
