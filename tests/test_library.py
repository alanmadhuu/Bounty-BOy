import json
from pathlib import Path

import pytest

from bountyboy import cli, library
from bountyboy.history import load_run, replay_run
from bountyboy.storage import ProjectStore

ROOT = Path(__file__).resolve().parents[1]
BOOK = ROOT / "playbooks/csrf/setup.yaml"
DRAFT = ROOT / "playbooks/csrf/knowledge.yaml"


def test_shared_library(tmp_path, capsys, monkeypatch):
    root = tmp_path / "projects"
    path = tmp_path / "knowledge.db"
    draft = tmp_path / "draft.yaml"
    draft.write_bytes(DRAFT.read_bytes())

    def call(*args):
        assert cli.main(["--root", str(root), *map(str, args)]) == 0
        return capsys.readouterr().out

    call("register", path, draft)
    with pytest.raises(ValueError, match="Duplicate"):
        library.register(path, draft)
    with pytest.raises(ValueError, match="Unknown"):
        library.publish(path, BOOK, "csrf-control", 2, "reviewer")
    with pytest.raises(ValueError, match="unapproved"):
        library.published(path, "csrf", 2)
    call("publish", path, BOOK, "csrf-control", 1, "reviewer")
    store = ProjectStore(root)
    runs = {}
    for name, role in (("alpha", "member"), ("beta", "admin")):
        call("create", name, "http://127.0.0.1:39078")
        args = (name, "visit")
        call("session", *args, "--role", role, "--action", "Settings")
        call("import", *args, ROOT / "tests/burp-demo.xml", "--route", "/settings=settings",
             "--route", "/redirect=redirect", "--save")
        call("map", *args, 1, "--source", "1/1", "--source", "1/3", "--version", "2.0")
        if name == "alpha":
            call("document", *args, "1/1", "spec", "Local control")
        result = json.loads(call("review", *args, "--published", path, "csrf", 2).split("\n", 1)[1])
        runs[name] = result["run_id"]
        matrix = json.loads(call("matrix", *args, runs[name], "--json"))
        assert matrix["role"] == role
        check = matrix["playbooks"][0]["rows"][0]["checks"]["CSRF-001"]
        assert check["result"] == ("TRUE" if name == "alpha" else "UNKNOWN")
        assert check["required_evidence"].startswith("Documentation")
    args = ("alpha", "visit", runs["alpha"])
    work = ("csrf/1/CSRF-002", "reviewer")
    assert "pending" in call("queue", *args, "reviewer")
    pause = ("checkpoint", *args, *work, "paused", "Waiting for a result", "request1")
    call(*pause)
    call(*pause)
    assert "paused" in call("queue", *args, "reviewer")
    call("checkpoint", *args, *work, "pending", "Continue", "request2")
    call("checkpoint", *args, *work, "completed", "Missing result", "request3",
         "--verdict", "INCONCLUSIVE")
    saved = load_run(store, "alpha", runs["alpha"])
    assert len(next(task for task in saved.tasks if task["task"] == work[0])["events"]) == 3
    from bountyboy.reports import report_documents
    for document in report_documents(saved).values():
        assert "INCONCLUSIVE" in document
    draft.write_text(DRAFT.read_text().replace("version: 1", "version: 2"))
    call("register", path, draft)
    revision = tmp_path / "revision.yaml"
    revision.write_text(BOOK.read_text().replace("version: 2", "version: 3"))
    call("publish", path, revision, "csrf-control", 2, "reviewer")
    assert library.published(path, "csrf", 3).version == 3
    revised = json.loads(call("review", "alpha", "visit", "--published", path, "csrf", 3).split("\n", 1)[1])
    assert load_run(store, "alpha", revised["run_id"]).policies[0]["publication"]["knowledge"]["version"] == 2
    call("retire-control", path, "csrf-control", 2)
    with pytest.raises(ValueError, match="retired"):
        library.published(path, "csrf", 3)
    draft.write_text("invalid")
    call("retire", path, "csrf", 2)
    with pytest.raises(ValueError, match="retired"):
        library.published(path, "csrf", 2)
    for name, run_id in runs.items():
        saved = load_run(store, name, run_id)
        assert saved.policies[0]["publication"]["knowledge"]["version"] == 1
        assert saved.policies[0]["publication"]["reviewer"] == "reviewer"
        replay_run(store, name, run_id)
    assert "Local control" not in str(load_run(store, "beta", runs["beta"]))
    assert b"Local control" not in path.read_bytes()


@pytest.mark.parametrize("target", ["missing.md", "DEVELOPMENT_PLAN.md#missing", "../outside.md"])
def test_invalid_citation(tmp_path, target):
    draft = tmp_path / "draft.yaml"
    draft.write_text(DRAFT.read_text().replace("DEVELOPMENT_PLAN.md#6-csrf-control-review", target))
    with pytest.raises(ValueError, match="citation"):
        library.register(tmp_path / "library.db", draft)


def test_missing_citations(tmp_path):
    draft = tmp_path / "draft.yaml"
    draft.write_text(DRAFT.read_text().replace("citations:", "missing:"))
    with pytest.raises(ValueError, match="unknown field"):
        library.register(tmp_path / "library.db", draft)
