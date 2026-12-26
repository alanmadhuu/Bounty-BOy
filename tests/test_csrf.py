"""Run the demo app in-process and review its results alongside synthetic history."""

from dataclasses import replace
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs
from wsgiref.util import setup_testing_defaults

import pytest
import yaml

from bountyboy.csrf import bind_action, record_csrf_evidence, review_csrf
from bountyboy.knowledge import add_evidence, inventory
from bountyboy.playbooks import PlaybookError, load_playbook
from bountyboy.reasoning import Truth, evaluate, snapshot_from_inventory
from bountyboy.regression import (
    RegressionRun, import_run, require_cases, set_context, supersede_run, write_suite_output,
)
from bountyboy.sessions import preview_burp, save_preview, start_session
from bountyboy.storage import ProjectStore


PLAYBOOK = Path(__file__).resolve().parents[1] / "playbooks" / "csrf" / "setup.yaml"
VERSION = "2.0"


class SettingsDemo:
    """Local WSGI fixture with independent test sessions and a protected settings form."""

    def __init__(self, form_token="demo-token", session_token="demo-token"):
        self.form_token = form_token
        self.session_token = session_token
        self.expired = False
        self.theme = "light"

    def __call__(self, environ, start_response):
        if environ["REQUEST_METHOD"] == "GET":
            status, body = "200 OK", self.form_token.encode()
        else:
            form = parse_qs(environ["wsgi.input"].read().decode())
            if self.expired or form.get("csrf") != [self.session_token]:
                status, body = "403 Forbidden", b"Rejected"
            else:
                self.theme = form["theme"][0]
                status, body = "200 OK", b"Saved"
        start_response(status, [("Content-Type", "text/plain")])
        return [body]


def request(app, method, body=b""):
    environ = {}
    setup_testing_defaults(environ)
    environ.update(REQUEST_METHOD=method, PATH_INFO="/settings",
                   **{"wsgi.input": BytesIO(body), "CONTENT_LENGTH": str(len(body))})
    statuses = []
    response = app(environ, lambda status, headers: statuses.append(status))
    return statuses[0], b"".join(response)


def local_regression(app):
    """Check that the demo rejects an incomplete submission and accepts its own form."""
    status, token = request(app, "GET")
    assert status == "200 OK"
    rejected, _ = request(app, "POST", b"theme=dark")
    assert rejected == "403 Forbidden" and app.theme == "light"
    saved, _ = request(app, "POST", b"theme=dark&csrf=" + token)
    return "pass" if saved == "200 OK" and app.theme == "dark" else "fail"


def test_independent_sessions_and_expiry():
    first = SettingsDemo("first-form", "first-form")
    second = SettingsDemo("second-form", "second-form")
    _, token = request(first, "GET")
    assert request(second, "POST", b"theme=dark&csrf=" + token) == ("403 Forbidden", b"Rejected")
    assert second.theme == "light"
    assert local_regression(second) == "pass"
    assert second.theme == "dark" and first.theme == "light"
    first.expired = True
    assert request(first, "POST", b"theme=dark&csrf=" + token) == ("403 Forbidden", b"Rejected")
    assert first.theme == "light"


def demo_run(run_id, app=None):
    outcome = local_regression(app or SettingsDemo())
    return RegressionRun(run_id, "settings-form", "local_demo", "build-2", "local", "member",
                         datetime.now(timezone.utc), "output-" + run_id, VERSION, outcome,
                         "Settings form response and saved state checked.")


def produce_run(*args):
    if args[-1].origin != "synthetic":
        write_suite_output(*args)
    return import_run(*args)


def test_duplicate_demo_run(project):
    store, import_id = project
    run = demo_run("run-one")
    args = (store, "demo", "visit", import_id, 1)
    eid = produce_run(*args, run)
    assert import_run(*args, run) == eid
    with pytest.raises(ValueError, match="different evidence"):
        import_run(*args, replace(run, outcome="fail"))
    records = inventory(store, "demo", "visit")["observations"][0]["evidence"]
    assert len(records) == 1
    assert records[0]["executed_at"] == run.executed_at.isoformat()
    assert records[0]["output_ref"] == "output-run-one"
    assert records[0]["evidence_origin"] == "local_demo"


