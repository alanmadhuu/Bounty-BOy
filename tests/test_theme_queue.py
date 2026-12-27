import json
from pathlib import Path

import pytest

from bountyboy import theme_checkpoint as cp, theme_report


@pytest.fixture
def lab(tmp_path):
    session = dict(source="sample.xml", capture="a" * 64, bundle="b" * 64, questions=[], skipped=[],
                   posts=[dict(post=i, get=i-1, state="pending", history=[], route="/demo",
                               status="200", review="FALSE", enforcement="UNKNOWN", why="Example",
                               repeat_of=None, differs_from=None) for i in (2, 4)])
    path = tmp_path / "sample.db"
    scope = cp.context(session, "demo", "v1", "user", "lab", "owner")
    cp.start(path, scope)
    return path, scope, session


def read(lab):
    return cp.queue([cp.journal(*lab)])["sessions"][0]


def test_restart_pause_resume_finish(lab):
    assert read(lab)["next_post"] == 2
    for post in (2, 4):
        cp.journal(*lab, post=post, state="paused", reason="Await build", request=f"pause{post}")
    waiting = read(lab)
    assert waiting["status"] == "paused" and waiting["next_post"] is None
    assert waiting["paused_posts"] == [2, 4]
    for post in (2, 4):
        cp.journal(*lab, post=post, state="pending", reason="Resume", request=f"resume{post}")
    assert read(lab)["next_post"] == 4
    for _ in range(2):
        cp.journal(*lab, post=4, state="completed", reason="Fixture", request="done",
                   verdict="INCONCLUSIVE", limitations="Sample only")
    assert read(lab)["next_post"] == 2
    cp.journal(*lab, post=2, state="cancelled", reason="Stop", request="stop")
    done = read(lab)
    assert done["status"] == "finished" and done["next_post"] is None
    assert done["counts"]["cancelled"] == done["counts"]["completed"] == 1
    assert len(done["posts"][1]["history"]) == 3


def test_close_is_terminal(lab, tmp_path):
    original = tmp_path / "before.json"
    original.write_text(json.dumps(theme_report.report([cp.journal(*lab)])))
    for _ in range(2):
        cp.journal(*lab, state="closed", reason="End session", request="close")
    final = read(lab)
    assert final["status"] == "closed" and final["next_post"] is None
    assert final["outstanding"] == 2
    with pytest.raises(ValueError, match="closed"):
        cp.journal(*lab, post=2, state="paused", reason="Pause", request="later")
    with pytest.raises(ValueError):
        cp.journal(lab[0], dict(lab[1], project="other"), lab[2])
    assert final == read(lab)
    report = theme_report.report([cp.journal(*lab)], original)
    assert len(report["changes"]) == 1
    assert "End session" in theme_report.markdown(report)
    fresh = tmp_path / "fresh.db"
    cp.start(fresh, lab[1])
    assert read((fresh, *lab[1:]))["status"] == "active"
    assert read(lab) == final


def test_evidence_offer(lab, tmp_path):
    result = dict(run_id="run", case_id="case", origin="local_suite", build="v1", role="user",
                  environment="lab", executed_at="2025-01-01T00:00:00Z", output_ref="output",
                  app_version="v1", outcome="pass", summary="Fixture only")
    path = tmp_path / "output.json"
    path.write_text(json.dumps(dict(project="demo", capture=lab[2]["capture"], post=4, result=result)))
    cp.journal(*lab, post=4, state="attached", reason="Fixture", request="add", result=path)
    queue = read(lab)
    assert queue["next_post"] == 4 and queue["fresh_review"]
    assert queue["posts"][1]["enforcement"] == "UNKNOWN"


def test_actual_queue():
    folder = Path(__file__).resolve().parents[1] / "release-check-20261226/dashboard"
    pairs = [(folder / "theme-phase1-125244.xml", folder / "theme-phase2-125244.json"),
             (folder / "studio-140411.xml", folder / "studio-140411.json")]
    old = folder / "phase6-report.json"
    if not old.exists() or not all(p.exists() for pair in pairs for p in pair):
        pytest.skip("Private lab captures unavailable")
    sessions = cp.preview(pairs)
    queues = cp.queue(sessions)["sessions"]
    assert [q["outstanding"] for q in queues] == [8, 4]
    assert theme_report.report(sessions, old)["changes"] == []
    for q, saved in zip(queues, json.loads(old.read_bytes())["sessions"]):
        assert [dict(row, verdict=None) for row in q["posts"]] == saved["posts"]
    with pytest.raises(ValueError, match="Duplicate"):
        cp.queue(sessions * 2)
