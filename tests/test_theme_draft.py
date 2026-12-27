import json
from pathlib import Path
import socket
import subprocess
import sys

import pytest

from bountyboy import theme_draft as td, theme_import


def answer(brief):
    return {"brief": brief["brief"], "sentences": [options[0] for options in brief["facts"].values()]}


@pytest.fixture
def saved(tmp_path):
    xml = tmp_path / "private.xml"
    xml.write_text("<items><item><url>http://127.0.0.1:39182/private</url>"
                   "<path>/private</path><method>POST</method><status>200</status></item></items>")
    folder = tmp_path / "import"
    theme_import.import_xml([xml], folder)
    return xml, folder


def test_offline_and_minimized(saved, tmp_path, monkeypatch):
    xml, folder = saved
    monkeypatch.setattr(socket, "socket", lambda *a, **k: pytest.fail("network access"))
    before = {p: p.read_bytes() for p in folder.iterdir()}
    text = td.draft([xml], folder)
    assert all(word not in text for word in ("private", "bundle", "sha256", "reviewer", "127.0.0.1"))
    response = tmp_path / "answer.json"
    response.write_text(json.dumps(answer(json.loads(text))))
    draft = td.draft([xml], folder, response)
    assert "Draft for human review" in draft and "report.json#/sessions/0/posts" in draft
    assert {p: p.read_bytes() for p in folder.iterdir()} == before
    (folder / "report.json").write_text("{}")
    with pytest.raises(ValueError, match="different"):
        td.draft([xml], folder, response)


@pytest.mark.parametrize("change", ["unsupported", "stale", "extra", "missing", "repeat", "order"])
def test_reject_untrusted_output(saved, change):
    xml, folder = saved
    report = json.loads((folder / "report.json").read_bytes())
    reply = answer(td.request(report))
    if change == "unsupported":
        reply["sentences"][0] = "Enforcement verified."
    elif change == "stale":
        reply["brief"] = "other"
    elif change == "extra":
        reply["verdict"] = "approved"
    elif change == "missing":
        reply["sentences"].pop()
    elif change == "repeat":
        reply["sentences"].append(reply["sentences"][0])
    else:
        reply["sentences"].reverse()
    with pytest.raises(ValueError):
        td.render(report, json.dumps(reply).encode(), "digest")


def test_explicit_opt_in_and_no_overwrite(saved, tmp_path):
    xml, folder = saved
    path = tmp_path / "brief.json"
    args = [sys.executable, "-B", "-m", "bountyboy.theme_draft", "--xml", str(xml),
            "--import-dir", str(folder), "--save"]
    def run(target, *flags):
        return subprocess.run([*args, str(target), *flags], capture_output=True).returncode
    assert run(path) != 0 and not path.exists()
    assert run(folder / "extra.json", "--opt-in") != 0
    assert run(path, "--opt-in") == 0
    path.write_text("approved")
    assert run(path, "--opt-in") != 0 and path.read_text() == "approved"


def test_both_exports(tmp_path):
    root = Path(__file__).resolve().parents[1] / "release-check-20261226/dashboard"
    paths = [root / name for name in ("theme-phase1-125244.xml", "studio-140411.xml")]
    if not all(p.is_file() for p in paths):
        pytest.skip("Private lab exports unavailable")
    folder = tmp_path / "review"
    baseline = theme_import.import_xml(paths, folder)
    reply = tmp_path / "reply.json"
    reply.write_text(json.dumps(answer(json.loads(td.draft(paths, folder)))))
    draft = td.draft(paths, folder, reply)
    assert "Capture 1" in draft and "Capture 2" in draft
    assert "12 POSTs" in draft and "/studio/" not in draft
    assert theme_import.import_xml(paths, folder, verify=True)["files"] == baseline["files"]