def test_missing_or_changed_output_cannot_complete(project):
    store, import_id = project
    args = (store, "demo", "visit", import_id, 1)
    evidence(project, "control-spec")
    run = demo_run("real-check")
    with pytest.raises(ValueError, match="Missing or mismatched"):
        import_run(*args, run)
    path = write_suite_output(*args, run)
    with pytest.raises(ValueError, match="Missing or mismatched"):
        import_run(*args, replace(run, outcome="fail"))
    assert not review(project).actions[0].evidence_complete
    import_run(*args, run)
    assert review(project).actions[0].evidence_complete
    path.write_text("changed", encoding="utf-8")
    changed = review(project).actions[0]
    assert changed.test.result == Truth.UNKNOWN
    assert "changed test output" in changed.tasks[0]
    assert not changed.evidence_complete


def test_upgrade_from_six_does_not_invent_history_or_verified_output(project):
    store, first = project
    args = (store, "demo", "visit")
    evidence(project, "control-spec")
    run = demo_run("legacy")
    eid = produce_run(*args, first, 1, run)
    old_time = review(project).captured_at
    with store.open("demo") as db:
        db.execute("DROP TABLE review_events")
        db.execute("DROP TABLE required_cases")
        db.execute("DROP TABLE import_issues")
        db.execute("ALTER TABLE regression_runs DROP COLUMN output_digest")
        db.execute("PRAGMA user_version=6")
    data = inventory(*args)
    policy = load_playbook(PLAYBOOK)
    with pytest.raises(ValueError, match="unavailable"):
        review_csrf(data, policy, as_of=old_time)
    assert review_csrf(data, policy).actions[0].test.result == Truth.UNKNOWN
    assert import_run(*args, first, 1, run) == eid
    require_cases(*args, first, 1, ["settings-form"])
    assert review(project).actions[0].evidence_complete
    with store.open("demo") as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)


def test_required_cases_must_all_be_present(project):
    store, import_id = project
    args = (store, "demo", "visit", import_id, 1)
    evidence(project, "control-spec")
    produce_run(*args, replace(demo_run("other"), case_id="unrelated-check"))
    result = review(project).actions[0]
    assert result.test.result == Truth.UNKNOWN
    assert "settings-form" in result.test.explanation
    require_cases(*args, ["session-expiry"])
    produce_run(*args, demo_run("normal"))
    assert review(project).actions[0].test.result == Truth.UNKNOWN
    produce_run(*args, replace(demo_run("expiry"), case_id="session-expiry"))
    assert review(project).actions[0].evidence_complete


def test_no_case_list_is_unknown(project, tmp_path):
    store, _ = project
    source = tmp_path / "other.xml"
    source.write_text("""<items><item><url>http://localhost/other</url>
        <method>POST</method></item></items>""", encoding="utf-8")
    batch = save_preview(store, preview_burp(store, "demo", "visit", source, {"/other": "other"}))
    bind_action(store, "demo", "visit", batch, 1, VERSION)
    produce_run(store, "demo", "visit", batch, 1, demo_run("no-list"))
    assert review(project).actions[1].test.result == Truth.UNKNOWN


def test_replay_preserves_action_links_and_applicability(project, tmp_path):
    from bountyboy.actions import reconcile_action

    store, first = project
    args = (store, "demo", "visit")
    policy = load_playbook(PLAYBOOK)
    evidence(project, "control-spec")
    produce_run(*args, first, 1, demo_run("initial"))
    initial = review(project)
    before = initial.captured_at
    reconcile_action(*args, 1, applicable=True, sources=[(first, 1)])
    linked = review(project)
    middle = linked.captured_at
    source = tmp_path / "later.xml"
    source.write_text("""<items><item><url>http://localhost/settings?repeat=1</url>
        <method>POST</method></item></items>""", encoding="utf-8")
    second = save_preview(store, preview_burp(*args, source, {"/settings": "settings"}))
    reconcile_action(*args, 1, applicable=True, sources=[(second, 1)])
    merged = review(project)
    merged_at = merged.captured_at
    reconcile_action(*args, 1, applicable=False)
    data = inventory(ProjectStore(store.root), "demo", "visit")
    assert review_csrf(data, policy, as_of=before) == initial
    assert review_csrf(data, policy, as_of=middle) == linked
    assert review_csrf(data, policy, as_of=merged_at) == merged
    assert not review_csrf(data, policy).actions
    assert merged.actions[0].sources == ((first, 1), (second, 1))


