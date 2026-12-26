import json
import sqlite3
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread

import pytest

from bountyboy.dashboard import create_server
from bountyboy.knowledge import inventory
from bountyboy.sessions import read_session


DEMO = Path(__file__).with_name("burp-demo.xml").read_bytes()
OWNER = {"project": "alpha", "session": "visit"}
ORIGIN = "http://127.0.0.1:39078"


@pytest.fixture
def service(tmp_path):
    with create_server(tmp_path / "projects") as server:
        thread = Thread(target=server.serve_forever, args=(0.01,))
        thread.start()

        def post(path, payload, status=200, **extra):
            headers = {"Origin": server.origin, "X-Dashboard-Token": server.token,
                       "Content-Type": "application/json"}
            if path == "/preview":
                headers.update({"Content-Type": "application/xml", "X-Project": "alpha",
                                "X-Session": "visit", "X-Routes": "/settings=settings%0A/redirect=redirect"})
                body = payload
            else:
                body = json.dumps(payload).encode()
            headers.update(extra)
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=15)
            try:
                connection.request("POST", path, body, headers)
                response = connection.getresponse()
                content = response.read()
                assert response.status == status, content
                assert response.getheader("Cache-Control") == "no-store"
                assert all(secret not in content for secret in (b"PRIVATE_SAMPLE", b"demo=1", b"demo-token"))
                return json.loads(content) if status == 200 else content
            finally:
                connection.close()

        try:
            for name in ("alpha", "beta"):
                post("/create", {"project": name, "origins": ORIGIN})
                post("/session", {**OWNER, "project": name, "role": "member",
                                  "actions": "Settings\nRedirect", "skipped": "Billing"})
            yield server, post
        finally:
            server.shutdown()
            thread.join()


def files(server):
    return {p: p.read_bytes() for p in server.store.root.rglob("*") if p.is_file()}


def test_cancel_and_exact_retry(service, capsys):
    server, post = service
    session = read_session(server.store, "alpha", "visit")
    assert session["actions"] == ["Settings", "Redirect"] and session["skipped"] == ["Billing"]
    before = files(server)
    preview = post("/preview", DEMO)
    assert [r["status"] for r in preview["records"]] == [200, 302, 200]
    assert [r["route"] for r in preview["records"]] == ["settings", "redirect", "settings"]
    assert (preview["accepted"], preview["excluded"], preview["unreadable"]) == (3, 0, 0)
    ticket = {**OWNER, "reference": preview["reference"]}
    post("/cancel", ticket)
    post("/save", ticket, 409)
    assert files(server) == before
    for _ in range(2):
        preview = post("/preview", DEMO)
        assert post("/save", {**OWNER, "reference": preview["reference"]}) == {"import_id": 1}
    data = inventory(server.store, "alpha", "visit")
    assert len(data["imports"]) == 1 and len(data["observations"]) == 3
    assert files(server)[server.store.root / "beta/project.db"] == before[server.store.root / "beta/project.db"]
    assert b"demo-token" not in files(server)[server.store.root / "alpha/project.db"]
    assert "demo-token" not in capsys.readouterr().err


def test_scope_and_secret_redaction(service, capsys):
    server, post = service
    xml = b"""<items><item><url>https://other.test/private?key=PRIVATE_SAMPLE</url><method>GET</method></item>
      <item><url>http://127.0.0.1:39078/settings?key=PRIVATE_SAMPLE</url><method>GET</method>
      <request>PRIVATE_SAMPLE</request><response>PRIVATE_SAMPLE</response><status>200</status></item>
      <item><url>http://127.0.0.1:39078/settings</url><method>OTHER</method></item></items>"""
    preview = post("/preview", xml)
    assert (preview["accepted"], preview["excluded"], preview["unreadable"]) == (1, 1, 1)
    assert [i["reason"] for i in preview["issues"]] == ["outside_scope", "unsupported_method"]
    post("/save", {**OWNER, "reference": preview["reference"]})
    data = inventory(server.store, "alpha", "visit")
    assert [r["origin"] for r in data["observations"]] == [ORIGIN]
    assert all(b"PRIVATE_SAMPLE" not in content and b"other.test" not in content for content in files(server).values())
    assert "PRIVATE_SAMPLE" not in capsys.readouterr().err
    before = files(server)
    rejected = post("/preview", b"<items><item><url>https://other.test/</url></item></items>")
    assert rejected["reference"] is None and rejected["excluded"] == 1
    assert files(server) == before


def test_binding_expiration_and_access(service, monkeypatch):
    server, post = service
    before = files(server)
    ticket = {**OWNER, "reference": post("/preview", DEMO)["reference"]}
    post("/save", {**ticket, "project": "beta"}, 409)
    post("/save", {**ticket, "session": "other"}, 409)
    post("/save", ticket, 403, Origin="https://other.test")
    post("/save", ticket, 403, **{"X-Dashboard-Token": "wrong"})
    monkeypatch.setattr("bountyboy.dashboard_import.time.monotonic", lambda: float("inf"))
    post("/save", ticket, 409)
    assert files(server) == before


def test_limits_and_failed_write(service):
    server, post = service
    before = files(server)
    post("/preview", b"<items><item>", 400)
    post("/preview", DEMO, 400, **{"X-Routes": "/settings=bad label"})
    item = b"<item><method>GET</method><url>http://127.0.0.1:39078/settings</url></item>"
    preview = post("/preview", b"<items>" + item * 20000 + b"</items>")
    assert preview["accepted"] == 20000
    post("/cancel", {**OWNER, "reference": preview["reference"]})
    post("/preview", b"<items>" + item * 20001 + b"</items>", 400)
    assert files(server) == before
    ticket = {**OWNER, "reference": post("/preview", DEMO)["reference"]}
    with server.store.open("alpha") as db:
        db.execute("CREATE TRIGGER fail_write BEFORE INSERT ON records BEGIN SELECT RAISE(ABORT, 'failed'); END")
    before = files(server)
    post("/save", ticket, 409)
    assert files(server) == before
    with server.store.open("alpha") as db:
        assert db.execute("SELECT COUNT(*) FROM imports").fetchone()[0] == 0
        db.execute("DROP TRIGGER fail_write")
    assert post("/save", ticket)["import_id"] == 1


def test_duplicate_session_and_project(service):
    server, post = service
    before = files(server)
    post("/create", {"project": "alpha", "origins": ORIGIN}, 409)
    post("/session", {**OWNER, "role": "member", "actions": "", "skipped": ""}, 409)
    assert files(server) == before

def test_scope_change_invalidates_preview(service):
    server, post = service
    ticket = {**OWNER, "reference": post("/preview", DEMO)["reference"]}
    with server.store.open("alpha") as db:
        db.execute("INSERT INTO origins VALUES ('https://second.test')")
    before = files(server)
    post("/save", ticket, 400)
    assert files(server) == before


def test_concurrent_saves_are_idempotent(service):
    from concurrent.futures import ThreadPoolExecutor

    server, post = service
    tickets = [{**OWNER, "reference": post("/preview", DEMO)["reference"]} for _ in range(2)]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda ticket: post("/save", ticket), tickets))
    assert results == [{"import_id": 1}, {"import_id": 1}]
    data = inventory(server.store, "alpha", "visit")
    assert len(data["imports"]) == 1 and len(data["observations"]) == 3
