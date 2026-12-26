import sqlite3

import pytest

from bountyboy.knowledge import add_evidence, inventory
from bountyboy.sessions import preview_burp, save_preview, start_session
from bountyboy.storage import ProjectStore


@pytest.fixture
def project(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    store.create("demo", ["https://demo.test"])
    for session in ("first", "second"):
        start_session(store, "demo", session, "member", ["Settings"], ["Billing"])
    source = tmp_path / "history.xml"
    source.write_text("""<items>
        <item><url>https://other.test/</url></item>
        <item><url>https://demo.test/settings</url><method>GET</method>
        <response>body</response><status>200</status></item>
        <item><url>https://demo.test/other</url><method>GET</method></item>
    </items>""")
    return store, source


def test_history(project):
    store, source = project
    first = save_preview(store, preview_burp(store, "demo", "first", source))
    assert save_preview(store, preview_burp(store, "demo", "first", source)) == first
    second = save_preview(store, preview_burp(store, "demo", "second", source))
    assert second != first
    for note in ("Documented", "Reviewed"):
        add_evidence(store, "demo", "first", first, 2, "csrf", "local-test", note)
    with pytest.raises(ValueError):
        add_evidence(store, "demo", "second", first, 2, "csrf", "local-test", "Wrong session")
    with pytest.raises(sqlite3.IntegrityError):
        add_evidence(store, "demo", "first", first, 1, "csrf", "local-test", "Excluded")
    data = inventory(ProjectStore(store.root), "demo", "first")
    assert data["project"] == "demo" and data["session"]["session_id"] == "first"
    assert data["unvisited"] == ["Billing"]
    assert len(data["imports"]) == 1
    complete, incomplete = data["observations"]
    assert (complete["import_id"], complete["position"]) == (first, 2)
    assert [item["summary"] for item in complete["evidence"]] == ["Documented", "Reviewed"]
    assert not complete["incomplete"] and incomplete["incomplete"]
    assert incomplete["fields"]["status"] == "omitted"
    assert complete["fields"]["status"] == "collected"
    assert complete["fields"]["raw_bodies"] == "redacted"
    later = inventory(store, "demo", "second")
    assert later["imports"][0]["digest"] == data["imports"][0]["digest"]
    assert len(later["observations"]) == 2
    assert not later["observations"][0]["evidence"]


def test_changed_preview_cannot_silently_reuse_existing_import(project):
    store, source = project
    first = preview_burp(store, "demo", "first", source, {"/settings": "settings"})
    save_preview(store, first)
    revised = preview_burp(store, "demo", "first", source, {"/settings": "account"})
    with pytest.raises(ValueError, match="different results"):
        save_preview(store, revised)
    data = inventory(store, "demo", "first")
    assert len(data["imports"]) == 1
    assert data["observations"][0]["route"] == "settings"


def test_rollback(project):
    store, source = project
    inventory(store, "demo", "first")
    with store.open("demo") as db:
        db.execute("""CREATE TRIGGER interrupt BEFORE INSERT ON records
                      WHEN NEW.position=3 BEGIN SELECT RAISE(ABORT, 'interrupted'); END""")
    preview = preview_burp(store, "demo", "first", source)
    with pytest.raises(sqlite3.IntegrityError, match="interrupted"):
        save_preview(store, preview)
    with store.open("demo") as db:
        for table in ("imports", "sources", "records"):
            assert db.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)
        db.execute("DROP TRIGGER interrupt")
    save_preview(store, preview)
    assert len(inventory(store, "demo", "first")["observations"]) == 2


def test_legacy_import(project):
    store, _ = project
    with store.open("demo") as db:
        db.execute("INSERT INTO imports VALUES (7, 'first', 0, 0)")
        db.execute("INSERT INTO records VALUES (7, 4, 'https://demo.test', 'GET', 'home', 200)")
    data = inventory(store, "demo", "first")
    assert data["imports"][0]["digest"] is None
    assert data["observations"][0]["position"] == 4
    assert data["observations"][0]["fields"]["route"] == "collected"