@pytest.mark.parametrize("change", [
    {"role": "admin"}, {"environment": "staging"}, {"build": "build-1"}, {"origin": "synthetic"},
])
def test_outside_context_cannot_complete(project, change):
    store, import_id = project
    evidence(project, "control-spec")
    run = replace(demo_run("run-one"), **change)
    produce_run(store, "demo", "visit", import_id, 1, run)
    result, = review(project).actions
    assert result.test.result == Truth.UNKNOWN
    assert not result.evidence_complete
    assert "excluded from decision" in result.evidence_report[0]


def test_attestation_and_synthetic_report(project):
    store, import_id = project
    evidence(project, "control-spec")
    record_csrf_evidence(store, "demo", "visit", import_id, 1, app_version=VERSION,
                         source_label="notes", summary="Reviewer observed a pass", kind="test", outcome="pass")
    evidence(project, "example", "pass", origin="synthetic")
    result, = review(project).actions
    assert result.test.result == Truth.UNKNOWN
    assert "attestation" in result.evidence_report[0]
    assert "synthetic" in result.evidence_report[1]
    passed = produce_run(store, "demo", "visit", import_id, 1, demo_run("real-check"))
    result, = review(project).actions
    assert result.evidence_complete and result.test.evidence_ids == (passed,)
    assert "local_demo" in result.evidence_report[2]
    assert "real-check/settings-form" in result.evidence_report[2]
    report = store.export_report("demo", "regression", review(project).evidence_markdown())
    text = report.read_text(encoding="utf-8")
    assert all(name in text for name in ("attestation", "synthetic", "local_demo", "real-check/settings-form"))
    assert "demo-token" not in text


def test_separate_case_failure_is_not_a_conflict(project):
    store, import_id = project
    args = (store, "demo", "visit", import_id, 1)
    passed = produce_run(*args, demo_run("run-one"))
    failed = produce_run(*args, replace(demo_run("run-one", SettingsDemo("stale-form-token")),
                                       case_id="second-case", output_ref="second-output"))
    result, = review(project).actions
    assert result.test.result == Truth.FALSE
    assert result.test.evidence_ids == (passed, failed)
    with pytest.raises(ValueError, match="same action, case"):
        supersede_run(store, "demo", "visit", failed, passed, reviewer="reviewer", rationale="Different cases")


def test_demo_conflict_and_replay(project):
    store, import_id = project
    evidence(project, "control-spec")
    args = (store, "demo", "visit", import_id, 1)
    failed = produce_run(*args, demo_run("stale-form", SettingsDemo("stale-form-token")))
    passed = produce_run(*args, demo_run("normal-form"))
    before = review(project)
    assert before.actions[0].test.result == Truth.UNKNOWN
    assert before.actions[0].test.evidence_ids == (failed, passed)
    cutoff = datetime.now(timezone.utc).isoformat()
    with pytest.raises(ValueError, match="session"):
        supersede_run(store, "demo", "other", failed, passed, reviewer="reviewer", rationale="Wrong session")
    at = supersede_run(store, "demo", "visit", failed, passed, reviewer="reviewer",
                       rationale="Repeated the test with the current form.")
    reopened = inventory(ProjectStore(store.root), "demo", "visit")
    policy = load_playbook(PLAYBOOK)
    assert review_csrf(reopened, policy, as_of=cutoff) == before
    after = review_csrf(reopened, policy, as_of=at)
    assert after == review(project)
    assert after.actions[0].evidence_complete
    assert after.actions[0].test.evidence_ids == (passed,)
    assert "superseded" in after.actions[0].evidence_report[0]
    old = reopened["observations"][0]["evidence"][1]
    assert (old["outcome"], old["reviewer"], old["superseded_at"], old["replacement_id"]) == (
        "fail", "reviewer", at, passed)
    assert old["rationale"] == "Repeated the test with the current form."
    with pytest.raises(ValueError, match="active"):
        supersede_run(store, "demo", "visit", passed, failed, reviewer="reviewer", rationale="Retry")


