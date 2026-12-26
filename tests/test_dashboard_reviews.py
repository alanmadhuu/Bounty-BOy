import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from http.client import HTTPConnection
from urllib.parse import urlencode
from uuid import uuid4

import pytest

from bountyboy.history import list_runs, load_run, replay_run
from bountyboy.regression import RegressionRun, import_run, write_suite_output
from test_dashboard_import import OWNER, files, service
from test_dashboard_mapping import A, mapping, upload


def plan(server, base="live"):
    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    try:
        conn.request("GET", "/plan?" + urlencode({**OWNER, "base": base}),
                     headers={"X-Dashboard-Token": server.token})
        response = conn.getresponse()
        assert response.status == 200
        return json.loads(response.read())
    finally:
        conn.close()


def request_data(server, base="live"):
    preview = plan(server, base)
    assert preview["policies"][0]["id"] == "csrf"
    assert preview["policies"][0]["version"] == 2
    return {**OWNER, "submission": uuid4().hex, "selected": ["csrf"],
            "revision": preview["revision"], "base": preview["base"]}


def test_duplicate_review_and_note(service):
    server, post = service
    upload(post, A)
    post("/map", mapping([1, 1]))
    request = request_data(server)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: post("/run", request), range(4)))
    assert all(item == results[0] for item in results)
    run = results[0]["run"]
    assert len(list_runs(server.store, "alpha", "visit")) == 1
    post("/run", {**request, "selected": []}, 400)
    note = {**OWNER, "submission": uuid4().hex, "run": run, "reviewer": "reviewer",
            "note": "Needs more evidence", "disposition": "open"}
    post("/note", note)
    post("/note", note)
    assert len(load_run(server.store, "alpha", run).notes) == 1
    before = files(server)
    post("/note", {**note, "submission": uuid4().hex, "project": "beta"}, 400)
    post("/note", {**note, "submission": uuid4().hex, "session": "other"}, 400)
    assert files(server) == before


def verified_failure(server, post):
    post("/context", {**OWNER, "build": "build-2", "environment": "local"})
    target = {**OWNER, "source": [1, 1]}
    post("/cases", {**target, "cases": ["settings-form"]})
    result = RegressionRun("fail", "settings-form", "local_suite", "build-2", "local", "member",
                           datetime.now(timezone.utc), "fail", "2.0", "fail", "Result")
    write_suite_output(server.store, "alpha", "visit", 1, 1, result)
    post("/result", {**target, "reference": "fail"})


@pytest.mark.parametrize("origin", ["synthetic", "local_demo"])
def test_simulation_rejected(service, origin):
    server, post = service
    upload(post, A)
    post("/map", mapping([1, 1]))
    post("/context", {**OWNER, "build": "build-2", "environment": "local"})
    post("/cases", {**OWNER, "source": [1, 1], "cases": ["settings-form"]})
    result = RegressionRun("fail", "settings-form", origin, "build-2", "local", "member",
                           datetime.now(timezone.utc), "fail", "2.0", "fail", "Simulation")
    args = (server.store, "alpha", "visit", 1, 1, result)
    write_suite_output(*args)
    import_run(*args)
    first = post("/run", request_data(server))["run"]
    data = {**OWNER, "run": first, "submission": uuid4().hex, "reviewer": "reviewer",
            "finding": "finding-1", "rationale": "Reviewed impact", "confirmed": True,
            "checks": [["csrf", 1, "CSRF-002"]]}
    before = files(server)
    post("/confirm", data, 400)
    assert files(server) == before


