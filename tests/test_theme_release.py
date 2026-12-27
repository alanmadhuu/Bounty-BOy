import json
import pytest

from bountyboy import library, theme_release as release


def test_release_and_retirement(tmp_path):
    db = tmp_path / "library.db"
    folder = release.FOLDER
    assert release.release()["rule_approval"] is None
    library.register(db, folder / "theme-knowledge.yaml")
    with pytest.raises(ValueError, match="unapproved"):
        release.release(db)
    library.publish(db, folder / "theme.yaml", "theme-review", 1, "fixture reviewer")
    approved = release.release(db)
    assert approved["rule_approval"]["reviewer"] == "fixture reviewer"
    assert approved["sha256"] == release.release()["sha256"]
    library.retire(db, "csrf-theme", 3)
    with pytest.raises(ValueError, match="retired"):
        release.release(db)


def test_changed_rule(tmp_path):
    db = tmp_path / "library.db"
    folder = release.FOLDER
    library.register(db, folder / "theme-knowledge.yaml")
    draft = tmp_path / "changed.yaml"
    draft.write_text((folder / "theme.yaml").read_text().replace("The GET", "This GET"))
    library.publish(db, draft, "theme-review", 1, "fixture reviewer")
    with pytest.raises(ValueError, match="differs"):
        release.release(db)


def test_archives():
    folder = release.FOLDER.parents[1] / "release-check-20261226/dashboard"
    pairs = [(folder / "theme-phase1-125244.xml", folder / "theme-phase2-125244.json"),
             (folder / "studio-140411.xml", folder / "studio-140411.json")]
    if not all(path.is_file() for pair in pairs for path in pair):
        pytest.skip("Private lab archives unavailable")
    sessions = release.check(pairs)["sessions"]
    assert [len(s["report"]["post_assessments"]) for s in sessions] == [8, 4]
    with pytest.raises(ValueError, match="differs"):
        release.check([(pairs[0][0], pairs[1][1])])


def test_changed_reason(tmp_path):
    xml = tmp_path / "test.xml"
    xml.write_text("<items><item><url>http://127.0.0.1:39182/demo</url><path>/demo</path>"
                   "<method>POST</method><status>200</status></item></items>")
    archive = tmp_path / "archive.json"
    report = release.theme_lab.grouped_review(xml, include_evidence=True)
    archive.write_text(json.dumps(report))
    assert release.check([(xml, archive)])["sessions"][0]["report"] == json.loads(archive.read_text())
    report["post_assessments"][0]["why"] = "changed"
    archive.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="differs"):
        release.check([(xml, archive)])


def test_matrix_against_archived_sessions():
    folder = release.FOLDER.parents[1] / "release-check-20261226/dashboard"
    pairs = [(folder / "theme-phase1-125244.xml", folder / "theme-phase2-125244.json"),
             (folder / "studio-140411.xml", folder / "studio-140411.json")]
    if not all(path.is_file() for pair in pairs for path in pair):
        pytest.skip("Private lab archives unavailable")
    result = release.check(pairs, matrix=True)
    theme, studio = [session["matrix"] for session in result["sessions"]]
    assert theme["sha256"] != studio["sha256"]
    assert theme["skipped"] == [1, 13] and not studio["skipped"]
    for session, (_, archive) in zip(result["sessions"], pairs):
        baseline = json.loads(archive.read_bytes())
        matrix = session["matrix"]
        assert matrix["columns"] == baseline["profile"]["observations"]
        assert matrix["sha256"] == baseline["evidence"]["sha256"]
        assert len(matrix["rows"]) == len(baseline["post_assessments"])
        for row, saved in zip(matrix["rows"], baseline["post_assessments"]):
            assert saved.items() <= row.items()
            assert row["enforcement"] == row["documented_requirement"] == "UNKNOWN"
    by_post = {r["post"]: r for r in theme["rows"]}
    assert by_post[12]["repeat_of"] == 11
    assert by_post[14]["differs_from"] == 5
    assert by_post[15]["missing_observations"] == theme["columns"]
    assert by_post[3]["observations"]["TOKEN-FIELD"] == "TRUE"
    assert by_post[5]["observations"]["TOKEN-FIELD"] == "FALSE"
    rendered = release.markdown(result)
    assert "Repeat of 11" in rendered and "Differs from 5" in rendered
    assert theme["sha256"] in rendered and studio["sha256"] in rendered
    with pytest.raises(ValueError, match="differs"):
        release.check([(pairs[1][0], pairs[0][1])], matrix=True)


def test_matrix_missing_and_unpaired(tmp_path):
    xml = tmp_path / "missing.xml"
    xml.write_text("<items>" + "".join(
        f"<item><url>http://127.0.0.1:39182/{key}</url><path>/{key}</path>"
        f"<method>{key}</method><status>200</status></item>" for key in ("GET", "POST")
    ) + "</items>")
    archive = tmp_path / "missing.json"
    report = release.theme_lab.grouped_review(xml, include_evidence=True)
    archive.write_text(json.dumps(report))
    result = release.check([(xml, archive)], matrix=True)
    data = result["sessions"][0]["matrix"]
    assert data["unpaired_routes"] == {"/GET": {"GET": [1]}}
    assert data["rows"][0]["get"] is None
    assert data["rows"][0]["missing_observations"] == data["columns"]
    assert "no POST" in release.markdown(result)
    assert "matrix" not in release.check([(xml, archive)])["sessions"][0]
