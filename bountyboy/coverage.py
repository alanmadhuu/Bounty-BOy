"""Offline playbook coverage for one reconciled session inventory."""

from collections import Counter
from dataclasses import dataclass, replace
from enum import StrEnum

from .actions import Reconciliation, reconciliation_from_inventory
from .playbooks import Playbook, validate_semantics
from .privacy import preview_text
from .reasoning import Decision, Snapshot, Truth, evaluate, snapshot_from_inventory


class CoverageStatus(StrEnum):
    FULL = "fully evaluated"
    PARTIAL = "partially evaluated"
    INSUFFICIENT = "insufficient evidence"
    NOT_APPLICABLE = "not applicable"
    FAILED = "failed"


@dataclass(frozen=True)
class Gap:
    reason: str
    action_id: int | None = None
    rule_id: str | None = None
    sources: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class FindingLink:
    """A reviewer-supplied identity for a check, scoped to the current session."""
    playbook_id: str
    action_id: int
    rule_id: str
    finding_id: str
    confirmed_by_reviewer: bool = False


@dataclass(frozen=True)
class PlaybookCoverage:
    playbook_id: str
    version: int
    status: CoverageStatus
    decisions: tuple[Decision, ...]
    gaps: tuple[Gap, ...]
    error: str | None = None

    @property
    def resolved(self):
        return sum(d.result != Truth.UNKNOWN for d in self.decisions)

    @property
    def unknown(self):
        return sum(g.rule_id is not None for g in self.gaps)


@dataclass(frozen=True)
class CoverageReport:
    captured_at: str
    reconciliation: Reconciliation
    installed: int
    playbooks: tuple[PlaybookCoverage, ...]
    import_gaps: tuple[Gap, ...]
    review_items: int
    confirmed_findings: int

    @property
    def selected(self):
        return len(self.playbooks)

    @property
    def counts(self):
        totals = Counter(p.status for p in self.playbooks)
        return {status: totals[status] for status in CoverageStatus}


def _import_gaps(inventory):
    for batch in inventory["imports"]:
        if not batch["diagnostics_complete"]:
            yield Gap("Incomplete import diagnostics", sources=((batch["id"], 0),))
        for issue in batch["issues"]:
            if issue["reason"] != "outside_scope":
                yield Gap(issue["reason"], sources=((batch["id"], issue["position"]),))


def _coverage(book, snapshot, mapping, import_gaps, applicable_ids):
    rules = sorted(rule.id for rule in book.rules)
    gaps = []
    if applicable_ids != frozenset():
        gaps.extend(import_gaps)
        gaps.extend(Gap("Unmapped capture", sources=(capture.source,)) for capture in mapping.unmapped)
    for action in mapping.actions:
        if action.applicable is False or (applicable_ids is not None and action.action_id not in applicable_ids):
            continue
        if action.applicable is None or not action.sources:
            reason = "Applicability undecided" if action.applicable is None else "Missing capture"
            gaps.extend(Gap(reason, action.action_id, rule, action.sources) for rule in rules)
    selected = tuple(o for o in snapshot.observations if o.action_id is not None and
                     (applicable_ids is None or o.action_id in applicable_ids))
    try:
        validate_semantics(book)
        decisions = evaluate(book, replace(snapshot, observations=selected)) if selected else ()
    except Exception as exc:
        # A broken playbook must not prevent the other selected checks from completing.
        message = preview_text(str(exc)).text
        return PlaybookCoverage(book.id, book.version, CoverageStatus.FAILED, (), tuple(gaps),
                                f"{type(exc).__name__}: {message}")
    gaps.extend(Gap(d.explanation, d.action_id, d.rule_id, d.sources)
                for d in decisions if d.result == Truth.UNKNOWN)
    resolved = any(d.result != Truth.UNKNOWN for d in decisions)
    if resolved:
        status = CoverageStatus.PARTIAL if gaps else CoverageStatus.FULL
    elif gaps:
        status = CoverageStatus.INSUFFICIENT
    else:
        status = CoverageStatus.NOT_APPLICABLE
    return PlaybookCoverage(book.id, book.version, status, decisions, tuple(gaps))


def verified_failure(inventory, decision, evidence=None):
    """A failed check must cite a verified local suite result for this action."""
    if decision.result != Truth.FALSE:
        return False
    ids = set(decision.evidence_ids)
    if evidence is not None:
        ids.intersection_update(evidence)
    return any(item["id"] in ids and item["evidence_origin"] == "local_suite"
               and item["output_verified"] and item["outcome"] == "fail"
               for record in inventory["observations"] if record["action_id"] == decision.action_id
               for item in record["evidence"])


def _finding_counts(results, findings):
    checks = {(p.playbook_id, d.action_id, d.rule_id): d.result
              for p in results for d in p.decisions}
    checks.update({(p.playbook_id, gap.action_id, gap.rule_id): Truth.UNKNOWN
                   for p in results for gap in p.gaps if gap.rule_id is not None})
    linked, confirmed = {}, set()
    for finding in findings:
        key = (finding.playbook_id, finding.action_id, finding.rule_id)
        if key not in checks or not finding.finding_id.strip():
            raise ValueError("Expected a finding ID linked to a selected check")
        if key in linked and linked[key] != finding.finding_id:
            raise ValueError("A check has conflicting finding IDs")
        linked[key] = finding.finding_id
        if finding.confirmed_by_reviewer is True:
            confirmed.add(finding.finding_id)
    items = {linked.get(key, key) for key, result in checks.items() if result != Truth.TRUE or key in linked}
    return len(items), len(confirmed)


def run_coverage(inventory, installed: tuple[Playbook, ...], selected, *,
                 applicable_actions=None, findings=()) -> CoverageReport:
    """Evaluate selected IDs once. Optional per-playbook action sets narrow applicability."""
    books = {}
    for book in installed:
        if book.id in books:
            raise ValueError("Duplicate installed playbook ID")
        books[book.id] = book
    ids = tuple(dict.fromkeys(selected))
    if any(name not in books for name in ids):
        raise ValueError("Selected playbook is not installed")
    mapping = reconciliation_from_inventory(inventory)
    snapshot: Snapshot = snapshot_from_inventory(inventory)
    gaps = tuple(_import_gaps(inventory))
    scopes = {name: frozenset(values) for name, values in (applicable_actions or {}).items()}
    known = {a.action_id for a in mapping.actions}
    if any(name not in ids or not values <= known for name, values in scopes.items()):
        raise ValueError("Invalid playbook or action in applicability selection")
    results = tuple(_coverage(books[name], snapshot, mapping, gaps, scopes.get(name)) for name in ids)
    return CoverageReport(inventory["captured_at"], mapping, len(books), results, gaps,
                          *_finding_counts(results, findings))
