import json
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

import pytest

from bountyboy.history import add_review_note, load_run, rerun_on_snapshot, save_run
from bountyboy.playbooks import load_playbook
from bountyboy.regression import write_suite_output
from bountyboy.reports import report_data
from test_csrf import demo_run
from test_dashboard_import import DEMO, OWNER, files, service
from test_dashboard_mapping import A, mapping, upload
from test_dashboard_reviews import request_data


FIXTURES = Path(__file__).with_name("fixtures")


def get(server, path, status=200, **params):
    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    try:
        conn.request("GET", path + "?" + urlencode(params), headers={"X-Dashboard-Token": server.token})
        response = conn.getresponse()
        body = response.read()
        assert response.status == status, body
        return json.loads(body) if status == 200 else body
    finally:
        conn.close()


def preview(server, run, name="first", owner=OWNER):
    result = get(server, "/documents", **owner, run=run, name=name)
    return result, {**owner, "run": run, "name": name, "format": "both", "revision": result["revision"],
                    "existing": result["existing"], "replace": False}


def visit(server, post, session, batch):
    owner = {**OWNER, "session": session}
    if session != "visit":
        post("/session", {**owner, "role": "member", "actions": "Settings\nRedirect", "skipped": "Billing" if batch == 1 else ""})
    response = post("/preview", DEMO, **{"X-Session": session})
    assert post("/save", {**owner, "reference": response["reference"]})["import_id"] == batch
    post("/map", {**mapping([batch, 1], [batch, 3], group=True), **owner})
    post("/map", {**mapping([batch, 2], action=2), **owner, "applicable": batch == 1})
    post("/context", {**owner, "build": "build-2", "environment": "local"})
    target = {**owner, "source": [batch, 1]}
    post("/cases", {**target, "cases": ["settings-form"]})
    post("/document", {**target, "version": "2.0", "label": "spec",
                        "summary": "Session-bound protection" if batch == 1 else "Current form"})
    run = demo_run("first" if batch == 1 else "second")
    output = write_suite_output(server.store, "alpha", session, batch, 1, run)
    post("/result", {**target, "reference": run.output_ref})
    plan = get(server, "/plan", **owner, base="live")
    saved = post("/run", {**owner, "submission": uuid4().hex, "selected": ["csrf"],
                         "revision": plan["revision"], "base": ""})["run"]
    return saved, output


def test_replay_first_after_second_and_export(service):
    server, post = service
    owner = {**OWNER, "session": "first"}
    first, output = visit(server, post, "first", 1)
    note = "Réglages | *checked* [local] <ok> & 保存"
    post("/note", {**owner, "run": first, "reviewer": "reviewer", "note": note,
                   "disposition": "open", "submission": uuid4().hex})
    original = load_run(server.store, "alpha", first)
    second, _ = visit(server, post, "second", 2)
    output.unlink()
    post("/map", {**mapping(action=1), **owner, "applicable": False})
    before = files(server)
    history = get(server, "/history", project="alpha")
    assert [r["run"] for r in history] == [second, first]
    comparison = get(server, "/compare", **owner, run=first, other_session="second", other=second)
    assert "changes" not in comparison
    assert comparison["before"]["counts"]["partially evaluated"] == 1
    assert comparison["after"]["counts"]["fully evaluated"] == 1
    replayed = get(server, "/replay", **owner, run=first)
    assert replayed == json.loads(json.dumps(report_data(original)))
    assert replayed["notes"][0]["note"] == note
    assert replayed["evidence"][1]["output_verified"]
    result, params = preview(server, first, owner=owner)
    assert files(server) == before
    assert post("/export", params)["files"] == ["first.md", "first.json"]
    folder = server.store.root / "alpha/reports"
    md = (folder / "first.md").read_text(encoding="utf-8")
    data = json.loads((folder / "first.json").read_text(encoding="utf-8"))
    assert md == result["documents"]["md"]
    assert data == replayed == json.loads(result["documents"]["json"])
    normalized = md.replace(first, "<run_id>").replace(data["captured_at"], "<captured_at>")
    assert normalized == (FIXTURES / "first.md").read_text(encoding="utf-8")
    expected = json.loads((FIXTURES / "first.json").read_text(encoding="utf-8"))
    actual = {key: data[key] for key in ("counts", "confirmed_findings", "review_items", "skipped")}
    actual["decisions"] = [{key: d[key] for key in ("action_id", "rule_id", "result", "sources", "evidence_ids")}
                           for d in data["playbooks"][0]["decisions"]]
    assert actual == expected
    assert load_run(server.store, "alpha", first) == original
    second_owner = {**OWNER, "session": "second"}
    other, params = preview(server, second, "second", second_owner)
    post("/export", params)
    for ext, content in other["documents"].items():
        assert (folder / f"second.{ext}").read_text(encoding="utf-8") == content
    assert json.loads(other["documents"]["json"]) == comparison["after"]


