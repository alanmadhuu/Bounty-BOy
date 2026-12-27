import json
import socket

import pytest

from bountyboy import cli, csrf_lab


def test_bundled_lab(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(socket, "socket", lambda *a, **kw: pytest.fail("Unexpected network access"))
    root = tmp_path / "projects"
    args = ["--root", str(root), "csrf-lab"]
    assert cli.main(args + ["--json"]) == 0
    raw = capsys.readouterr().out
    data = json.loads(raw)
    assert [(r["path"], r["status"], r["positions"]) for r in data["capture"]] == [
        ("/settings", 200, [1, 3]), ("/redirect", 302, [2])]
    assert all(r["checks"] == {"CSRF-001": "UNKNOWN", "CSRF-002": "UNKNOWN"} for r in data["capture"])
    assert data["simulation"]["checks"] == {"CSRF-001": "UNKNOWN", "CSRF-002": "FALSE"}
    assert data["simulation"]["protected"]["CSRF-002"] == "TRUE"
    assert cli.main(args) == 0
    output = capsys.readouterr().out
    assert "Separate simulation" in output
    assert "demo-token" not in raw + output and "demo=1" not in raw + output
    assert not root.exists()
    for value in ("demo-session-value", "demo-form-value"):
        assert value not in raw + output
    assert output.count("FLAG POST") == 2
    assert "PASS POST /lab/protected/theme" in output


def test_changed_fixture_rejected(tmp_path, monkeypatch):
    other = tmp_path / "changed.xml"
    other.write_bytes(b"<items/>")
    monkeypatch.setattr(csrf_lab, "FIXTURE", other)
    with pytest.raises(ValueError, match="original bundled"):
        csrf_lab.exercise()


def test_capture_observations_are_separate_from_behavior():
    settings, redirect = csrf_lab.exercise()["capture"]
    assert settings["markers"] == {
        "REQUEST-SESSION": "FALSE", "REQUEST-TOKEN": "FALSE",
        "USER-CHANGE": "UNKNOWN", "COOKIE-IDENTITY": "UNKNOWN", "UNPREDICTABLE": "UNKNOWN",
        "SAMESITE": "UNKNOWN", "FETCH-SITE": "FALSE", "ORIGIN": "FALSE", "REFERER": "FALSE",
        "TOKEN-FIELD": "FALSE", "TOKEN-HEADER": "FALSE",
        "RESPONSE-SESSION": "FALSE", "RESPONSE-TOKEN": "TRUE", "CSRF-002": "UNKNOWN",
    }
    assert redirect["markers"] == {**settings["markers"], "RESPONSE-TOKEN": "FALSE"}


@pytest.mark.parametrize("name,token,flag", [
    ("header", "TRUE", False), ("context", "FALSE", False),
    ("protected", "TRUE", False), ("unprotected", "FALSE", True), ("ignored", "TRUE", True),
])
def test_form_behavior(name, token, flag):
    cases = csrf_lab.exercise()["cases"]
    case, = [row for row in cases if row["path"] == f"/lab/{name}/theme"]
    assert case["flagged"] is flag
    assert case["checks"]["CSRF-002"] == ("FALSE" if flag else "TRUE")
    for direction in ("REQUEST", "RESPONSE"):
        assert case["checks"][f"{direction}-SESSION"] == "TRUE"
        assert case["checks"][f"{direction}-TOKEN"] == token


def test_lab_context_and_marker_parity():
    protected, unprotected, ignored, header, context = csrf_lab.exercise()["cases"]
    assert {case["same_site"] for case in (protected, unprotected, header)} == {"Strict", "Lax", "None"}
    assert header["checks"]["TOKEN-HEADER"] == "TRUE"
    assert protected["checks"]["TOKEN-FIELD"] == "TRUE"
    for left, right in ((protected, ignored), (context, unprotected)):
        assert left["flagged"] is False and right["flagged"] is True
        assert left["checks"] == {**right["checks"], "CSRF-002": "TRUE"}
    for case in (protected, unprotected, ignored, header, context):
        assert case["regression"]["normal_saved"] and not case["regression"]["anonymous_saved"]
        assert case["regression"]["missing_saved"] == case["regression"]["incorrect_saved"] == case["flagged"]
        assert case["checks"]["UNPREDICTABLE"] == "FALSE"
        for key in ("ORIGIN", "REFERER", "FETCH-SITE", "COOKIE-IDENTITY", "USER-CHANGE"):
            assert case["checks"][key] == "TRUE"
