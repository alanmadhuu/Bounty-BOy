import shutil
import sqlite3

import pytest

from bountyboy.storage import ProjectStore


@pytest.fixture
def store(tmp_path):
    store = ProjectStore(tmp_path)
    store.create("alpha", ["https://EXAMPLE.test:443/", "https://example.test"])
    store.create("beta", ["http://localhost:8080"])
    return store


def test_isolation(store):
    for name in ("alpha", "beta"):
        with store.open(name) as db:
            db.execute("INSERT INTO sessions VALUES ('demo')")
    beta = store.root / "beta"
    original = (beta / "project.db").read_bytes()
    with store.open("alpha") as db:
        assert db.execute("SELECT * FROM origins").fetchall() == [("https://example.test",)]
        db.execute("INSERT INTO sessions VALUES ('extra')")
    store.migrate("alpha", 2, ["ALTER TABLE sessions ADD COLUMN notes TEXT"])
    report = store.export_report("alpha", "review", "hello")
    assert report.read_text() == "hello"
    assert (beta / "project.db").read_bytes() == original
    assert not list((beta / "reports").iterdir())
    for name, count, version in [("alpha", 2, 2), ("beta", 1, 1)]:
        with store.open(name) as db:
            assert db.execute("SELECT count(*) FROM sessions").fetchone() == (count,)
            assert db.execute("PRAGMA user_version").fetchone() == (version,)
        assert (store.root / name / "evidence").is_dir()


def test_interruption(store):
    def interrupted():
        yield "CREATE TABLE temporary_data (id INTEGER)"
        yield "INSERT INTO sessions VALUES ('demo')"
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        store.migrate("alpha", 2, interrupted())
    with store.open("alpha") as db:
        assert db.execute("PRAGMA user_version").fetchone() == (1,)
        assert not db.execute("SELECT * FROM sessions").fetchall()
        assert not db.execute("SELECT * FROM sqlite_master WHERE name='temporary_data'").fetchall()


def test_mismatch(store):
    shutil.copyfile(store.root / "beta/project.db", store.root / "alpha/project.db")
    with pytest.raises(ValueError, match="mismatch"):
        store.export_report("alpha", "review", "hello")
    assert not list((store.root / "alpha/reports").iterdir())


@pytest.mark.parametrize("name", ["", "..", "../beta", "a/b", "a\\b", "C:drive", "con", "A"])
def test_invalid_paths(store, name):
    with pytest.raises(ValueError):
        store.create(name, ["https://example.test"])
    with pytest.raises(ValueError):
        store.export_report("alpha", name, "hello")


def test_missing_and_duplicate(store):
    with pytest.raises(sqlite3.OperationalError):
        with store.open("missing"):
            pass
    assert not (store.root / "missing").exists()
    with pytest.raises(FileExistsError):
        store.create("alpha", ["https://example.test"])


@pytest.mark.parametrize("origin", [
    "ftp://host", "https://host/path", "https://user@host", "http://host:99999",
    "http://bad|host", "https://bad..host", "http://host<invalid>",
])
def test_invalid_origin(store, origin):
    with pytest.raises(ValueError):
        store.create("new", [origin])
    assert not (store.root / "new").exists()
