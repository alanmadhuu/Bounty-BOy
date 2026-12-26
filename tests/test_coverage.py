from datetime import datetime, timezone
from pathlib import Path

import pytest

from bountyboy.actions import reconcile_action
from bountyboy.coverage import CoverageStatus, FindingLink, run_coverage
from bountyboy.csrf import record_csrf_evidence, review_csrf
from bountyboy.knowledge import inventory
from bountyboy.playbooks import load_playbook, validate_playbook
from bountyboy.reasoning import Truth
from bountyboy.regression import (
    RegressionRun, import_run, require_cases, set_context, write_suite_output,
)
from bountyboy.sessions import preview_burp, save_preview, start_session
from bountyboy.storage import ProjectStore


CSRF = Path(__file__).resolve().parents[1] / "playbooks/csrf/setup.yaml"


def synthetic(name, *facts):
    types = {"method": "string", "route": "string", "status": "integer"}
    return validate_playbook({
        "id": name, "version": 1, "facts": {fact: types[fact] for fact in facts},
        "rules": [{"id": f"R{i}", "condition": {"fact": fact, "operator": "equals",
                   "value": {"method": "GET", "route": "other", "status": 200}[fact]},
                   "review_message": "Review this check"} for i, fact in enumerate(facts, 1)],
    })


