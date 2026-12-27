"""Exercise the real loopback handler and replay its raw HTTP messages."""

import json
import socket
from base64 import b64encode
from threading import Thread
from xml.etree import ElementTree as ET

import pytest

from bountyboy import theme_lab as lab


def exchange(server, root, route, method, headers, data=b""):
    lines = [f"{method} {route} HTTP/1.1", f"Host: {lab.ORIGIN[7:]}", "Connection: close", *headers]
    request = ("\r\n".join(lines) + "\r\n\r\n").encode() + data
    with socket.create_connection(server.server_address, timeout=5) as conn:
        conn.sendall(request)
        with conn.makefile("rb") as stream:
            response = stream.read()
    head, raw = response.split(b"\r\n\r\n", 1)
    status = head.split()[1].decode()
    assert status == "200"
    item = ET.SubElement(root, "item")
    for key, value in dict(method=method, path=route, url=lab.ORIGIN + route, status=status).items():
        ET.SubElement(item, key).text = value
    for key, value in (("request", request), ("response", response)):
        ET.SubElement(item, key, base64="true").text = b64encode(value).decode()
    return head.decode().split("\r\n"), json.loads(raw)


def capture(folder):
    audit, xml = folder / "controls.jsonl", folder / "loopback.xml"
    root = ET.Element("items", source="direct-loopback-http")
    with lab.ThreadingHTTPServer(("127.0.0.1", 0), lab.Handler) as server, audit.open("x") as stream:
        original = lab.ORIGIN
        lab.ORIGIN = "http://%s:%d" % server.server_address
        server.audit = stream
        thread = Thread(target=server.serve_forever, args=(0.05,))
        thread.start()
        try:
            for route in lab.CASES:
                head, form = exchange(server, root, route, "GET", [])
                cookie = next(h.split(": ", 1)[1].split(";")[0] for h in head if h.startswith("Set-Cookie:"))
                headers = [f"Origin: {lab.ORIGIN}", f"Referer: {lab.ORIGIN}/", "Sec-Fetch-Site: same-origin",
                           "Content-Type: application/json", f"Cookie: {cookie}"]
                body = {"theme": "dark"}
                assert "location" not in form
                if "lab_token" in form:
                    body["lab_token"] = form["lab_token"]
                headers.extend(h for h in head if h.startswith("X-CSRF-Token:"))
                data = json.dumps(body).encode()
                headers.append(f"Content-Length: {len(data)}")
                _, result = exchange(server, root, route, "POST", headers, data)
                assert result == {"theme": "dark"}
            ET.ElementTree(root).write(xml)
            rows = lab.matrix(xml, audit)
            assert all(row["CSRF-002"] == "UNKNOWN" for row in rows.values())
            assert all(row["AUDIT-ORIGIN"] == "TRUE" for row in rows.values())
            return rows
        finally:
            server.shutdown()
            thread.join()
            lab.ORIGIN = original


@pytest.mark.parametrize("swap", [False, True])
def test_live_coverage(tmp_path, monkeypatch, swap):
    if swap:
        for a, b in (("protected", "ignored"), ("unprotected", "context")):
            left, right = f"/lab/{a}/theme", f"/lab/{b}/theme"
            x, y = lab.CASES[left], lab.CASES[right]
            monkeypatch.setitem(lab.CASES, left, y)
            monkeypatch.setitem(lab.CASES, right, x)
    rows = capture(tmp_path)
    for route, row in rows.items():
        policy = lab.CASES[route][2]
        assert row["AUDIT-TOKEN"] == str(policy == "token").upper()
        assert row["AUDIT-CONTEXT"] == str(policy == "context").upper()
        assert row["REVIEW-CANDIDATE"] == str(policy == "off").upper()
        assert row["CAPTURE-CANDIDATE"] == str(lab.CASES[route][0] == "absent").upper()
    raw = (tmp_path / "controls.jsonl").read_text()
    assert "sample" not in raw and "bb_theme" not in raw


def test_event_integrity(tmp_path):
    from bountyboy import lab_audit
    from bountyboy.playbooks import load_playbook

    book = load_playbook(lab.ROOT / "playbooks/csrf/theme-audit.yaml")
    route = next(iter(lab.CASES))
    key = "a" * 32
    headers = [f"X-Lab-Request-ID: {key}".encode()]
    event = dict(version=1, id=key, route=route, checks=dict.fromkeys(lab.CONTROLS, True))
    path = tmp_path / "events.jsonl"
    path.write_text(json.dumps(event))
    events = lab_audit.load_events(path, lab.CASES, lab.CONTROLS)
    for source, head in (({}, headers), (events, [])):
        assert set(lab_audit.coverage(book, source, route, head, set()).values()) == {"UNKNOWN"}
    with pytest.raises(ValueError, match="mismatch"):
        lab_audit.coverage(book, events, "/other", headers, set())
    with pytest.raises(ValueError, match="Ambiguous"):
        lab_audit.coverage(book, events, route, headers, {key})
    for bad in ([event, event], [dict(event, checks={})]):
        path.write_text("\n".join(map(json.dumps, bad)))
        with pytest.raises(ValueError):
            lab_audit.load_events(path, lab.CASES, lab.CONTROLS)