@pytest.fixture
def project(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    store.create("demo", ["http://localhost"])
    start_session(store, "demo", "visit", "member", ["Settings"], ["Billing"])
    path = tmp_path / "history.xml"
    path.write_text("""<items><item><url>http://localhost/settings</url>
        <method>POST</method><status>200</status><response>Saved</response>
        </item></items>""", encoding="utf-8")
    preview = preview_burp(store, "demo", "visit", path, {"/settings": "settings"})
    import_id = save_preview(store, preview)
    bind_action(store, "demo", "visit", import_id, 1, VERSION)
    set_context(store, "demo", "visit", build="build-2", environment="local")
    require_cases(store, "demo", "visit", import_id, 1, ["settings-form"])
    return store, import_id


def evidence(project, label, outcome=None, version=VERSION, origin="local_suite"):
    store, import_id = project
    if outcome is not None:
        run = RegressionRun(label, "settings-form", origin, "build-2", "local", "member",
                            datetime.now(timezone.utc), label, version, outcome, "Regression result")
        return produce_run(store, "demo", "visit", import_id, 1, run)
    return record_csrf_evidence(
        store, "demo", "visit", import_id, 1, app_version=version,
        source_label=label, summary="Settings form requires a session token.",
        kind="documentation" if outcome is None else "test", outcome=outcome,
    )


@pytest.fixture(params=["shipped", "edited-messages"])
def policy(request, tmp_path):
    if request.param == "shipped":
        return load_playbook(PLAYBOOK)
    data = yaml.safe_load(PLAYBOOK.read_text(encoding="utf-8"))
    for rule in data["rules"]:
        rule["review_message"] = f"Check local evidence for {rule['id']}."
    path = tmp_path / "edited.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return load_playbook(path)


def review(project, policy=None):
    store, _ = project
    data = inventory(ProjectStore(store.root), "demo", "visit")
    return review_csrf(data, policy or load_playbook(PLAYBOOK))


@pytest.mark.parametrize(("token", "expected", "truth"), [
    ("demo-token", "pass", Truth.TRUE),
    ("stale-form-token", "fail", Truth.FALSE),
], ids=["documented-pass", "documented-failure"])
def test_local_demo_review(project, token, expected, truth, policy):
    doc_id = evidence(project, "control-spec")
    outcome = local_regression(SettingsDemo(token))
    assert outcome == expected
    test_id = evidence(project, "local-regression", outcome, origin="local_demo")
    result, = review(project, policy).actions
    assert (result.action, result.app_version) == ("settings", VERSION)
    assert result.documentation.result == Truth.TRUE
    assert result.documentation.evidence_ids == (doc_id,)
    assert result.test.result == truth
    assert result.test.evidence_ids == (test_id,)
    data = inventory(project[0], "demo", "visit")
    assert evaluate(policy, snapshot_from_inventory(data)) == (
        result.documentation, result.test)
    assert result.evidence_complete == (expected == "pass")
    assert result.tasks == (() if expected == "pass" else ("Review the failed local regression test.",))


def test_older_version_only(project, policy):
    evidence(project, "control-spec")
    old = evidence(project, "old-test", "pass", "1.0")
    result, = review(project, policy).actions
    assert result.documentation.result == Truth.TRUE
    assert result.test.result == Truth.UNKNOWN and result.test.evidence_ids == (old,)
    assert "current version" in result.tasks[0]
    assert not result.evidence_complete


def test_conflicting_results(project, policy):
    evidence(project, "control-spec")
    passed = evidence(project, "run-one", "pass")
    failed = evidence(project, "run-two", "fail")
    result, = review(project, policy).actions
    assert result.test.result == Truth.UNKNOWN
    assert result.test.evidence_ids == (passed, failed)
    assert "conflicting" in result.tasks[0]
    assert not result.evidence_complete
    store, _ = project
    records = inventory(store, "demo", "visit")["observations"][0]["evidence"]
    assert [(e["source_label"], e["outcome"]) for e in records[1:]] == [
        ("run-one", "pass"), ("run-two", "fail")]


def test_visit_without_evidence(project, policy):
    result, = review(project, policy).actions
    assert result.documentation.result == result.test.result == Truth.UNKNOWN
    assert result.insufficient_evidence
    assert result.tasks == tuple(rule.review_message for rule in policy.rules)
    assert not result.evidence_complete


def test_skipped_action(project, policy):
    result = review(project, policy)
    assert result.outside_coverage == ("Billing",)
    assert [item.action for item in result.actions] == ["settings"]


def test_in_memory_policy_cannot_turn_failure_into_complete(project, monkeypatch):
    evidence(project, "control-spec")
    evidence(project, "regression", "fail")
    data = inventory(project[0], "demo", "visit")
    policy = load_playbook(PLAYBOOK)
    doc, test = policy.rules
    invalid = replace(policy, rules=(doc, replace(test, condition=doc.condition)))

    def unexpected_evaluation(*args):
        pytest.fail("Invalid policy reached rule evaluation")

    monkeypatch.setattr("bountyboy.reasoning._evaluate", unexpected_evaluation)
    with pytest.raises(PlaybookError, match="CSRF-002.*csrf.test_passed equals true"):
        review_csrf(data, invalid)
    with pytest.raises(PlaybookError, match="CSRF-002"):
        evaluate(invalid, snapshot_from_inventory(data))


def test_documentation_and_pass_must_belong_to_same_action(project, tmp_path):
    store, _ = project
    evidence(project, "settings-spec")
    source = tmp_path / "profile.xml"
    source.write_text("""<items><item><url>http://localhost/profile</url>
        <method>POST</method><status>200</status><response>Saved</response>
        </item></items>""", encoding="utf-8")
    preview = preview_burp(store, "demo", "visit", source, {"/profile": "profile"})
    profile_id = save_preview(store, preview)
    bind_action(store, "demo", "visit", profile_id, 1, VERSION)
    require_cases(store, "demo", "visit", profile_id, 1, ["settings-form"])
    evidence((store, profile_id), "profile-test", "pass")
    settings, profile = review(project).actions
    assert settings.documentation.result == profile.test.result == Truth.TRUE
    assert settings.test.result == profile.documentation.result == Truth.UNKNOWN
    assert not settings.evidence_complete and not profile.evidence_complete


def test_unstructured_note_and_stale_documentation(project):
    store, import_id = project
    add_evidence(store, "demo", "visit", import_id, 1, "csrf", "notes", "Test passed")
    evidence(project, "old-spec", version="1.0")
    evidence(project, "current-test", "pass")
    result, = review(project).actions
    assert result.documentation.result == Truth.UNKNOWN
    assert result.test.result == Truth.TRUE
    assert not result.evidence_complete


def test_scope_and_version_guards(project):
    store, import_id = project
    with pytest.raises(ValueError, match="different version"):
        bind_action(store, "demo", "visit", import_id, 1, "3.0")
    with pytest.raises(ValueError, match="session"):
        record_csrf_evidence(store, "demo", "other", import_id, 1, app_version=VERSION,
                             source_label="test", summary="Test", kind="test", outcome="pass")
    with pytest.raises(ValueError, match="pass/fail"):
        evidence(project, "test", "unknown")
    assert not inventory(store, "demo", "visit")["observations"][0]["evidence"]


def test_current_evidence_takes_precedence_over_history(project):
    evidence(project, "control-spec")
    evidence(project, "prior-test", "fail", "1.0")
    current = evidence(project, "current-test", "pass")
    result, = review(project).actions
    assert result.evidence_complete
    assert result.test.evidence_ids == (current,)


def test_version_three_migration_keeps_legacy_evidence(project):
    store, import_id = project
    legacy = add_evidence(store, "demo", "visit", import_id, 1, "csrf", "notes", "Old notes")
    # Recreate the pre-Module 6 schema in this temporary test database.
    with store.open("demo") as db:
        db.execute("DROP TABLE review_events")
        db.execute("DROP TABLE import_issues")
        db.execute("DROP TABLE required_cases")
        db.execute("DROP TABLE supersessions")
        db.execute("DROP TABLE regression_runs")
        db.execute("DROP TABLE regression_context")
        db.execute("DROP TABLE action_links")
        db.execute("DROP TABLE action_reviews")
        db.execute("DROP TABLE csrf_evidence")
        db.execute("DROP TABLE action_versions")
        db.execute("PRAGMA user_version = 3")
    data = inventory(store, "demo", "visit")
    record, = data["observations"]
    assert record["evidence"][0]["id"] == legacy
    assert record["evidence"][0]["kind"] is None
    assert record["app_version"] is None
    result = review_csrf(data, load_playbook(PLAYBOOK))
    assert result.reconciliation.unmapped[0].source == (import_id, 1)
    with store.open("demo") as db:
        assert db.execute("PRAGMA user_version").fetchone() == (8,)
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
