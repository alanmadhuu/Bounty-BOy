from http.client import HTTPConnection
from threading import Thread
from urllib.parse import urlencode

import pytest

from bountyboy.dashboard import create_server, overview
from bountyboy.history import load_run, save_run
from bountyboy.playbooks import load_playbook
from bountyboy.reports import report_data
from bountyboy.sessions import start_session
from test_history import CSRF, project


@pytest.fixture
def request_page(project):
    with create_server(project.root) as server:
        thread = Thread(target=server.serve_forever, args=(0.01,))
        thread.start()

        def get(path, status=200, headers=None, **params):
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                connection.request("GET", path + "?" + urlencode(params),
                                   headers=headers if headers is not None else {
                                       "X-Dashboard-Token": server.token})
                response = connection.getresponse()
                assert response.status == status
                assert response.getheader("Cache-Control") == "no-store"
                return response.read().decode()
            finally:
                connection.close()

        try:
            yield get
        finally:
            server.shutdown()
            thread.join()


def test_project_selection_and_saved_review(project, request_page):
    get = request_page
    project.create("other", ["https://other.test"])
    start_session(project, "other", "visit", "member", ["Other action"], [])
    start_session(project, "demo", "empty", "member", ["Skipped check"], [])
    run = save_run(project, "demo", "visit", [load_playbook(CSRF)], ["csrf"])
    data = report_data(load_run(project, "demo", run))
    before = {p: p.read_bytes() for p in project.root.rglob("*") if p.is_file()}
    assert 'value="other"' in get("/projects")
    for name in ("demo", "other"):
        assert 'value="visit"' in get("/sessions", project=name)
    assert get("/runs", project="other", session="visit") == ""
    assert get("/runs", project="demo", session="empty") == ""
    choices = get("/runs", project="demo", session="visit")
    assert run in choices and run[:8] + "</option>" in choices
    body = get("/review", project="demo", session="visit", run=run)
    assert run in body and "Save settings" in body and "Billing" in body
    assert "PRIVATE_SAMPLE" not in body and "Other action" not in body
    for status, count in data["counts"].items():
        assert f"<span>{status.capitalize()}</span><strong>{count}</strong>" in body
    for title, key in (("Review items", "review_items"), ("Confirmed findings", "confirmed_findings")):
        assert f"<span>{title}</span><strong>{data[key]}</strong>" in body
    get("/review", 404, project="other", session="visit", run=run)
    get("/review", 404, project="demo", session="empty", run=run)
    get("/review", 404, project="demo", session="visit", run="0" * 32)
    assert before == {p: p.read_bytes() for p in project.root.rglob("*") if p.is_file()}


def test_missing_snapshot(project, request_page):
    run = save_run(project, "demo", "visit", [load_playbook(CSRF)], ["csrf"])
    import sqlite3
    with sqlite3.connect(project.root / "demo/project.db") as db:
        db.execute("PRAGMA foreign_keys=OFF")
        db.execute("DELETE FROM review_snapshots")
    body = request_page("/review", 409, project="demo", session="visit", run=run)
    assert "Damaged archive" in body


def test_access_and_assets(request_page):
    get = request_page
    assert 'id="project"' in get("/")
    assert "generation" in get("/dashboard.js")
    assert ".selectors" in get("/dashboard.css")
    get("/projects", 403, headers={})
    get("/projects", 403, headers={"Origin": "https://example.test"})
    get("/sessions", 404, project="../demo")
    get("/runs", 404, project="demo", session="unknown")


def test_escaped_action(project):
    run = save_run(project, "demo", "visit", [load_playbook(CSRF)], ["csrf"])
    data = report_data(load_run(project, "demo", run))
    data["manual_actions"][0]["note"] = "<b>Review</b>"
    assert "&lt;b&gt;Review&lt;/b&gt;" in overview(data)