def test_report_replacement_and_rollback(service, monkeypatch):
    server, post = service
    first, _ = visit(server, post, "visit", 1)
    _, params = preview(server, first)
    post("/export", params)
    add_review_note(server.store, "alpha", first, "reviewer", "New note")
    post("/export", params, 400)
    result, params = preview(server, first)
    assert result["existing"] == ["first.md", "first.json"]
    before = files(server)
    post("/export", params, 409)
    post("/export", {**params, "replace": "true"}, 409)
    post("/export", {**params, "replace": True, "project": "beta"}, 400)
    post("/export", {**params, "replace": True, "session": "other"}, 400)
    assert files(server) == before
    import os
    replace = os.replace

    def fail_second(source, target):
        if Path(target).name == "first.json" and Path(source).read_bytes() == result["documents"]["json"].encode():
            raise OSError("Interrupted write")
        return replace(source, target)

    monkeypatch.setattr("bountyboy.storage.os.replace", fail_second)
    post("/export", {**params, "replace": True}, 400)
    assert files(server) == before
    monkeypatch.undo()
    post("/export", {**params, "replace": True})
    assert "New note" in (server.store.root / "alpha/reports/first.md").read_text(encoding="utf-8")
    _, params = preview(server, first)
    path = server.store.root / "alpha/reports/first.md"
    path.write_text("Updated elsewhere", encoding="utf-8")
    post("/export", {**params, "replace": True}, 400)
    assert path.read_text(encoding="utf-8") == "Updated elsewhere"
    _, params = preview(server, first, "single")
    post("/export", {**params, "format": "json"})
    assert (path.parent / "single.json").exists() and not (path.parent / "single.md").exists()


def test_same_session_changes_and_failed_playbook(service, tmp_path, monkeypatch):
    server, post = service
    upload(post, A)
    post("/map", mapping([1, 1]))
    path = tmp_path / "method.yaml"
    path.write_text("""id: method
version: 1
facts: {method: string}
rules:
  - id: R1
    condition: {fact: method, operator: equals, value: POST}
    review_message: Check method.
""", encoding="utf-8")
    store = server.store
    first = save_run(store, "alpha", "visit", [load_playbook(path)], ["method"])
    add_review_note(store, "alpha", first, "reviewer", "Original decision")
    original = load_run(store, "alpha", first)
    path.write_text(path.read_text().replace("POST", "GET").replace("version: 1", "version: 2"))
    second = rerun_on_snapshot(store, "alpha", first, [load_playbook(path)], ["method"])
    result = get(server, "/compare", **OWNER, run=first, other_session="visit", other=second)
    changes = result["changes"]
    assert changes["same_snapshot"] and changes["rules"][0]["before"]["condition"]["value"] == "POST"
    assert changes["decisions"][0]["before"] == "FALSE" and changes["decisions"][0]["after"] == "TRUE"
    assert load_run(store, "alpha", first) == original
    assert get(server, "/replay", **OWNER, run=first)["notes"][0]["note"] == "Original decision"

    def fail(*args):
        raise RuntimeError("Simulated evaluator failure")

    monkeypatch.setattr("bountyboy.coverage.evaluate", fail)
    failed = post("/run", request_data(server))["run"]
    result, params = preview(server, failed, "failed")
    assert "Simulated evaluator failure" in result["documents"]["md"]
    assert json.loads(result["documents"]["json"])["counts"]["failed"] == 1
    post("/export", params)
