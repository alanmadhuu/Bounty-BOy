import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from bountyboy import cli
from bountyboy.regression import write_suite_output
from bountyboy.storage import ProjectStore
from test_csrf import demo_run


HERE = Path(__file__).resolve().parent
DEMO = HERE / "burp-demo.xml"
ORIGIN = "http://127.0.0.1:39078"
ROUTES = ("--route", "/settings=settings", "--route", "/redirect=redirect")


@pytest.fixture
def terminal(tmp_path, capsys):
    root = tmp_path / "projects"

    def invoke(*args, expected=0):
        code = cli.main(["--root", str(root), *map(str, args)])
        output = capsys.readouterr()
        assert code == expected, output.err
        return output.out if expected == 0 else output.err

    return invoke, ProjectStore(root)


def body(output):
    return json.loads(output.split("\n", 1)[1])


def test_full_workflow(terminal, monkeypatch):
    call, store = terminal
    for project in ("alpha", "beta"):
        call("create", project, ORIGIN)
    assert call("projects").splitlines() == ["alpha", "beta"]
    beta = store.root / "beta/project.db"
    untouched = beta.read_bytes()
    args = ("alpha", "first")
    call("session", *args, "--role", "member", "--action", "Settings", "--action", "Redirect",
         "--skip", "Billing")
    preview = body(call("preview", *args, DEMO, *ROUTES))
    assert (preview["accepted"], preview["excluded"], preview["unreadable"]) == (3, 0, 0)
    assert not body(call("inventory", *args))["captures"]
    for _ in range(2):
        output = call("import", *args, DEMO, *ROUTES, "--save")
        assert output.startswith("Project alpha · Session first\n")
        assert "Import 1 saved" in output and "demo=1" not in output
    from bountyboy.knowledge import inventory

    imported = inventory(store, *args)["observations"]
    settings = [record for record in imported if record["route"] == "settings"]
    assert [(r["import_id"], r["position"], r["method"], r["status"]) for r in settings] == [
        (1, 1, "GET", 200), (1, 3, "GET", 200)]
    assert all(r["action_id"] is None and r["app_version"] is None for r in settings)
    assert "Bind the action" in call("document", *args, "1/1", "spec", "Early", expected=1)
    call("map", *args, 1, "--source", "1/1", "--source", "1/3", "--version", "2.0")
    call("map", *args, 2, "--source", "1/2", "--version", "2.0")
    assert len(body(call("inventory", *args))["captures"]) == 3
    call("context", *args, "build-2", "local")
    call("cases", *args, "1/1", "settings-form")
    call("document", *args, "1/1", "spec", "Session-bound protection")
    run = demo_run("first")
    write_suite_output(store, *args, 1, 1, run)
    call("result", *args, run.output_ref, "--source", "1/2", expected=1)
    assert "Evidence 2" in call("result", *args, run.output_ref, "--source", "1/1")

    def offline(*args, **kwargs):
        pytest.fail("Network use in offline workflow")

    monkeypatch.setattr("socket.socket", offline)
    first = body(call("review", *args))
    again = body(call("review", *args))
    assert first["playbooks"] == again["playbooks"]
    assert first["counts"]["partially evaluated"] == 1
    assert first["confirmed_findings"] == 0
    run_id = first["run_id"]
    matrix = ("matrix", *args, run_id)
    table = call(*matrix)
    assert "1 Settings | TRUE | TRUE" in table and "2 Redirect | UNKNOWN | UNKNOWN" in table
    assert "Skipped: Billing" in table and "demo-token" not in table
    rows = json.loads(call(*matrix, "--json"))["playbooks"][0]["rows"]
    assert "CSRF-001 evidence 1 [1/1] manual attestation" in table
    assert "CSRF-002 evidence 2 [1/1] simulated" in table
    assert "header and cookie observations unavailable" in table
    evidence, = rows[0]["checks"]["CSRF-002"]["evidence"]
    assert evidence["origin"] == "local_demo" and evidence["label"] == "simulated"
    assert rows[0]["checks"]["CSRF-001"]["evidence_ids"] == [1]
    assert rows[0]["checks"]["CSRF-001"]["sources"] == [[1, 1], [1, 3]]
    assert json.loads(call(*matrix, "--open", "--json"))["playbooks"][0]["rows"] == rows[1:]
    assert "another session" in call("matrix", "alpha", "other", run_id, expected=1)
    assert "not found" in call("matrix", "beta", "first", run_id, expected=1)
    note = "Réglages | *checked* [local] <ok> & 保存"
    call("note", *args, run_id, "reviewer", note, "--disposition", "open")
    call("export", *args, run_id, "first")
    folder = store.root / "alpha/reports"
    md = (folder / "first.md").read_text(encoding="utf-8")
    data = json.loads((folder / "first.json").read_text(encoding="utf-8"))
    assert data["notes"][0]["note"] == note
    assert r"Réglages \| \*checked\* \[local\] \<ok\> & 保存" in md
    assert data["skipped"] == ["Billing"] and data["build"] == "build-2"
    assert data["evidence"][1]["origin"] == "local_demo"
    assert data["counts"] == first["counts"]
    assert data["playbooks"] == first["playbooks"]
    assert data["confirmed_findings"] == 0 and data["findings"] == []
    expected = json.loads((HERE / "fixtures/first.json").read_text(encoding="utf-8"))
    actual = {key: data[key] for key in ("counts", "confirmed_findings", "review_items", "skipped")}
    actual["decisions"] = [{key: d[key] for key in ("action_id", "rule_id", "result", "sources", "evidence_ids")}
                           for d in data["playbooks"][0]["decisions"]]
    assert actual == expected
    normalized = md.replace(run_id, "<run_id>").replace(data["captured_at"], "<captured_at>")
    assert normalized == (HERE / "fixtures/first.md").read_text(encoding="utf-8")
    assert "## Evidence gaps" in md and "UNKNOWN" in md
    assert "demo-token" not in md + str(data) and "demo=1" not in md + str(data)
    assert "beta" not in md + str(data)
    assert len(body(call("history", *args))) == 2
    assert body(call("replay", *args, run_id))["playbooks"] == first["playbooks"]
    assert "not found" in call("export", "beta", "first", run_id, "bad", expected=1)
    assert "another session" in call("export", "alpha", "other", run_id, "bad", expected=1)
    assert beta.read_bytes() == untouched
    assert not list((beta.parent / "reports").iterdir())
    assert not (folder / "bad.md").exists()

    second = ("alpha", "second")
    call("session", *second, "--role", "member", "--action", "Settings", "--action", "Redirect")
    call("import", *second, DEMO, *ROUTES, "--save")
    call("map", *second, 1, "--source", "2/1", "--source", "2/3", "--version", "2.0")
    call("map", *second, 2, "--source", "2/2", "--inapplicable", "--version", "2.0")
    call("context", *second, "build-2", "local")
    call("cases", *second, "2/1", "settings-form")
    assert "Map the capture" in call("document", *second, "1/1", "spec", "Wrong visit", expected=1)
    call("document", *second, "2/1", "2.0", "spec", "Current form")
    run = demo_run("second")
    write_suite_output(store, *second, 2, 1, run)
    call("result", *second, run.output_ref)
    next_run = body(call("review", *second))
    assert call(*matrix) == table
    assert "2 Redirect (inapplicable)" in call("matrix", *second, next_run["run_id"])
    assert "No matching action rows" in call("matrix", *second, next_run["run_id"], "--open")
    comparison = body(call("compare", *args, run_id, next_run["run_id"], "--other-session", "second"))
    assert comparison["before"]["counts"]["partially evaluated"] == 1
    assert comparison["after"]["counts"]["fully evaluated"] == 1
    call("export", *second, next_run["run_id"], "second")
    for ext in ("md", "json"):
        content = (folder / f"second.{ext}").read_text(encoding="utf-8")
        assert "demo-token" not in content and "beta" not in content and "demo=1" not in content
    assert body(call("replay", *args, run_id))["playbooks"] == first["playbooks"]
    assert beta.read_bytes() == untouched


