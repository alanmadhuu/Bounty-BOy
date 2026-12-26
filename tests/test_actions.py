from pathlib import Path
from datetime import datetime, timezone

import pytest

from bountyboy.actions import preview_reconciliation, reconcile_action
from bountyboy.csrf import record_csrf_evidence, review_csrf
from bountyboy.knowledge import inventory
from bountyboy.playbooks import load_playbook
from bountyboy.reasoning import evaluate, snapshot_from_inventory
from bountyboy.regression import RegressionRun, import_run, require_cases, set_context, write_suite_output
from bountyboy.sessions import preview_burp, save_preview, start_session
from bountyboy.storage import ProjectStore


@pytest.fixture
def store(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    store.create("demo", ["https://a.test", "https://b.test"])
    start_session(store, "demo", "visit", "member",
                  ["Save", "Save", "Uncaptured", "View", "Other site"], ["Skipped"])
    return store


def capture(store, rows, session="visit"):
    source = store.root.parent / "history.xml"
    items = "".join(f"<item><url>https://{host}.test/{path}</url><method>{method}</method></item>"
                    for host, path, method in rows)
    source.write_text(f"<items>{items}</items>", encoding="utf-8")
    return save_preview(store, preview_burp(store, "demo", session, source, {"/settings": "settings"}))


def map_action(store, action_id, *sources, applicable=True):
    reconcile_action(store, "demo", "visit", action_id, sources=sources,
                     applicable=applicable, app_version="1.0")


def review(store):
    path = Path(__file__).resolve().parents[1] / "playbooks/csrf/setup.yaml"
    return review_csrf(inventory(store, "demo", "visit"), load_playbook(path))


def test_overlap_and_genuine_repeat(store):
    item = ("a", "settings", "POST")
    first = capture(store, [item])
    assert capture(store, [item]) == first
    second = capture(store, [item, item])
    preview = preview_reconciliation(store, "demo", "visit")
    assert preview.possible_overlaps == (((first, 1), (second, 1), (second, 2)),)
    assert len(preview.unmapped) == 3
    assert [a.action_id for a in preview.actions] == [1, 2, 3, 4, 5]
    map_action(store, 1, (first, 1))
    map_action(store, 1, (second, 1))
    map_action(store, 1, (second, 1))
    map_action(store, 2, (second, 2))
    record_csrf_evidence(store, "demo", "visit", first, 1, app_version="1.0",
                         source_label="local", summary="Local evidence", kind="documentation")
    set_context(store, "demo", "visit", build="build-1", environment="local")
    require_cases(store, "demo", "visit", first, 1, ["settings"])
    run = RegressionRun("run-1", "settings", "local_suite", "build-1", "local", "member",
                        datetime.now(timezone.utc), "local", "1.0", "pass", "Local evidence")
    write_suite_output(store, "demo", "visit", second, 1, run)
    import_run(store, "demo", "visit", second, 1, run)
    result = review(ProjectStore(store.root))
    assert [a.action_id for a in result.actions] == [1, 2]
    assert result.actions[0].sources == ((first, 1), (second, 1))
    assert result.actions[0].evidence_complete
    assert result.actions[1].insufficient_evidence
    assert result.actions[1].sources == ((second, 2),)
    assert not result.reconciliation.possible_overlaps
    assert len(result.reconciliation.captures) == 3
    path = Path(__file__).resolve().parents[1] / "playbooks/csrf/setup.yaml"
    results = evaluate(load_playbook(path), snapshot_from_inventory(inventory(store, "demo", "visit")))
    assert results == tuple(d for a in result.actions for d in (a.documentation, a.test))
    assert [d.action_id for d in results] == [1, 1, 2, 2]
    assert results[0].sources == ((first, 1), (second, 1))


def test_context_and_coverage(store):
    rows = [("a", "settings", "POST"), ("a", "settings", "GET"),
            ("b", "settings", "POST"), ("a", "unknown", "GET")]
    batch = capture(store, rows)
    start_session(store, "demo", "admin", "admin", ["Save"])
    other = capture(store, rows[:1], "admin")
    assert preview_reconciliation(store, "demo", "admin").role == "admin"
    for bad in [(batch, 2), (batch, 3), (batch, 4), (other, 1)]:
        with pytest.raises(ValueError):
            map_action(store, 1, (batch, 1), bad)
        assert preview_reconciliation(store, "demo", "visit").actions[0].applicable is None
    map_action(store, 1, (batch, 1))
    map_action(store, 3)
    map_action(store, 4, (batch, 2), applicable=False)
    map_action(store, 5, (batch, 3))
    with pytest.raises(ValueError):
        map_action(store, 2, (batch, 1))
    with pytest.raises(ValueError):
        map_action(store, 6)
    result = review(store)
    assert result.outside_coverage == ("Skipped",)
    assert [a.action_id for a in result.inapplicable] == [4]
    assert [a.action_id for a in result.actions] == [1, 5]
    assert [a.note for a in result.reconciliation.missing_captures] == ["Save", "Uncaptured"]
    assert result.reconciliation.unmapped[0].route == "unlabeled"
    assert result.reconciliation.role == "member"
    assert [c.method for c in result.reconciliation.captures[:2]] == ["POST", "GET"]
    assert not result.reconciliation.possible_overlaps


def test_version_four_upgrade_preserves_existing_bindings(store):
    batch = capture(store, [("a", "settings", "POST")])
    from bountyboy.csrf import bind_action
    bind_action(store, "demo", "visit", batch, 1, "1.0")
    with store.open("demo") as db:
        db.execute("DROP TABLE review_events")
        db.execute("DROP TABLE import_issues")
        db.execute("DROP TABLE required_cases")
        db.execute("DROP TABLE supersessions")
        db.execute("DROP TABLE regression_runs")
        db.execute("DROP TABLE regression_context")
        db.execute("DROP TABLE action_links")
        db.execute("DROP TABLE action_reviews")
        db.execute("PRAGMA user_version=4")
    preview = preview_reconciliation(store, "demo", "visit")
    assert preview.unmapped[0].app_version == "1.0"
    assert review(store).actions[0].action_id is None
    reconcile_action(store, "demo", "visit", 1, applicable=True, sources=[(batch, 1)])
    assert review(store).actions[0].action_id == 1
    with store.open("demo") as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
