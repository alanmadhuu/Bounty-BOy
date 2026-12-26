from pathlib import Path

import pytest
import yaml

from bountyboy.playbooks import Condition, PlaybookError, load_playbook


SETUP = Path(__file__).resolve().parents[1] / "playbooks" / "csrf" / "setup.yaml"


def test_shipped_playbook():
    playbook = load_playbook(SETUP)
    assert (playbook.id, playbook.version) == ("csrf", 2)
    assert [rule.id for rule in playbook.rules] == ["CSRF-001", "CSRF-002"]
    assert playbook.rules[0].condition == Condition("equals", "csrf.documented", True)
    assert playbook.rules[1].condition == Condition("equals", "csrf.test_passed", True)


def test_reviewer_can_edit_yaml(tmp_path):
    path = tmp_path / "setup.yaml"
    data = yaml.safe_load(SETUP.read_text(encoding="utf-8"))
    data["id"] = "inventory"
    data["version"] = 3
    data["facts"]["status"] = "integer"
    data["facts"]["incomplete"] = "boolean"
    data["rules"][1]["condition"] = {"any": [
        {"fact": "status", "operator": "equals", "value": 200},
        {"not": {"fact": "incomplete", "operator": "equals", "value": True}},
    ]}
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    result = load_playbook(path)
    assert result.version == 3
    condition = result.rules[1].condition
    assert condition.operator == "any"
    assert condition.children[0] == Condition("equals", "status", 200)
    assert condition.children[1].children == (Condition("equals", "incomplete", True),)
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize(("change", "error"), [
    ("substitute", "CSRF-002.*csrf.test_passed equals true"),
    ("swap", "CSRF-001.*csrf.documented equals true"),
    ("invert", "CSRF-002.*csrf.test_passed equals true"),
    ("presence", "CSRF-001.*csrf.documented equals true"),
    ("missing", "CSRF-002.*csrf.test_passed equals true"),
    ("extra", "CSRF-003.*unexpected"),
    ("version", "version 2"),
])
def test_incompatible_csrf_policy(tmp_path, change, error):
    data = yaml.safe_load(SETUP.read_text(encoding="utf-8"))
    doc, test = data["rules"]
    if change == "substitute":
        test["condition"]["fact"] = "csrf.documented"
    elif change == "swap":
        doc["condition"], test["condition"] = test["condition"], doc["condition"]
    elif change == "invert":
        test["condition"]["value"] = False
    elif change == "presence":
        doc["condition"] = {"fact": "csrf.documented", "operator": "exists"}
    elif change == "missing":
        data["rules"].pop()
    elif change == "extra":
        data["rules"].append(dict(test, id="CSRF-003", condition=test["condition"].copy()))
    elif change == "version":
        data["version"] = 4
    path = tmp_path / "setup.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(PlaybookError, match=error):
        load_playbook(path)


@pytest.mark.parametrize(("change", "error"), [
    (lambda d: d.pop("version"), "playbook.version"),
    (lambda d: d.update(version=True), "playbook.version"),
    (lambda d: d.update(sql="SELECT 1"), "playbook.sql"),
    (lambda d: d["facts"].update({"csrf.documented": "string"}), "playbook.facts.csrf.documented"),
    (lambda d: d["facts"].update(unknown="string"), "playbook.facts.unknown"),
    (lambda d: d["rules"][1].update(id="CSRF-001"), "CSRF-001).id: duplicate"),
    (lambda d: d["rules"][0].update(review_message=" "), "CSRF-001).review_message"),
    (lambda d: d["rules"][0].update(expression="eval()"), "CSRF-001).expression"),
    (lambda d: d["rules"][0]["condition"].update(operator="exec"), "CSRF-001).condition.operator"),
    (lambda d: d["rules"][0]["condition"].update(fact="method"), "CSRF-001).condition.fact"),
    (lambda d: d["rules"][0]["condition"].update(value=42), "CSRF-001).condition.value"),
    (lambda d: d["rules"][0]["condition"].update(operator="contains"), "CSRF-001).condition.operator"),
    (lambda d: d["rules"][1].update(condition={"all": [
        {"fact": "csrf.documented", "operator": "exists"},
        {"fact": "csrf.test_passed", "operator": "equals", "value": 1}]}),
     "CSRF-002).condition.all[1].value"),
    (lambda d: d["rules"][1].update(condition={"any": []}), "CSRF-002).condition.any"),
    (lambda d: d["rules"][1].update(condition={"not": []}), "CSRF-002).condition.not"),
])
def test_invalid_fields(tmp_path, change, error):
    data = yaml.safe_load(SETUP.read_text(encoding="utf-8"))
    change(data)
    path = tmp_path / "invalid.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(PlaybookError) as exc:
        load_playbook(path)
    assert error in str(exc.value)
    assert list(tmp_path.iterdir()) == [path]


def test_condition_depth(tmp_path):
    data = yaml.safe_load(SETUP.read_text(encoding="utf-8"))
    rule = data["rules"][0]
    for _ in range(8):
        rule["condition"] = {"not": rule["condition"]}
    path = tmp_path / "deep.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(PlaybookError, match=r"CSRF-001.*condition.*maximum condition depth"):
        load_playbook(path)


@pytest.mark.parametrize("document", [
    "version: 1\nversion: 2",
    "id: !!python/object/apply:builtins.print [unsafe]",
    "id: &loop [*loop]",
    "id: [",
    "id: " + "[" * 40 + "]" * 40,
    "id: " + "a" * (128 * 1024),
    "id: first\n---\nid: second",
])
def test_unsafe_or_malformed_yaml(tmp_path, document):
    path = tmp_path / "invalid.yaml"
    path.write_text(document, encoding="utf-8")
    with pytest.raises(PlaybookError):
        load_playbook(path)
