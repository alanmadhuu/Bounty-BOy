import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from bountyboy.actions import reconcile_action
from bountyboy.coverage import CoverageStatus, FindingLink
from bountyboy.csrf import record_csrf_evidence
from bountyboy.history import (
    HistoryError, add_review_note, compare_runs, list_runs, load_run, replay_run,
    rerun_on_snapshot, restore_run, save_run,
)
from bountyboy.playbooks import load_playbook
from bountyboy.privacy import SensitiveInputError
from bountyboy.reasoning import Truth
from bountyboy.regression import (
    RegressionRun, import_run, require_cases, set_context, supersede_run, write_suite_output,
)
from bountyboy.sessions import preview_burp, save_preview, start_session
from bountyboy.storage import ProjectStore


CSRF = Path(__file__).resolve().parents[1] / "playbooks/csrf/setup.yaml"


@pytest.fixture
def project(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    store.create("demo", ["https://demo.test"])
    args = (store, "demo", "visit")
    start_session(*args, "member", ["Save settings"], ["Billing"])
    source = tmp_path / "sample.xml"
    source.write_text("""<items><item><url>https://demo.test/settings?key=PRIVATE_SAMPLE</url>
        <method>POST</method><request>PRIVATE_SAMPLE</request></item></items>""", encoding="utf-8")
    batch = save_preview(store, preview_burp(*args, source, {"/settings": "settings"}))
    reconcile_action(*args, 1, applicable=True, sources=[(batch, 1)], app_version="2.0")
    record_csrf_evidence(*args, batch, 1, app_version="2.0", source_label="spec",
                         summary="Documented session protection", kind="documentation")
    return store


def test_replay_and_restore_offline(project, tmp_path, monkeypatch):
    args = (project, "demo", "visit")
    set_context(*args, build="build-2", environment="local")
    require_cases(*args, 1, 1, ["settings-form"])
    ids = []
    for outcome in ("fail", "pass"):
        run = RegressionRun(outcome, "settings-form", "local_suite", "build-2", "local",
                            "member", datetime.now(timezone.utc), outcome, "2.0", outcome, "Suite result")
        output = write_suite_output(*args, 1, 1, run)
        ids.append(import_run(*args, 1, 1, run))
    supersede_run(*args, *ids, reviewer="reviewer", rationale="Retested the current form")
    run_id = save_run(*args, [load_playbook(CSRF)], ["csrf"])
    add_review_note(project, "demo", run_id, "reviewer", "Checked evidence", disposition="accepted")
    saved = load_run(project, "demo", run_id)
    assert saved.policies[0]["validation"] == "valid"
    assert len(saved.policies[0]["digest"]) == 64
    assert saved.report["counts"]["fully evaluated"] == 1
    assert saved.snapshot["observations"][0]["evidence"][1]["replacement_id"] == ids[1]
    assert "PRIVATE_SAMPLE" not in repr(saved)
    output.unlink()
    reconcile_action(*args, 1, applicable=False)
    reopened = ProjectStore(project.root)
    restored = ProjectStore(tmp_path / "restored")
    restored.create("demo", ["https://demo.test"])
    restore_run(reopened, restored, "demo", run_id)
    assert load_run(restored, "demo", run_id) == saved
    assert list_runs(restored, "demo", "visit") == ((run_id, saved.created_at),)

    def offline(*args, **kwargs):
        pytest.fail("Replay tried to access live resources")

    monkeypatch.setattr("bountyboy.history.inventory", offline)
    monkeypatch.setattr("socket.socket", offline)
    result = replay_run(reopened, "demo", run_id)
    assert result == replay_run(restored, "demo", run_id)
    assert result.playbooks[0].decisions[1].evidence_ids == (ids[1],)
    assert result.playbooks[0].decisions[1].sources == ((1, 1),)
    assert result.playbooks[0].status == CoverageStatus.FULL
    with pytest.raises(HistoryError, match="already exists"):
        restore_run(reopened, restored, "demo", run_id)


def test_changed_rule_and_new_playbook(project, tmp_path):
    path = tmp_path / "policy.yaml"
    path.write_text("""id: method
version: 1
facts: {method: string}
rules:
  - id: R1
    condition: {fact: method, operator: equals, value: GET}
    review_message: Check the recorded method.
""", encoding="utf-8")
    with pytest.raises(HistoryError, match="verified local failure"):
        save_run(project, "demo", "visit", [load_playbook(path)], ["method"],
                 findings=[FindingLink("method", 1, "R1", "finding-1", True)])
    original = save_run(project, "demo", "visit", [load_playbook(path)], ["method"])
    add_review_note(project, "demo", original, "reviewer", "Original decision", disposition="confirmed")
    before = load_run(project, "demo", original)
    path.write_text(path.read_text().replace("value: GET", "value: POST").replace("version: 1", "version: 2"))
    changed = rerun_on_snapshot(project, "demo", original, [load_playbook(path)], ["method"])
    delta = compare_runs(project, "demo", original, changed)
    assert delta.same_snapshot and delta.changed_playbooks == ("method",)
    assert delta.rules[0].before["condition"]["value"] == "GET"
    assert delta.rules[0].after["condition"]["value"] == "POST"
    assert (delta.decisions[0].action_id, delta.decisions[0].before, delta.decisions[0].after) == (
        1, "FALSE", "TRUE")
    assert replay_run(project, "demo", original).confirmed_findings == 0
    assert replay_run(project, "demo", changed).confirmed_findings == 0
    assert not load_run(project, "demo", changed).notes
    added = rerun_on_snapshot(project, "demo", original, [load_playbook(path), load_playbook(CSRF)],
                              ["method", "csrf"])
    new = replay_run(project, "demo", added)
    assert new.playbooks[1].decisions[1].result == Truth.UNKNOWN
    assert new.playbooks[1].status == CoverageStatus.PARTIAL
    assert compare_runs(project, "demo", changed, added).coverage == {
        "csrf": (None, "partially evaluated")}
    assert load_run(project, "demo", original) == before
    assert [item[0] for item in list_runs(project, "demo", "visit")] == [original, changed, added]


def test_message_edit_and_missing_fact(project, tmp_path):
    original = save_run(project, "demo", "visit", [load_playbook(CSRF)], ["csrf"])
    edited = tmp_path / "csrf.yaml"
    edited.write_text(CSRF.read_text(encoding="utf-8").replace(
        "Document the intended", "Describe the intended"), encoding="utf-8")
    changed = rerun_on_snapshot(project, "demo", original, [load_playbook(edited)], ["csrf"])
    delta = compare_runs(project, "demo", original, changed)
    assert [change.rule_id for change in delta.rules] == ["CSRF-001"]
    assert not delta.decisions and not delta.coverage
    assert load_run(project, "demo", original).policies[0]["digest"] != load_run(
        project, "demo", changed).policies[0]["digest"]
    new = tmp_path / "response.yaml"
    new.write_text("""id: response
version: 1
facts: {status: integer}
rules:
  - id: R1
    condition: {fact: status, operator: exists}
    review_message: Check response status.
""", encoding="utf-8")
    added = rerun_on_snapshot(project, "demo", changed, [load_playbook(edited), load_playbook(new)],
                              ["csrf", "response"])
    report = replay_run(project, "demo", added)
    assert report.playbooks[1].status == CoverageStatus.INSUFFICIENT
    assert report.playbooks[1].decisions[0].result == Truth.UNKNOWN
    assert "omitted" in report.playbooks[1].gaps[0].reason


@pytest.mark.parametrize("damage", ["missing", "changed"])
def test_missing_or_damaged_snapshot(project, damage):
    run_id = save_run(project, "demo", "visit", [load_playbook(CSRF)], ["csrf"])
    with sqlite3.connect(project.root / "demo/project.db") as db:
        db.execute("PRAGMA foreign_keys=OFF")
        if damage == "missing":
            db.execute("DELETE FROM review_snapshots")
        else:
            db.execute("UPDATE review_snapshots SET payload='{}'")
    with pytest.raises(HistoryError, match="missing" if damage == "missing" else "digest mismatch"):
        replay_run(project, "demo", run_id)


def test_note_privacy_and_project_isolation(project):
    run_id = save_run(project, "demo", "visit", [load_playbook(CSRF)], ["csrf"])
    with pytest.raises(SensitiveInputError):
        add_review_note(project, "demo", run_id, "reviewer", "Cookie: sample")
    assert not load_run(project, "demo", run_id).notes
    project.create("other", ["https://demo.test"])
    with pytest.raises(HistoryError, match="not found"):
        load_run(project, "other", run_id)


@pytest.mark.parametrize("verdict", [
    "POTENTIALLY_VULNERABLE", "INCONCLUSIVE", "NO_ISSUE_OBSERVED",
    "NOT_APPLICABLE", "NOT_TESTED", "CONFIRMED_VULNERABLE",
])
def test_task_verdicts(project, verdict):
    from bountyboy import tasks

    args = (project, "demo", "visit")
    set_context(*args, build="build-2", environment="local")
    require_cases(*args, 1, 1, ["settings-form"])
    result = RegressionRun("failure", "settings-form", "local_suite", "build-2", "local",
                           "member", datetime.now(timezone.utc), "failure", "2.0", "fail", "Suite result")
    write_suite_output(*args, 1, 1, result)
    evidence = import_run(*args, 1, 1, result)
    run_id = save_run(*args, [load_playbook(CSRF)], ["csrf"])
    run = load_run(project, "demo", run_id)
    task, = tasks.queue(project, "demo", run, "reviewer")
    key = task["task"]
    with pytest.raises(ValueError, match="different reviewer"):
        tasks.checkpoint(project, "demo", run, key, "other", "paused", "Question", "pause")
    with pytest.raises(ValueError, match="verified local"):
        tasks.checkpoint(project, "demo", run, key, "reviewer", "completed", "Check", "confirm",
                         verdict="CONFIRMED_VULNERABLE")
    tasks.checkpoint(project, "demo", run, key, "reviewer", "completed", "Reviewed", "finish",
                     verdict=verdict, evidence=[evidence], impact="Local test impact")
    saved = load_run(project, "demo", run_id)
    assert saved.tasks[0]["events"][0]["verdict"] == verdict
    from bountyboy.matrix import evidence_matrix
    checks = evidence_matrix(saved)["playbooks"][0]["rows"][0]["checks"]
    assert checks["CSRF-002"]["evidence"][0]["label"] == "verified local output"
    assert saved.report == run.report
    replay_run(project, "demo", run_id)


@pytest.mark.parametrize("origin", ["synthetic", "local_demo", "local_suite"])
def test_confirmation_provenance(project, origin, capsys):
    from bountyboy import cli, tasks
    args = (project, "demo", "visit")
    set_context(*args, build="build-2", environment="local")
    require_cases(*args, 1, 1, ["settings-form"])
    result = RegressionRun("failure", "settings-form", origin, "build-2", "local",
                           "member", datetime.now(timezone.utc), "failure", "2.0", "fail", "Suite result")
    output = write_suite_output(*args, 1, 1, result)
    evidence = import_run(*args, 1, 1, result)
    if origin == "local_suite":
        output.unlink()
    run_id = save_run(*args, [load_playbook(CSRF)], ["csrf"])
    run = load_run(project, "demo", run_id)
    task, = tasks.queue(project, "demo", run, "reviewer")
    with pytest.raises(ValueError, match="verified local"):
        tasks.checkpoint(project, "demo", run, task["task"], "reviewer", "completed", "Reviewed",
                         "finish", verdict="CONFIRMED_VULNERABLE", evidence=[evidence], impact="Impact")
    assert cli.main(["--root", str(project.root), "review", "demo", "visit",
                     "--confirm", "csrf", "1", "CSRF-002", "finding", "--reviewer", "reviewer",
                     "--impact", "Impact"]) == 1
    assert "verified local failure" in capsys.readouterr().err
    assert len(list_runs(*args)) == 1
    assert not load_run(project, "demo", run_id).tasks[0]["events"]


def test_queue_bound_to_account(project, monkeypatch):
    from bountyboy import tasks
    args = (project, "demo", "visit")
    run = load_run(project, "demo", save_run(*args, [load_playbook(CSRF)], ["csrf"]))
    task, = tasks.queue(project, "demo", run, "reviewer")
    monkeypatch.setattr(tasks, "_account", lambda: "other-account")
    with pytest.raises(ValueError, match="local account"):
        tasks.checkpoint(project, "demo", run, task["task"], "reviewer", "paused", "Reason", "req")
    with pytest.raises(ValueError, match="local account"):
        tasks.queue(project, "demo", run, "reviewer")
    assert not load_run(project, "demo", run.id).tasks[0]["events"]
