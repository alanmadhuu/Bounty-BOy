from types import SimpleNamespace

from bountyboy.matrix import display_matrix, evidence_matrix


def test_open_checks_keep_false_and_undecided_separate_from_errors():
    gap = dict(action_id=2, rule_id="A", reason="Applicability undecided", sources=[])
    decision = dict(action_id=1, rule_id="B", result="FALSE", explanation="Recorded false",
                    sources=[[1, 1]], evidence_ids=[3])
    book = dict(playbook_id="one", version=4, status="partially evaluated", error=None,
                decisions=[decision], gaps=[gap])
    failed = dict(book, playbook_id="two", status="failed", error="Invalid", decisions=[], gaps=[])
    actions = [dict(action_id=i, applicable=None, note=str(i)) for i in (1, 2)]
    mapping = dict(project="demo", role="guest", actions=actions, skipped=[])
    run = SimpleNamespace(id="run", session_id="first", report=dict(
        captured_at="then", reconciliation=mapping, playbooks=[book, failed], import_gaps=[]))
    matrix = evidence_matrix(run, open_only=True)
    first, second = matrix["playbooks"]
    assert first["rows"][0]["checks"]["B"]["result"] == "FALSE"
    assert first["rows"][1]["checks"]["A"]["result"] == "UNKNOWN"
    assert first["rows"][0]["checks"]["B"]["evidence"][0]["label"] == "unknown origin"
    assert not second["rows"]
    assert "Error: Invalid" in list(display_matrix(matrix))
