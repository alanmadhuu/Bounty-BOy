from datetime import datetime
import sqlite3

import pytest

from bountyboy.sessions import preview_burp, read_session, save_preview, start_session
from bountyboy.storage import ProjectStore


@pytest.fixture
def store(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    store.create("demo", ["http://localhost:8000"])
    start_session(store, "demo", "visit", "member", ["Opened settings"], ["Billing"])
    return store


def test_session(store):
    session = read_session(ProjectStore(store.root), "demo", "visit")
    assert datetime.fromisoformat(session.pop("started_at")).utcoffset().total_seconds() == 0
    assert session == dict(id="visit", role="member", actions=["Opened settings"],
                           skipped=["Billing"])
    with pytest.raises(sqlite3.IntegrityError):
        start_session(store, "demo", "visit", "admin")
    assert read_session(store, "demo", "visit")["role"] == "member"


def test_preview_and_save(store, tmp_path, capsys, caplog):
    source = tmp_path / "history.xml"
    source.write_text("""<items burpVersion="demo">
    <item><url>http://localhost:8000/settings?q=SECRET</url><method>GET</method>
    <request>Authorization: SECRET
    Cookie: session=SECRET

    SECRET</request><status>200</status><response>SECRET</response></item>
    <item><url>http://localhost:8000/SECRET</url><method>POST</method>
    <response/></item>
    <item><url>http://localhost:8001/SECRET</url></item>
    <item><url>http://user:SECRET@localhost:8000/</url></item>
    <item><url>http://localhost:8000/</url><method>SECRET</method></item>
    </items>""")
    folder = store.root / "demo"
    before = (folder / "project.db").read_bytes()
    preview = preview_burp(store, "demo", "visit", source, {"/settings": "settings"})
    assert (preview.total, preview.accepted, preview.excluded, preview.unreadable) == (5, 2, 1, 2)
    assert (folder / "project.db").read_bytes() == before
    assert "SECRET" not in repr(preview)
    assert not list((folder / "reports").iterdir())
    save_preview(store, preview)
    with store.open("demo") as db:
        assert db.execute("SELECT position, route, status FROM records").fetchall() == [
            (1, "settings", 200), (2, "unlabeled", None)]
        db.execute("DELETE FROM origins")
    with pytest.raises(ValueError, match="scope"):
        save_preview(store, preview)
    store.export_report("demo", "preview", repr(preview))
    assert all(b"SECRET" not in path.read_bytes() for path in folder.rglob("*") if path.is_file())
    assert "SECRET" not in caplog.text + str(capsys.readouterr())


@pytest.mark.parametrize("content", ["", "SECRET", "<items>SECRET", "<other/>",
                                     '<!DOCTYPE items [<!ENTITY x "SECRET">]><items/>'])
def test_bad_export(store, tmp_path, content):
    source = tmp_path / "bad.xml"
    source.write_text(content)
    db = store.root / "demo/project.db"
    before = db.read_bytes()
    with pytest.raises(ValueError, match="Burp XML") as error:
        preview_burp(store, "demo", "visit", source)
    assert "SECRET" not in str(error.value)
    assert db.read_bytes() == before


def test_empty_history(store, tmp_path):
    source = tmp_path / "empty.xml"
    source.write_text("<items/>")
    assert preview_burp(store, "demo", "visit", source).total == 0