def test_empty_and_interrupted_import(terminal, monkeypatch):
    call, store = terminal
    call("create", "demo", ORIGIN)
    args = ("demo", "empty")
    call("session", *args, "--role", "member")
    result = body(call("review", *args))
    assert result["counts"]["not applicable"] == 1
    call("export", *args, result["run_id"], "empty", "--format", "json")
    assert not (store.root / "demo/reports/empty.md").exists()
    before = (store.root / "demo/project.db").read_bytes()

    def cancel(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr("bountyboy.cli.save_preview", cancel)
    assert "Cancelled" in call("import", *args, DEMO, *ROUTES, "--save", expected=130)
    assert (store.root / "demo/project.db").read_bytes() == before


def test_module_entry_point(tmp_path):
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(str(path) for path in sys.path if path))
    result = subprocess.run([sys.executable, "-m", "bountyboy", "--root", str(tmp_path),
                             "create", "demo", ORIGIN], cwd=HERE.parent, env=env,
                            capture_output=True, text=True, check=True)
    assert "Project demo" in result.stdout
    assert (tmp_path / "demo/project.db").exists()


def test_failed_playbook_and_overlap_remain_visible(terminal, tmp_path, monkeypatch):
    call, store = terminal
    call("create", "demo", ORIGIN)
    args = ("demo", "visit")
    call("session", *args, "--role", "member", "--action", "Settings", "--action", "Pending")
    call("import", *args, DEMO, *ROUTES, "--save")
    second = tmp_path / "second.xml"
    second.write_text("""<items><item><url>http://127.0.0.1:39078/settings</url>
        <method>GET</method></item></items>""", encoding="utf-8")
    call("import", *args, second, *ROUTES, "--save")
    mapping = body(call("inventory", *args))
    assert mapping["possible_overlaps"] == [[[1, 1], [1, 3], [2, 1]]]
    assert len(mapping["missing_captures"]) == 2
    call("map", *args, 1, "--version", "2.0", "--source", "1/1", "--source", "2/1")

    def fail(*args):
        raise RuntimeError("Simulated evaluator failure")

    monkeypatch.setattr("bountyboy.coverage.evaluate", fail)
    result = body(call("review", *args))
    assert result["counts"]["failed"] == 1
    call("export", *args, result["run_id"], "failed")
    folder = store.root / "demo/reports"
    markdown = (folder / "failed.md").read_text(encoding="utf-8")
    data = json.loads((folder / "failed.json").read_text(encoding="utf-8"))
    assert "Simulated evaluator failure" in markdown and "Applicability undecided" in markdown
    assert "Possible overlap" in markdown and "Unmapped capture" in markdown
    assert data["playbooks"][0]["error"] == "RuntimeError: Simulated evaluator failure"
    assert data["confirmed_findings"] == 0


