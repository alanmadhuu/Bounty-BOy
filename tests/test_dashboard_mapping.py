import json
from datetime import datetime, timezone
from http.client import HTTPConnection
from urllib.parse import urlencode

import pytest

from bountyboy.csrf import review_csrf
from bountyboy.knowledge import inventory
from bountyboy.playbooks import load_playbook
from bountyboy.regression import RegressionRun, write_suite_output
from test_dashboard_import import OWNER, ORIGIN, files, service
from test_history import CSRF


def live(server, owner=OWNER):
    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    try:
        conn.request("GET", "/live?" + urlencode(owner), headers={"X-Dashboard-Token": server.token})
        response = conn.getresponse()
        assert response.status == 200
        return json.loads(response.read())
    finally:
        conn.close()


def upload(post, *items, project="alpha", session="visit"):
    body = "<items>" + "".join(
        f"<item><url>{origin}/{route}</url><method>{method}</method></item>"
        for origin, route, method in items) + "</items>"
    preview = post("/preview", body.encode(), **{"X-Project": project, "X-Session": session})
    return post("/save", {"project": project, "session": session,
                          "reference": preview["reference"]})["import_id"]


A = (ORIGIN, "settings", "GET")
B = (ORIGIN, "redirect", "GET")


def mapping(*sources, action=1, version="2.0", group=False):
    return {**OWNER, "action": action, "version": version, "sources": list(sources),
            "group": group, "applicable": True}


def test_overlapping_imports_and_isolation(service):
    server, post = service
    before = files(server)
    initial = live(server)
    assert len(initial["actions"]) == 2 and not initial["captures"]
    assert files(server) == before
    assert upload(post, A) == upload(post, A) == 1
    assert upload(post, A, B) == 2
    preview = live(server)
    assert preview["possible_overlaps"] == [[[1, 1], [2, 1]]]
    assert all(c["action_id"] is None for c in preview["captures"])
    post("/map", mapping([1, 1], [2, 1]), 400)
    post("/map", mapping([1, 1]))
    post("/map", mapping([2, 1]), 400)
    post("/map", mapping([1, 1], [2, 1], group=True))
    post("/map", mapping([2, 2], action=2))
    result = live(server)
    assert [a["sources"] for a in result["actions"]] == [[[1, 1], [2, 1]], [[2, 2]]]
    assert not result["possible_overlaps"]
    assert result["skipped"] == ["Billing"]
    assert files(server)[server.store.root / "beta/project.db"] == before[server.store.root / "beta/project.db"]
    assert not live(server, {**OWNER, "project": "beta"})["captures"]
    post("/map", {**mapping([1, 1]), "project": "beta"}, 400)


def test_invalid_sources_and_versions_roll_back(service):
    server, post = service
    with server.store.open("alpha") as db:
        db.execute("INSERT INTO origins VALUES ('https://other.test')")
    upload(post, A, (ORIGIN, "settings", "POST"), ("https://other.test", "settings", "GET"), B)
    post("/session", {**OWNER, "session": "other", "role": "member", "actions": "Settings", "skipped": ""})
    other = upload(post, A, session="other")
    post("/map", mapping([1, 1]))
    before = files(server)
    for ref in ([1, 2], [1, 3], [1, 4], [other, 1], [9, 1]):
        post("/map", mapping(ref), 400)
    post("/map", mapping([1, 1], version="3.0"), 400)
    post("/map", mapping([1, 1], action=2), 400)
    post("/document", {**OWNER, "source": [1, 1], "version": "1.0", "label": "spec", "summary": "Control"}, 400)
    assert files(server) == before


def test_local_evidence_and_conflict_history(service):
    server, post = service
    upload(post, A, B)
    post("/map", mapping([1, 1]))
    post("/context", {**OWNER, "build": "build-2", "environment": "local"})
    target = {**OWNER, "source": [1, 1]}
    post("/cases", {**target, "cases": ["settings-form"]})
    post("/document", {**target, "version": "2.0", "label": "spec", "summary": "Session protection"})

    def output(name, outcome="pass", case="settings-form", build="build-2", version="2.0"):
        run = RegressionRun(name, case, "local_suite", build, "local", "member",
                            datetime.now(timezone.utc), name, version, outcome, "Local result")
        return write_suite_output(server.store, "alpha", "visit", 1, 1, run)

    def complete():
        data = inventory(server.store, "alpha", "visit")
        return review_csrf(data, load_playbook(CSRF)).actions[0].evidence_complete

    def attach(name, status=200):
        return post("/result", {**target, "reference": name}, status)

    output("unrelated", case="other")
    attach("unrelated")
    assert not complete()
    output("wrong-build", build="build-1")
    output("wrong-version", version="1.0")
    for name in ("wrong-build", "wrong-version", "missing"):
        attach(name, 400)
    passed = output("passed")
    assert live(server)["captures"][0]["outputs"] == ["passed", "unrelated"]
    post("/result", {**target, "source": [1, 2], "reference": "passed"}, 400)
    post("/result", {**target, "project": "beta", "reference": "passed"}, 400)
    accepted = attach("passed")
    assert attach("passed") == accepted and complete()
    output("failed", "fail")
    failed = attach("failed")
    assert not complete()
    post("/resolve", {**OWNER, "old": failed["evidence_id"], "new": accepted["evidence_id"],
                      "reviewer": "reviewer", "rationale": "Repeated the current test"})
    assert complete()
    history = live(server)["captures"][0]["evidence"]
    assert len(history) == 4 and history[-1]["replacement_id"] == accepted["evidence_id"]
    assert history[-1]["rationale"] == "Repeated the current test"
    passed.write_bytes(b"changed")
    attach("passed", 400)
    assert not complete()
    assert not live(server)["captures"][0]["evidence"][2]["output_verified"]
    passed.unlink()
    assert not complete()
