import re
from html import unescape

import pytest

from bountyboy.actions import reconcile_action
from bountyboy.dashboard import review
from bountyboy.history import load_run, save_run
from bountyboy.playbooks import load_playbook
from bountyboy.regression import supersede_run
from bountyboy.reports import report_data
from bountyboy.sessions import preview_burp, save_preview
from test_coverage import session, synthetic
from test_csrf import PLAYBOOK, evidence, project


def render(store, books, selected, **kwargs):
    run = save_run(store, "demo", "visit", books, selected, **kwargs)
    data = report_data(load_run(store, "demo", run))
    body = review(store, "demo", "visit", run)
    targets = re.findall(r' id="([^"]+)"', body)
    assert len(targets) == len(set(targets))
    assert set(re.findall(r'href="#([^"]+)"', body)) <= set(targets)
    rows = re.findall(r'<tr data-result="[^"]+">(.*?)</tr>', body)
    decisions = [d for book in data["playbooks"] for d in book["decisions"]]
    assert len(rows) == len(decisions)
    for row, decision in zip(rows, decisions):
        assert decision["rule_id"] in row
        assert f'>{decision["result"]}</a>' in row
        for batch, position in decision["sources"]:
            assert f'href="#source-{batch}-{position}"' in row
        for number in decision["evidence_ids"]:
            assert f'href="#evidence-{number}"' in row
        reason = re.search(r'href="#(reason-\d+)"', row).group(1)
        assert decision["explanation"] in unescape(body.split(f'id="{reason}"')[1].split("</tr>")[0])
    return body, decisions


@pytest.mark.parametrize("case", ["missing", "stale", "conflict", "superseded"])
def test_evidence_history(project, case):
    store, batch = project
    reconcile_action(store, "demo", "visit", 1, applicable=True, sources=[(batch, 1)], app_version="2.0")
    evidence(project, "spec")
    if case == "stale":
        evidence(project, "old", "pass", "1.0")
    if case in ("conflict", "superseded"):
        failed = evidence(project, "failed", "fail")
        passed = evidence(project, "passed", "pass")
        if case == "superseded":
            supersede_run(store, "demo", "visit", failed, passed,
                          reviewer="reviewer", rationale="Repeated the form test")
    body, decisions = render(store, [load_playbook(PLAYBOOK)], ["csrf"])
    result = decisions[1]
    assert result["result"] == ("TRUE" if case == "superseded" else "UNKNOWN")
    if case == "missing":
        assert "settings-form" in body and not result["evidence_ids"]
    if case == "stale":
        assert "Version 1.0" in body and "Version 2.0" in body
    if case == "conflict":
        assert result["evidence_ids"] == [failed, passed]
        assert "Outcome fail" in body and "Outcome pass" in body
    if case == "superseded":
        assert result["evidence_ids"] == [passed]
        assert f'Superseded by <a href="#evidence-{passed}"' in body
        assert "Repeated the form test" in body


def test_five_statuses_and_empty_selection(session, monkeypatch):
    store, _ = session
    books = [synthetic("complete", "method", "route"), synthetic("partial", "method", "status"),
             synthetic("unknown", "status"), synthetic("unused", "method"), synthetic("broken", "method")]
    from bountyboy.reasoning import evaluate

    def fail_one(book, snapshot):
        if book.id == "broken":
            raise RuntimeError("Simulated evaluator failure")
        return evaluate(book, snapshot)

    monkeypatch.setattr("bountyboy.coverage.evaluate", fail_one)
    body, decisions = render(store, books, [book.id for book in books], applicable_actions={"unused": []})
    assert body.count("</span><strong>1</strong></button>") == 5
    assert decisions[0]["result"] == "FALSE"
    assert "fully evaluated</small>" in body and "Simulated evaluator failure" in body
    empty, decisions = render(store, books, [])
    assert not decisions and "No playbooks selected." in empty


def test_grouped_sources(session, tmp_path):
    store, batch = session
    args = (store, "demo", "visit")
    path = tmp_path / "repeat.xml"
    path.write_text("""<items><item><url>https://demo.test/settings?repeat=1</url>
        <method>POST</method></item></items>""", encoding="utf-8")
    repeat = save_preview(store, preview_burp(*args, path, {"/settings": "settings"}))
    reconcile_action(*args, 1, applicable=True, sources=[(repeat, 1)])
    body, decisions = render(store, [synthetic("method", "method")], ["method"])
    assert len(decisions) == 1
    assert decisions[0]["sources"] == [[batch, 1], [repeat, 1]]
    assert body.count('data-result="FALSE"') == 2

def test_missing_capture_and_undecided_actions(session):
    from bountyboy.sessions import start_session

    store, _ = session
    start_session(store, "demo", "manual", "member", ["Missing", "Pending"])
    reconcile_action(store, "demo", "manual", 1, applicable=True)
    run = save_run(store, "demo", "manual", [synthetic("method", "method")], ["method"])
    body = review(store, "demo", "manual", run)
    assert body.count('>UNKNOWN</a>') == 2
    assert "Missing capture" in body and "Applicability undecided" in body
    links = re.findall(r'href="#(reason-\d+)">UNKNOWN</a>', body)
    assert len(links) == 2
    for link, reason in zip(links, ("Missing capture", "Applicability undecided")):
        assert reason in body.split(f'id="{link}"')[1].split("</tr>")[0]