def test_changed_policy_and_confirmed_finding(terminal, tmp_path):
    call, store = terminal
    call("create", "demo", ORIGIN)
    args = ("demo", "visit")
    call("session", *args, "--role", "member", "--action", "Settings")
    call("import", *args, DEMO, *ROUTES, "--save")
    call("map", *args, 1, "--source", "1/1", "--version", "2.0")
    policy = tmp_path / "policy.yaml"
    policy.write_text("""id: method
version: 1
facts: {method: string}
rules:
  - id: R1
    condition: {fact: method, operator: equals, value: POST}
    review_message: Review the method.
""", encoding="utf-8")
    assert "verified local failure" in call("review", *args, "--playbook", policy, "--reviewer", "reviewer",
                                            "--impact", "Observed", "--confirm", "method", "1", "R1",
                                            "finding-1", expected=1)
    before = body(call("review", *args, "--playbook", policy))
    call("export", *args, before["run_id"], "confirmed")
    folder = store.root / "demo/reports"
    data = json.loads((folder / "confirmed.json").read_text(encoding="utf-8"))
    assert data["findings"] == []
    assert "finding-1" not in (folder / "confirmed.md").read_text(encoding="utf-8")
    policy.write_text(policy.read_text().replace("POST", "GET"), encoding="utf-8")
    after = body(call("review", *args, "--playbook", policy, "--from-run", before["run_id"]))
    delta = body(call("compare", *args, before["run_id"], after["run_id"]))
    assert delta["same_snapshot"]
    assert delta["decisions"][0]["before"] == "FALSE" and delta["decisions"][0]["after"] == "TRUE"
    assert after["confirmed_findings"] == 0