@pytest.fixture
def session(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    store.create("demo", ["https://demo.test"])
    start_session(store, "demo", "visit", "member", ["Save settings"], ["Billing"])
    path = tmp_path / "history.xml"
    path.write_text("""<items><item><url>https://demo.test/settings</url>
        <method>POST</method></item></items>""", encoding="utf-8")
    batch = save_preview(store, preview_burp(store, "demo", "visit", path, {"/settings": "settings"}))
    reconcile_action(store, "demo", "visit", 1, applicable=True, sources=[(batch, 1)], app_version="2.0")
    return store, batch


def test_five_statuses(session, monkeypatch):
    store, _ = session
    books = (synthetic("complete", "method", "route"), synthetic("partial", "method", "status"),
             synthetic("unknown", "status"), synthetic("unused", "method"),
             synthetic("broken", "method"), synthetic("unselected", "method"))
    from bountyboy.reasoning import evaluate

    def evaluate_with_failure(book, snapshot):
        if book.id == "broken":
            raise RuntimeError("Simulated evaluator failure")
        return evaluate(book, snapshot)

    monkeypatch.setattr("bountyboy.coverage.evaluate", evaluate_with_failure)
    data = inventory(store, "demo", "visit")
    report = run_coverage(data, books, [b.id for b in books[:5]] + ["complete"],
                          applicable_actions={"unused": []},
                          findings=[FindingLink("complete", 1, rule, "finding-1", True)
                                    for rule in ("R1", "R2")])
    assert (report.installed, report.selected) == (6, 5)
    assert report.counts == {status: 1 for status in CoverageStatus}
    assert sum(report.counts.values()) == report.selected
    assert [p.status for p in report.playbooks] == list(CoverageStatus)
    full, partial, unknown, unused, failed = report.playbooks
    assert [d.result for d in full.decisions] == [Truth.FALSE, Truth.FALSE]
    assert (full.resolved, partial.resolved, partial.unknown, unknown.unknown) == (2, 1, 1, 1)
    assert (partial.gaps[0].action_id, partial.gaps[0].rule_id) == (1, "R2")
    assert "omitted" in partial.gaps[0].reason
    assert not unused.decisions and not failed.decisions
    assert "Simulated evaluator failure" in failed.error
    assert report.review_items == 4 and report.confirmed_findings == 1
    assert report.reconciliation.skipped == ("Billing",)


def test_empty_selection_and_skipped_only(session):
    store, _ = session
    book = load_playbook(CSRF)
    empty = run_coverage(inventory(store, "demo", "visit"), [book], [])
    assert empty.selected == 0 and sum(empty.counts.values()) == 0
    start_session(store, "demo", "skipped", "member", skipped=["Billing"])
    skipped = run_coverage(inventory(store, "demo", "skipped"), [book], ["csrf"])
    assert skipped.counts[CoverageStatus.NOT_APPLICABLE] == 1
    assert skipped.counts[CoverageStatus.FULL] == 0
    assert skipped.reconciliation.skipped == ("Billing",)


def test_csrf_coverage_matches_review(session):
    store, batch = session
    args = (store, "demo", "visit")
    book = load_playbook(CSRF)
    def run():
        data = inventory(*args)
        report = run_coverage(data, [book], ["csrf"])
        action, = review_csrf(data, book).actions
        result, = report.playbooks
        assert result.decisions == (action.documentation, action.test)
        assert report.confirmed_findings == 0
        return result

    assert run().status == CoverageStatus.INSUFFICIENT
    record_csrf_evidence(*args, batch, 1, app_version="2.0", kind="documentation",
                         source_label="spec", summary="Session-bound form protection")
    set_context(*args, build="build-2", environment="local")
    require_cases(*args, batch, 1, ["settings-form", "expiry"])
    for case in ("settings-form", "expiry"):
        run_result = RegressionRun("suite-1", case, "local_suite", "build-2", "local", "member",
                                   datetime.now(timezone.utc), case, "2.0", "pass", "Local suite")
        write_suite_output(*args, batch, 1, run_result)
        import_run(*args, batch, 1, run_result)
        if case == "settings-form":
            partial = run()
            assert partial.status == CoverageStatus.PARTIAL
            assert "expiry" in partial.gaps[0].reason
    assert run().status == CoverageStatus.FULL


def test_unresolved_work_prevents_full_coverage(session, tmp_path):
    store, _ = session
    args = (store, "demo", "visit")
    book = synthetic("method", "method")
    path = tmp_path / "more.xml"
    path.write_text("""<items><item><url>https://demo.test/new</url><method>GET</method></item>
        <item><url>https://demo.test/new</url><method>OTHER</method></item></items>""", encoding="utf-8")
    batch = save_preview(store, preview_burp(*args, path))
    data = inventory(*args)
    result, = run_coverage(data, [book], ["method"]).playbooks
    assert result.status == CoverageStatus.PARTIAL
    assert [(g.reason, g.sources) for g in result.gaps] == [
        ("unsupported_method", ((batch, 2),)), ("Unmapped capture", ((batch, 1),))]
    start_session(store, "demo", "manual", "member", ["Missing", "Pending"])
    reconcile_action(store, "demo", "manual", 1, applicable=True)
    result, = run_coverage(inventory(store, "demo", "manual"), [book], ["method"]).playbooks
    assert result.status == CoverageStatus.INSUFFICIENT
    assert [(g.action_id, g.rule_id, g.reason) for g in result.gaps] == [
        (1, "R1", "Missing capture"), (2, "R1", "Applicability undecided")]


def test_merged_sources_and_incomplete_diagnostics(session, tmp_path):
    store, batch = session
    args = (store, "demo", "visit")
    book = synthetic("method", "method")
    path = tmp_path / "repeat.xml"
    path.write_text("""<items><item><url>https://demo.test/settings?repeat=1</url>
        <method>POST</method></item><item><url>https://outside.test/</url></item></items>""",
                    encoding="utf-8")
    repeat = save_preview(store, preview_burp(*args, path, {"/settings": "settings"}))
    reconcile_action(*args, 1, applicable=True, sources=[(repeat, 1)])
    result, = run_coverage(inventory(*args), [book], ["method"]).playbooks
    assert result.status == CoverageStatus.FULL
    assert result.resolved == 1 and result.decisions[0].sources == ((batch, 1), (repeat, 1))
    # Simulate a legacy import that retained only the excluded count.
    with store.open("demo") as db:
        db.execute("DELETE FROM import_issues WHERE import_id=?", (repeat,))
    report = run_coverage(inventory(*args), [book], ["method"])
    assert report.playbooks[0].status == CoverageStatus.PARTIAL
    assert report.import_gaps[0].reason == "Incomplete import diagnostics"
    assert report.import_gaps[0].sources == ((repeat, 0),)


def test_failure_isolated_and_sanitized(session, monkeypatch):
    store, _ = session
    books = [synthetic("broken", "method"), synthetic("working", "method")]
    from bountyboy.reasoning import evaluate

    def fail_once(book, snapshot):
        if book.id == "broken":
            raise ValueError("Cookie: session=fictional")
        return evaluate(book, snapshot)

    monkeypatch.setattr("bountyboy.coverage.evaluate", fail_once)
    report = run_coverage(inventory(store, "demo", "visit"), books, ["broken", "working"])
    assert report.playbooks[0].error == "ValueError: [withheld]"
    assert report.playbooks[1].status == CoverageStatus.FULL
    assert report.confirmed_findings == 0
    assert "fictional" not in repr(report)


def test_invalid_selection_and_finding_links(session):
    store, _ = session
    data = inventory(store, "demo", "visit")
    book = load_playbook(CSRF)
    with pytest.raises(ValueError, match="not installed"):
        run_coverage(data, [book], ["missing"])
    with pytest.raises(ValueError, match="Duplicate"):
        run_coverage(data, [book, book], ["csrf"])
    with pytest.raises(ValueError, match="applicability"):
        run_coverage(data, [book], ["csrf"], applicable_actions={"csrf": [88]})
    with pytest.raises(ValueError, match="selected check"):
        run_coverage(data, [book], ["csrf"], findings=[FindingLink("csrf", 88, "CSRF-001", "bad")])
