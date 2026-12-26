import hashlib
import tracemalloc
from pathlib import Path
from concurrent.futures import CancelledError

import pytest

from bountyboy.sessions import ImportLimits, preview_burp, save_preview, start_session
from bountyboy.storage import ProjectStore
from bountyboy.knowledge import inventory


@pytest.fixture
def demo(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    store.create("demo", ["http://127.0.0.1:8000"])
    start_session(store, "demo", "visit", "member")
    return store, tmp_path / "history.xml"


ITEM = b"<item><url>http://127.0.0.1:8000/settings</url><method>GET</method></item>"


def preview(demo, **options):
    store, path = demo
    return preview_burp(store, "demo", "visit", path, {"/settings": "settings"}, **options)


def test_real_burp_demo_export(tmp_path):
    # Community 2026.11.1, Proxy > HTTP history > Save items, Base64 enabled.
    path = Path(__file__).with_name("burp-demo.xml")
    store = ProjectStore(tmp_path / "projects")
    store.create("demo", ["http://127.0.0.1:39078"])
    start_session(store, "demo", "visit", "member", ["Settings", "Redirect", "Settings again"])
    result = preview_burp(store, "demo", "visit", path, {"/settings": "settings", "/redirect": "redirect"})
    assert (result.accepted, result.excluded, result.unreadable) == (3, 0, 0)
    assert [(r.position, r.method, r.route, r.status) for r in result.records] == [
        (1, "GET", "settings", 200), (2, "GET", "redirect", 302), (3, "GET", "settings", 200)]
    assert result.source_digest == hashlib.sha256(path.read_bytes()).hexdigest()
    save_preview(store, result)
    database = (store.root / "demo/project.db").read_bytes()
    assert b"demo=1" not in database and b"demo-token" not in database
    assert b"Accept-Encoding" not in database


def test_default_record_budget(demo):
    _, path = demo
    count = ImportLimits().max_records
    path.write_bytes(b"<items>" + ITEM * count + b"</items>")
    tracemalloc.start()
    try:
        result = preview(demo)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert result.accepted == count
    assert peak < 12 * 1024 * 1024
    print(f"{count:,} records, peak traced allocation {peak:,} bytes")
    path.write_bytes(b"<items>" + ITEM * (count + 1) + b"</items>")
    with pytest.raises(ValueError, match="record limit"):
        preview(demo)


def test_sanitized_diagnostics(demo):
    store, path = demo
    data = b"""<?xml version="1.0"?>
    <!DOCTYPE items [<!ELEMENT items (item*)>]>
    <items><item><url><![CDATA[http://127.0.0.1:8000/settings?q=SECRET]]></url>
    <method>GET</method><status>302</status><response base64="true"><![CDATA[SFRUUA==]]></response></item>
    <item><url>http://127.0.0.1:8001/SECRET</url></item>
    <item><url>http://127.0.0.1:8000/</url><method>SECRET</method></item>
    <item><url>http://127.0.0.1:8000/</url><method>GET</method><response>SECRET</response></item>
    """ + ITEM + b"</items>"
    path.write_bytes(data)
    result = preview(demo)
    assert result.source_digest == hashlib.sha256(data).hexdigest()
    assert (result.total, result.accepted, result.excluded, result.unreadable) == (5, 2, 1, 2)
    assert [r.status for r in result.records] == [302, None]
    assert [(i.position, i.reason) for i in result.issues] == [
        (2, "outside_scope"), (3, "unsupported_method"), (4, "invalid_status")]
    assert "SECRET" not in repr(result)
    assert save_preview(store, result) == save_preview(store, result)
    saved, = inventory(ProjectStore(store.root), "demo", "visit")["imports"]
    assert saved["diagnostics_complete"]
    assert saved["issues"] == [{"position": i.position, "reason": i.reason} for i in result.issues]
    assert "SECRET" not in repr(saved)


@pytest.mark.parametrize("delta", [-1, 0, 1])
@pytest.mark.parametrize("limit", ["bytes", "records"])
def test_limits(demo, delta, limit):
    store, path = demo
    data = b"<items>" + ITEM * 3 + b"</items>"
    path.write_bytes(data)
    limits = ImportLimits(len(data) + delta, 3) if limit == "bytes" else ImportLimits(len(data), 3 + delta)
    before = (store.root / "demo/project.db").read_bytes()
    if delta < 0:
        with pytest.raises(ValueError, match="limit exceeded"):
            preview(demo, limits=limits)
    else:
        assert preview(demo, limits=limits).total == 3
    assert (store.root / "demo/project.db").read_bytes() == before


def test_cancel_and_truncate(demo):
    store, path = demo
    path.write_bytes(b"<items>" + ITEM * 1200 + b"</items")
    before = (store.root / "demo/project.db").read_bytes()
    checks = iter([False, True])
    with pytest.raises(CancelledError):
        preview(demo, cancelled=lambda: next(checks))
    with pytest.raises(ValueError, match="Invalid Burp XML"):
        preview(demo)
    assert (store.root / "demo/project.db").read_bytes() == before


def test_large_encoded_response(demo):
    _, path = demo
    with path.open("wb") as stream:
        stream.write(b"<items>" + ITEM[:-7] + b'<status>200</status><response base64="true"><![CDATA[')
        for _ in range(32):
            stream.write(b"A" * 1024 * 1024)
        stream.write(b"]]></response></item></items>")
    tracemalloc.start()
    try:
        result = preview(demo)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert result.records[0].status == 200
    assert peak < 2 * 1024 * 1024
    print(f"32 MiB body, peak traced allocation {peak:,} bytes")
