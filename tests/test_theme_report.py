import json
from pathlib import Path

import pytest

from bountyboy import theme_checkpoint as cp, theme_report as reports


@pytest.fixture
def review(tmp_path):
    session = dict(capture="a" * 64, bundle="b" * 64, source="example.xml", questions=[], skipped=[],
                   posts=[dict(post=2, get=1, route="/example", state="pending", history=[],
                               status="200", review="TRUE", enforcement="UNKNOWN", why="Example",
                               repeat_of=None, differs_from=None)])
    scope = cp.context(session, "demo", "v1", "user", "lab", "reviewer")
    path = tmp_path / "journal.db"
    cp.start(path, scope)
    return path, scope, session


@pytest.mark.parametrize("verdict", cp.VERDICTS)
def test_manual_verdict(review, tmp_path, verdict):
    old = tmp_path / "old.json"
    initial = reports.report([cp.journal(*review)])
    old.write_text(json.dumps(initial))
    change = dict(post=2, state="completed", reason="Manual | review", request="one",
                  verdict=verdict, limitations="Only this build")
    if verdict == "CONFIRMED_VULNERABLE":
        with pytest.raises(ValueError, match="verified project"):
            cp.journal(*review, **change)
        assert reports.report([cp.journal(*review)]) == initial
        return
    for _ in range(2):
        cp.journal(*review, **change)
    saved = cp.journal(*review)
    data = reports.report([saved], old)
    assert data["changes"][0]["events_added"] == 1
    assert data["summary"]["reviewer_verdicts"] == 1
    assert data["summary"]["matches"] == 1
    row = data["sessions"][0]["posts"][0]
    assert row["verdict"] == verdict and row["enforcement"] == "UNKNOWN"
    md = reports.markdown(data)
    assert "Only this build" in md and "reviewer" in md and r"Manual \| review" in md
    assert verdict in md.replace("\\_", "_")
    assert json.loads(old.read_bytes()) == initial
    with pytest.raises(ValueError, match="transition"):
        cp.journal(*review, **dict(change, request="two"))


@pytest.mark.parametrize("key,value", [("capture", "wrong"), ("bundle", "changed"), ("scope", {})])
def test_mismatched_report(review, tmp_path, key, value):
    saved = cp.journal(*review)
    path = tmp_path / "other.json"
    path.write_text(json.dumps({"sessions": [dict(saved, **{key: value})]}))
    with pytest.raises(ValueError):
        reports.report([saved], path)


def test_conflicting_checkpoint(review, tmp_path):
    saved = cp.journal(*review, post=2, state="paused", request="one", reason="Missing result")
    prior = reports.report([saved])
    prior["sessions"][0]["posts"][0]["history"][0]["reason"] = "Different"
    path = tmp_path / "conflict.json"
    path.write_text(json.dumps(prior))
    with pytest.raises(ValueError, match="history"):
        reports.report([cp.journal(*review)], path)
    with pytest.raises(ValueError, match="Duplicate"):
        reports.report([saved, saved])


def test_two_exports():
    folder = Path(__file__).resolve().parents[1] / "release-check-20261226/dashboard"
    pairs = [(folder / "theme-phase1-125244.xml", folder / "theme-phase2-125244.json"),
             (folder / "studio-140411.xml", folder / "studio-140411.json")]
    old = folder / "phase5-preview.json"
    if not old.exists() or not all(p.exists() for pair in pairs for p in pair):
        pytest.skip("Private captures unavailable")
    sessions = cp.preview(pairs)
    result = reports.report(sessions, old)
    assert not result["changes"]
    assert result["summary"] == dict(captures=2, posts=12, matches=5, matched_routes=4,
                                     outside_rule=6, unknown=1, reviewer_verdicts=0)
    md = reports.markdown(result)
    for session in result["sessions"]:
        assert session["capture"] in md
        assert all(r["verdict"] is None and r["route"] in md for r in session["posts"])
