import json
from pathlib import Path
import sqlite3
import pytest

from bountyboy import theme_checkpoint as cp


@pytest.fixture
def setup(tmp_path):
    session = {"capture": "a" * 64, "bundle": "b" * 64,
               "posts": [{"post": 2, "state": "pending", "enforcement": "UNKNOWN"}]}
    scope = cp.context(session, "demo", "v1", "user", "lab", "reviewer")
    path = tmp_path / "local.db"
    cp.start(path, scope)
    return path, scope, session


def test_history(setup):
    path, scope, session = setup
    event = dict(post=2, state="paused", reason="Which build?", request="first")
    cp.journal(*setup, **event)
    cp.journal(*setup, **event)
    assert len(cp.journal(*setup)["posts"][0]["history"]) == 1
    with pytest.raises(ValueError):
        cp.journal(*setup, **dict(event, reason="different"))
    for key in scope:
        with pytest.raises(ValueError):
            cp.journal(path, {**scope, key: "other"}, session, **event)
    with pytest.raises(FileExistsError):
        cp.start(path, scope)
    cp.journal(*setup, **dict(event, state="pending", request="resume"))
    cp.journal(*setup, **dict(event, state="cancelled", request="cancel"))
    with pytest.raises(ValueError):
        cp.journal(*setup, **dict(event, request="again"))
    assert len(cp.journal(*setup)["posts"][0]["history"]) == 3


def test_results(setup, tmp_path):
    path, scope, session = setup
    result = dict(run_id="run", case_id="case", origin="local_suite", build="v1", role="user",
                  environment="lab", executed_at="2025-01-01T00:00:00Z", output_ref="output",
                  app_version="v1", outcome="pass", summary="Fixture check")
    data = dict(project="demo", capture=session["capture"], post=2, result=result)
    output = tmp_path / "test.json"
    change = dict(post=2, state="attached", reason="Fixture only", request="add", result=output)
    for invalid in [dict(data, project="other"), dict(data, post=3), dict(data, capture="other"),
                    *[dict(data, result={**result, key: value}) for key, value in
                      [("role", "other"), ("environment", "other"), ("build", "v2"),
                       ("origin", "synthetic"), ("summary", "Cookie: secret")]]]:
        output.write_text(json.dumps(invalid))
        with pytest.raises(ValueError):
            cp.journal(*setup, **change)
    assert not cp.journal(*setup)["posts"][0]["history"]
    output.write_text(json.dumps(data))
    cp.journal(*setup, **change)
    cp.journal(*setup, **change)
    with pytest.raises(sqlite3.IntegrityError):
        cp.journal(*setup, **dict(change, request="duplicate"))
    row = cp.journal(*setup)["posts"][0]
    assert len(row["history"]) == 1 and row["enforcement"] == "UNKNOWN"


def test_archived_checkpoints(tmp_path):
    folder = Path(__file__).resolve().parents[1] / "release-check-20261226/dashboard"
    pairs = [(folder / "theme-phase1-125244.xml", folder / "theme-phase2-125244.json"),
             (folder / "studio-140411.xml", folder / "studio-140411.json")]
    if not all(p.is_file() for pair in pairs for p in pair):
        pytest.skip("Private captures unavailable")
    sessions = cp.preview(pairs)
    for i, session in enumerate(sessions):
        scope = cp.context(session, "demo", "v1", "user", "lab", "reviewer")
        db = tmp_path / f"lab{i}.db"
        cp.start(db, scope)
        index = session["posts"][0]["post"]
        change = dict(post=index, request="skip", state="skipped", reason="Fixture exercise")
        cp.journal(db, scope, session, **change)
        replay = cp.preview([pairs[i]])[0]
        saved = cp.journal(db, scope, replay)
        assert saved["posts"][0]["state"] == "skipped"
        assert all(row["state"] == "pending" for row in saved["posts"][1:])
        assert replay == session
        with pytest.raises(ValueError):
            cp.journal(db, scope, sessions[1-i])
