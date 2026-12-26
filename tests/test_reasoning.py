import random
import socket
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from bountyboy.actions import reconcile_action
from bountyboy.knowledge import add_evidence, inventory
from bountyboy.playbooks import Condition, Playbook, Rule, load_playbook, validate_playbook
from bountyboy.reasoning import (
    Fact, Observation, Snapshot, Truth, evaluate, snapshot_from_inventory,
)
from bountyboy.sessions import preview_burp, save_preview, start_session
from bountyboy.storage import ProjectStore


T, F, U = Truth.TRUE, Truth.FALSE, Truth.UNKNOWN
STATES = {T: "collected", F: "absent", U: "missing"}
CSRF = Path(__file__).resolve().parents[1] / "playbooks" / "csrf" / "setup.yaml"


def inventory_playbook():
    """Keep the generic membership and status checks independent of CSRF review policy."""
    control = {"fact": "evidence.controls", "operator": "contains", "value": "csrf"}
    return validate_playbook({
        "id": "inventory", "version": 1,
        "facts": {"evidence.controls": "string_list", "status": "integer"},
        "rules": [
            {"id": "R1", "condition": control, "review_message": "Check evidence"},
            {"id": "R2", "condition": {"all": [control, {"fact": "status", "operator": "exists"}]},
             "review_message": "Check status"},
        ],
    })


def decide(condition, facts):
    rule = Rule("R1", condition, "Review evidence")
    playbook = Playbook("demo", 1, (("status", "integer"), ("method", "string")), (rule,))
    snapshot = Snapshot("demo", "visit", (Observation(1, 1, facts),))
    return evaluate(playbook, snapshot)[0]


@pytest.mark.parametrize(("left", "right", "both", "either"), [
    (T, T, T, T), (T, F, F, T), (T, U, U, T),
    (F, T, F, T), (F, F, F, F), (F, U, F, U),
    (U, T, U, T), (U, F, F, U), (U, U, U, U),
])
def test_binary_truth_tables(left, right, both, either):
    facts = (Fact("status", 200, STATES[left]), Fact("method", "GET", STATES[right]))
    children = (Condition("exists", "status"), Condition("exists", "method"))
    assert decide(Condition("all", children=children), facts).result == both
    assert decide(Condition("any", children=children), facts).result == either


@pytest.mark.parametrize(("state", "expected"), [(T, F), (F, T), (U, U)])
def test_not(state, expected):
    condition = Condition("not", children=(Condition("exists", "status"),))
    assert decide(condition, (Fact("status", 200, STATES[state]),)).result == expected


@pytest.mark.parametrize(("facts", "expected", "reason"), [
    ((), U, "missing"),
    ((Fact("status", 200),), T, "TRUE"),
    ((Fact("status", 404),), F, "FALSE"),
    ((Fact("status", state="absent"),), F, "explicitly absent"),
    ((Fact("status", state="redacted"),), U, "redacted"),
    ((Fact("status", state="incomplete"),), U, "incomplete"),
    ((Fact("status", state="omitted"),), U, "omitted"),
    ((Fact("status", True),), U, "unexpected value type"),
    ((Fact("status"),), U, "no recorded value"),
    ((Fact("status", 200, evidence_ids=(7,)), Fact("status", 404, evidence_ids=(3,))),
     U, "conflicting"),
])
def test_evidence_states(facts, expected, reason):
    condition = Condition("equals", "status", 200)
    result = decide(condition, facts)
    assert result.result == expected
    assert reason in result.explanation
    assert result == decide(condition, tuple(reversed(facts)))
    if reason == "conflicting":
        assert result.evidence_ids == (3, 7)


def test_inventory_and_rules(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path / "projects")
    store.create("demo", ["https://demo.test"])
    source = tmp_path / "history.xml"
    source.write_text("""<items>
        <item><url>https://demo.test/one</url><method>GET</method>
        <response>body</response><status>200</status></item>
        <item><url>https://demo.test/two</url><method>GET</method></item>
        <item><url>https://demo.test/three</url><method>GET</method>
        <response>body</response><status>204</status></item>
    </items>""", encoding="utf-8")
    for session in ("first", "second"):
        start_session(store, "demo", session, "member", ["One", "Two", "Three"], ["Billing"])
        preview = preview_burp(store, "demo", session, source, {"/one": "one", "/two": "two", "/three": "three"})
        batch = save_preview(store, preview)
        for position in (1, 2, 3):
            reconcile_action(store, "demo", session, position, applicable=True,
                             sources=[(batch, position)], app_version="1.0")
    first = add_evidence(store, "demo", "first", 1, 1, "csrf", "local-test", "Recorded")
    second = add_evidence(store, "demo", "first", 1, 2, "csrf", "local-test", "Recorded")
    third = add_evidence(store, "demo", "first", 1, 1, "csrf", "notes", "Documented")
    data = inventory(store, "demo", "first")
    snapshot = snapshot_from_inventory(data)
    playbook = inventory_playbook()
    database = store.root / "demo" / "project.db"
    before = database.read_bytes()

    def blocked(*args, **kwargs):
        raise AssertionError("Network access during evaluation")

    monkeypatch.setattr(socket, "socket", blocked)
    results = evaluate(playbook, snapshot)
    assert [(d.position, d.rule_id, d.result, d.evidence_ids) for d in results] == [
        (1, "R1", T, (first, third)), (1, "R2", T, (first, third)),
        (2, "R1", T, (second,)), (2, "R2", U, (second,)),
        (3, "R1", U, ()), (3, "R2", U, ()),
    ]
    assert all((d.project, d.session_id, d.import_id, d.version) == ("demo", "first", 1, 1)
               for d in results)
    assert "status is omitted" in results[3].explanation
    assert "evidence.controls is missing" in results[4].explanation
    assert database.read_bytes() == before
    assert all(d.result == U for d in evaluate(
        playbook, snapshot_from_inventory(inventory(store, "demo", "second"))))
    with pytest.raises(FrozenInstanceError):
        snapshot.session_id = "changed"
    rng = random.Random(42)
    rng.shuffle(data["observations"])
    for record in data["observations"]:
        rng.shuffle(record["evidence"])
    shuffled = snapshot_from_inventory(data)
    shuffled = replace(shuffled, observations=tuple(
        replace(item, facts=tuple(reversed(item.facts))) for item in shuffled.observations))
    assert evaluate(replace(playbook, rules=playbook.rules[::-1]), shuffled) == results
    data["observations"].clear()
    assert evaluate(playbook, snapshot) == results


def test_empty_session():
    assert evaluate(load_playbook(CSRF), Snapshot("demo", "empty", ())) == ()


def test_other_control_in_recorded_list():
    record = Observation(2, 4, (Fact("evidence.controls", ("logging",), evidence_ids=(9,)),))
    results = evaluate(inventory_playbook(), Snapshot("demo", "visit", (record,)))
    assert [decision.result for decision in results] == [F, F]
    assert all(decision.evidence_ids == (9,) for decision in results)
    assert "logging" in results[0].explanation
    assert "status is missing" in results[1].explanation
