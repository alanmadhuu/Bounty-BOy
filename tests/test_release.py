"""Exercise the offline release via independent CLI processes and fresh stores."""

import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

from bountyboy.dashboard import review as dashboard_review
from bountyboy.regression import RegressionRun, write_suite_output

from bountyboy.history import load_run
from bountyboy.storage import ProjectStore

ROOT = Path(__file__).resolve().parents[1]


def test_release_processes(tmp_path):
    projects = tmp_path / "projects"
    library = tmp_path / "controls.db"
    store = ProjectStore(projects)

    def cli(*args, expected=0):
        proc = subprocess.run([sys.executable, "-m", "bountyboy", "--root", str(projects),
                               *map(str, args)], cwd=ROOT, capture_output=True, encoding="utf8",
                              env={**os.environ, "PYTHONUTF8": "1"}, timeout=20)
        assert proc.returncode == expected, proc.stderr
        return proc.stdout

    def visit(project, session, role, batch):
        args = (project, session)
        cli("session", *args, "--role", role, "--action", "Settings", "--skip", "Billing")
        cli("import", *args, ROOT / "tests/burp-demo.xml", "--route", "/settings=settings",
            "--route", "/redirect=redirect", "--save")
        cli("map", *args, 1, "--source", f"{batch}/1", "--source", f"{batch}/3", "--version", "2.0")
        return args

    def review(args, version):
        output = cli("review", *args, "--published", library, "csrf", version)
        return json.loads(output.split("\n", 1)[1])["run_id"]

    cli("register", library, ROOT / "playbooks/csrf/knowledge.yaml")
    cli("publish", library, ROOT / "playbooks/csrf/setup.yaml", "csrf-control", 1, "reviewer")
    for project in ("alpha", "beta"):
        cli("create", project, "http://127.0.0.1:39078")
    first = visit("alpha", "first", "member", 1)
    beta = visit("beta", "first", "admin", 1)
    cli("document", *first, "1/1", "spec", "Alpha only")
    old = review(first, 2)
    other = review(beta, 2)
    assert "Alpha only" not in str(load_run(store, "beta", other))
    args = (*first, old)
    assert "csrf/gap/" in cli("queue", *args, "reviewer")
    assert "csrf/1/CSRF-001" in cli("queue", *args, "reviewer", "--include-passed")
    key = ("csrf/1/CSRF-002", "reviewer")
    pause = ("checkpoint", *args, *key, "paused", "Waiting for suite", "req1")
    cli(*pause)
    cli(*pause)
    cli("checkpoint", *beta, old, *key, "pending", "Wrong project", "req2", expected=1)
    assert "paused" in cli("queue", *args, "reviewer")
    cli("checkpoint", *args, *key, "pending", "Changed request", "req1", expected=1)
    cli("checkpoint", *args, *key, "pending", "Resumed", "req2")
    cli("checkpoint", *args, *key, "cancelled", "Stopped", "req3")
    cli("checkpoint", *args, *key, "pending", "Restart", "req4", expected=1)
    original = load_run(store, "alpha", old)
    task = next(t for t in original.tasks if t["task"] == key[0])
    assert [e["state"] for e in task["events"]] == ["paused", "pending", "cancelled"]
    cli("export", *args, "first")
    reports = projects / "alpha/reports"
    before = [(reports / f"first.{ext}").read_bytes() for ext in ("md", "json")]
    draft = tmp_path / "knowledge.yaml"
    draft.write_text((ROOT / "playbooks/csrf/knowledge.yaml").read_text().replace("version: 1", "version: 2"))
    revision = tmp_path / "setup.yaml"
    revision.write_text((ROOT / "playbooks/csrf/setup.yaml").read_text().replace("version: 2", "version: 3"))
    cli("register", library, draft)
    cli("publish", library, revision, "csrf-control", 2, "reviewer")
    second = visit("alpha", "second", "member", 2)
    cli("document", *second, "2/1", "spec", "Second visit")
    cli("context", *second, "build-2", "local")
    cli("cases", *second, "2/1", "settings-form")
    for build in ("wrong-build", "build-2"):
        result = RegressionRun(build, "settings-form", "local_suite", build, "local", "member",
                               datetime.now(timezone.utc), build, "2.0", "pass", "Local result")
        write_suite_output(store, *second, 2, 1, result)
        cli("result", *second, build, "--source", "2/1", expected=int(build != "build-2"))
    cli("result", *second, "build-2", "--source", "2/1")
    new = review(second, 3)
    latest = load_run(store, "alpha", new)
    assert [d["result"] for d in latest.report["playbooks"][0]["decisions"]] == ["TRUE", "TRUE"]
    assert len(latest.snapshot["observations"][0]["evidence"]) == 2
    cli("queue", *second, new, "reviewer", "--include-passed")
    cli("checkpoint", *second, new, *key, "completed", "Reviewed local suite", "req5",
        "--verdict", "NO_ISSUE_OBSERVED", "--limitations", "Settings only", "--evidence", "3")
    cli("export", *second, new, "second")
    dashboard = dashboard_review(store, *second, new)
    for text in (dashboard, (reports / "second.md").read_text(encoding="utf8"),
                 (reports / "second.json").read_text(encoding="utf8")):
        for expected in ("reviewer", "Reviewed local suite", "Settings only", "NO_ISSUE_OBSERVED"):
            assert expected in text
    assert "Evidence 3" in dashboard and "Evidence 3" in (reports / "second.md").read_text(encoding="utf8")
    exported = json.loads((reports / "second.json").read_text(encoding="utf8"))
    completed = next(task for task in exported["tasks"] if task["task"] == key[0])
    assert completed["events"][0]["evidence"] == [3]
    cli("retire", library, "csrf", 2)
    for target in (args, (*second, new), (*beta, other)):
        cli("replay", *target)
    cli("export", *args, "repeat")
    assert before == [(reports / f"repeat.{ext}").read_bytes() for ext in ("md", "json")]
    assert all(b"demo-token" not in doc and b"demo=1" not in doc for doc in before)
    assert load_run(store, "alpha", old) == original
