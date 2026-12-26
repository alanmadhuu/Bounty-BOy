from dataclasses import replace

import pytest

from bountyboy.csrf import bind_action, record_csrf_evidence
from bountyboy.knowledge import add_evidence, inventory
from bountyboy.privacy import SensitiveInputError, preview_text
from bountyboy.sessions import preview_burp, read_session, save_preview, start_session
from bountyboy.storage import ProjectStore


@pytest.fixture
def project(tmp_path):
    store = ProjectStore(tmp_path / "projects")
    store.create("demo", ["https://demo.test"])
    start_session(store, "demo", "visit", "member")
    source = tmp_path / "history.xml"
    source.write_text("""<items><item><url>https://demo.test/settings</url>
        <method>GET</method></item></items>""", encoding="utf-8")
    preview = preview_burp(store, "demo", "visit", source, {"/settings": "settings"})
    save_preview(store, preview)
    bind_action(store, "demo", "visit", 1, 1, "1.0")
    return store, source, preview


@pytest.mark.parametrize("field", [
    "role", "action note", "skipped step", "evidence summary", "CSRF summary",
    "source label", "route label", "saved route", "report content", "report name",
    "project ID", "session ID", "application version", "origin",
])
@pytest.mark.parametrize("template", ["Cookie: sid={}", "{}@example.test"])
def test_rejected_writes(project, field, template, caplog, capsys):
    store, source, preview = project
    marker = "fake_" + field.replace(" ", "_").lower()
    value = template.format(marker)
    args = (store, "demo", "visit", 1, 1)
    operations = {
        "role": lambda: start_session(store, "demo", "new", value),
        "action note": lambda: start_session(store, "demo", "new", "member", ["OK", value]),
        "skipped step": lambda: start_session(store, "demo", "new", "member", ["OK"], [value]),
        "evidence summary": lambda: add_evidence(*args, "csrf", "notes", value),
        "CSRF summary": lambda: record_csrf_evidence(
            *args, app_version="1.0", source_label="test", summary=value, kind="test", outcome="pass"),
        "source label": lambda: add_evidence(*args, "csrf", value, "Notes"),
        "route label": lambda: preview_burp(store, "demo", "visit", source, {"/settings": value}),
        "saved route": lambda: save_preview(store, replace(
            preview, records=(replace(preview.records[0], route=value),))),
        "report content": lambda: store.export_report("demo", "review", value),
        "report name": lambda: store.export_report("demo", value, "Review"),
        "project ID": lambda: store.create(value, ["https://demo.test"]),
        "session ID": lambda: start_session(store, "demo", value, "member"),
        "application version": lambda: bind_action(*args, value),
        "origin": lambda: store.create("new", [value]),
    }
    before = {p: p.read_bytes() for p in store.root.rglob("*") if p.is_file()}
    with pytest.raises(SensitiveInputError) as error:
        operations[field]()
    assert {"CSRF summary": "evidence summary", "saved route": "route label"}.get(field, field) in str(error.value)
    assert marker not in str(error.value) + caplog.text + str(capsys.readouterr())
    after = {p: p.read_bytes() for p in store.root.rglob("*") if p.is_file()}
    assert before == after
    assert all(marker.encode() not in data for data in after.values())
    assert not inventory(store, "demo", "visit")["observations"][0]["evidence"]


@pytest.mark.parametrize("text", [
    "GET /settings HTTP/1.1\r\nHost: demo.test", "Authorization: Bearer demo123",
    "password=demo123", "Set-Cookie: abc", "ghp_fake123456789", "123-45-6789",
    "phone: +1 555 123 4567", "https://demo.test/?token=abc", "private_key: abc",
    '{"access_token": "fictional"}', "refresh_token=fictional",
])
def test_preview_withholds_sensitive_text(text):
    preview = preview_text(text)
    assert not preview.approved and preview.text == "[withheld]"


def test_unicode_round_trip(project):
    store, _, _ = project
    note = "Réglages — 保存 ✓, user’s choice (step 2)."
    assert preview_text(note).approved and preview_text(note).text == note
    start_session(store, "demo", "notes", "member", [note])
    assert read_session(store, "demo", "notes")["actions"] == [note]
    assert store.export_report("demo", "notes", note).read_text(encoding="utf-8") == note


@pytest.mark.parametrize("stage", ["write", "replace"])
def test_failed_report_replacement(project, monkeypatch, stage):
    store, source, _ = project
    report = store.export_report("demo", "review", "Previous")
    original = source.read_bytes()

    def fail(temp, target):
        assert temp != target
        raise OSError("Simulated publication failure")

    if stage == "write":
        from tempfile import NamedTemporaryFile

        def failing_file(**options):
            output = NamedTemporaryFile(**options)
            def write(data):
                output.file.write(data[:1])
                raise OSError("Simulated publication failure")
            output.write = write
            return output

        monkeypatch.setattr("bountyboy.storage.NamedTemporaryFile", failing_file)
    else:
        monkeypatch.setattr("bountyboy.storage.os.replace", fail)
    with pytest.raises(OSError, match="publication failure"):
        store.export_report("demo", "review", "New")
    assert list(report.parent.iterdir()) == [report]
    assert report.read_text() == "Previous"
    assert source.read_bytes() == original
