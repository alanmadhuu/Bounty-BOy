from hashlib import sha256
import json
from pathlib import Path
import socket
from xml.etree.ElementTree import ParseError

import pytest

from bountyboy.theme_import import import_xml


def fixture(path, route="/demo", port=39182):
    path.write_text(f"<items><item><url>http://127.0.0.1:{port}{route}</url>"
                    f"<path>{route}</path><method>POST</method><status>200</status>"
                    "</item></items>", encoding="utf-8")
    return path


def test_offline_retry_and_evidence(tmp_path, monkeypatch):
    def offline(*args, **kwargs):
        pytest.fail("Network access during import")

    monkeypatch.setattr(socket, "socket", offline)
    source = fixture(tmp_path / "example.xml")
    out = tmp_path / "review"
    with pytest.raises(ValueError, match="No saved"):
        import_xml([source], out, verify=True)
    assert not out.exists()
    result = import_xml([source], out)
    assert result["status"] == "created"
    assert result["summary"]["unknown"] == 1
    assert result["captures"][0]["sha256"] == sha256(source.read_bytes()).hexdigest()
    assert not list(out.glob("*.xml"))
    for name, digest in result["files"].items():
        assert sha256((out / name).read_bytes()).hexdigest() == digest
    journal = out / "notes.txt"
    journal.write_text("preserve")
    before = {p.name: p.stat().st_mtime_ns for p in out.iterdir()}
    for verify in (False, True):
        assert import_xml([source], out, verify=verify)["status"] == "verified"
    assert before == {p.name: p.stat().st_mtime_ns for p in out.iterdir()}
    (out / "queue.json").write_text("changed")
    with pytest.raises(ValueError, match="different"):
        import_xml([source], out)
    assert (out / "queue.json").read_text() == "changed"


def test_bad_batch_and_duplicate_leave_no_output(tmp_path):
    source = fixture(tmp_path / "example.xml")
    second = tmp_path / "second.xml"
    out = tmp_path / "review"
    with pytest.raises(ValueError, match="Duplicate"):
        import_xml([source, fixture(second)], out)
    with pytest.raises(ValueError, match="loopback"):
        import_xml([source, fixture(second, port=39183)], out)
    second.write_text("<items>")
    with pytest.raises(ParseError):
        import_xml([source, second], out)
    assert set(tmp_path.iterdir()) == {source, second}


def test_same_name_isolated(tmp_path):
    folder = tmp_path / "second"
    folder.mkdir()
    one = fixture(tmp_path / "file.xml")
    two = fixture(folder / "file.xml", "/different")
    out = tmp_path / "review"
    result = import_xml([one, two], out)
    assert len({s["archive"] for s in result["captures"]}) == 2
    queue = json.loads((out / "queue.json").read_bytes())
    assert [s["posts"][0]["route"] for s in queue["sessions"]] == ["/demo", "/different"]
    with pytest.raises(ValueError, match="different"):
        import_xml([two, one], out, verify=True)


def test_private_exports(tmp_path):
    folder = Path(__file__).resolve().parents[1] / "release-check-20261226/dashboard"
    sources = [folder / name for name in ("theme-phase1-125244.xml", "studio-140411.xml")]
    old = folder / "phase7-queue.json"
    if not all(p.is_file() for p in [*sources, old]):
        pytest.skip("Private captures unavailable")
    out = tmp_path / "review"
    originals = [p.read_bytes() for p in sources]
    result = import_xml(sources, out)
    assert [c["items"] for c in result["captures"]] == [15, 8]
    assert result["summary"]["matches"] == 5
    assert json.loads((out / "queue.json").read_bytes()) == json.loads(old.read_bytes())
    assert import_xml(sources, out, verify=True)["status"] == "verified"
    assert [p.read_bytes() for p in sources] == originals