def test_confirmation_and_rerun(service):
    server, post = service
    upload(post, A)
    post("/map", mapping([1, 1]))
    post("/map", {**mapping(action=2), "applicable": False})
    verified_failure(server, post)
    first = post("/run", request_data(server))["run"]
    original = load_run(server.store, "alpha", first)
    assert original.report["review_items"] == 2 and original.report["confirmed_findings"] == 0
    confirmation = {**OWNER, "run": first, "submission": uuid4().hex, "reviewer": "reviewer",
                    "finding": "finding-1", "rationale": "Verified impact in the local demo",
                    "checks": [["csrf", 1, "CSRF-001"], ["csrf", 1, "CSRF-002"]]}
    for value in (False, "true", 1, None):
        post("/confirm", {**confirmation, "confirmed": value}, 400)
    post("/confirm", {**confirmation, "confirmed": True, "rationale": ""}, 400)
    post("/confirm", {**confirmation, "confirmed": True, "checks": [["csrf", 2, "CSRF-001"]]}, 400)
    assert len(list_runs(server.store, "alpha", "visit")) == 1
    post("/confirm", {**confirmation, "confirmed": True}, 400)
    confirmation["checks"] = [["csrf", 1, "CSRF-002"]]
    confirmed = post("/confirm", {**confirmation, "confirmed": True})["run"]
    assert post("/confirm", {**confirmation, "confirmed": True})["run"] == confirmed
    saved = load_run(server.store, "alpha", confirmed)
    assert saved.report["review_items"] == 2 and saved.report["confirmed_findings"] == 1
    assert len(saved.findings) == 1 and saved.notes[0]["reviewer"] == "reviewer"
    assert saved.snapshot_digest == original.snapshot_digest
    post("/map", {**mapping(action=1), "applicable": False})
    rerun = post("/run", request_data(server, confirmed))["run"]
    assert rerun != confirmed
    latest = load_run(server.store, "alpha", rerun)
    assert latest.snapshot_digest == saved.snapshot_digest
    assert latest.report["confirmed_findings"] == 0 and latest.report["review_items"] == 2
    assert load_run(server.store, "alpha", confirmed) == saved
    assert load_run(server.store, "alpha", first) == original
    assert replay_run(server.store, "alpha", confirmed).confirmed_findings == 1


def test_changed_inputs_rejected(service):
    server, post = service
    upload(post, A)
    request = request_data(server)
    post("/map", mapping([1, 1]))
    post("/run", request, 400)
    assert not list_runs(server.store, "alpha", "visit")


@pytest.mark.parametrize("case,expected", [("missing", "UNKNOWN"), ("passing", "TRUE"),
                                          ("failing", "FALSE"), ("stale", "UNKNOWN"),
                                          ("conflicting", "UNKNOWN")])
def test_review_evidence_states(service, case, expected):
    server, post = service
    upload(post, A)
    post("/map", mapping([1, 1]))
    post("/context", {**OWNER, "build": "build-2", "environment": "local"})
    target = {**OWNER, "source": [1, 1]}
    post("/cases", {**target, "cases": ["settings-form"]})
    post("/document", {**target, "version": "2.0", "label": "spec", "summary": "Session protection"})
    outcomes = {"missing": [], "passing": ["pass"], "failing": ["fail"],
                "stale": ["pass"], "conflicting": ["pass", "fail"]}
    for outcome in outcomes[case]:
        run = RegressionRun(outcome, "settings-form", "local_suite", "build-2", "local", "member",
                            datetime.now(timezone.utc), outcome, "1.0" if case == "stale" else "2.0",
                            outcome, "Result")
        args = (server.store, "alpha", "visit", 1, 1, run)
        write_suite_output(*args)
        if case == "stale":
            import_run(*args)
        else:
            post("/result", {**target, "reference": outcome})
    run_id = post("/run", request_data(server))["run"]
    saved = load_run(server.store, "alpha", run_id)
    assert saved.report["playbooks"][0]["decisions"][1]["result"] == expected
    assert saved.report["confirmed_findings"] == 0

def test_preview_new_session_is_read_only(service):
    server, post = service
    before = files(server)
    request = request_data(server)
    assert files(server) == before
    first = post("/run", request)["run"]
    assert load_run(server.store, "alpha", first).report["review_items"] == 4
    assert post("/run", request)["run"] == first


def test_confirmation_rollback(service):
    server, post = service
    upload(post, A)
    post("/map", mapping([1, 1]))
    verified_failure(server, post)
    first = post("/run", request_data(server))["run"]
    data = {**OWNER, "run": first, "submission": uuid4().hex, "reviewer": "reviewer",
            "finding": "finding-1", "rationale": "Reviewed impact", "confirmed": True,
            "checks": [["csrf", 1, "CSRF-002"]]}
    with server.store.open("alpha") as db:
        db.execute("CREATE TRIGGER note_failure BEFORE INSERT ON review_notes BEGIN SELECT RAISE(ABORT, 'failed'); END")
    before = files(server)
    post("/confirm", data, 409)
    assert files(server) == before
    assert len(list_runs(server.store, "alpha", "visit")) == 1
