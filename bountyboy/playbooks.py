"""Validate local YAML playbooks without evaluating conditions or opening a project."""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml


class PlaybookError(ValueError):
    """A playbook failed parsing or schema validation."""


MAX_BYTES = 128 * 1024
MAX_DEPTH = 8
FACT_TYPES = {
    "origin": "string",
    "method": "string",
    "route": "string",
    "status": "integer",
    "incomplete": "boolean",
    # Control names from the observation's evidence entries.
    "evidence.controls": "string_list",
    "csrf.documented": "boolean",
    "csrf.test_passed": "boolean",
}
SCALAR_TYPES = {"string": str, "integer": int, "boolean": bool}


@dataclass(frozen=True)
class Condition:
    operator: str
    fact: str | None = None
    value: str | int | bool | None = None
    children: tuple["Condition", ...] = ()


@dataclass(frozen=True)
class Rule:
    id: str
    condition: Condition
    review_message: str


@dataclass(frozen=True)
class Playbook:
    id: str
    version: int
    facts: tuple[tuple[str, str], ...]
    rules: tuple[Rule, ...]
    publication: str | None = None


class _Loader(yaml.SafeLoader):
    """Restrict YAML to ordinary mappings, sequences and scalar values."""

    depth = 0

    def compose_node(self, parent, index):
        event = self.peek_event()
        if event.anchor is not None or event.tag is not None:
            raise PlaybookError("YAML tags, anchors and aliases are unsupported")
        if self.depth >= 32:
            raise PlaybookError("Excessive YAML nesting")
        self.depth += 1
        try:
            return super().compose_node(parent, index)
        finally:
            self.depth -= 1

    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if type(key) is not str or key in result:
                line = key_node.start_mark.line + 1
                raise PlaybookError(f"Invalid or duplicate YAML key {key!r} at line {line}")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def _fields(data, required, path):
    if type(data) is not dict:
        raise PlaybookError(f"{path}: expected a mapping")
    for key in data:
        if key not in required:
            raise PlaybookError(f"{path}.{key}: unknown field")
    for key in required:
        if key not in data:
            raise PlaybookError(f"{path}.{key}: required field")


def _identifier(value, path):
    if type(value) is not str or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", value):
        raise PlaybookError(f"{path}: expected an identifier")
    return value


def _condition(data, facts, path, depth=1):
    if depth > MAX_DEPTH:
        raise PlaybookError(f"{path}: maximum condition depth is {MAX_DEPTH}")
    if type(data) is not dict:
        raise PlaybookError(f"{path}: expected a condition mapping")
    for operator in ("all", "any", "not"):
        if operator not in data:
            continue
        _fields(data, (operator,), path)
        nested = data[operator]
        if operator == "not":
            child = _condition(nested, facts, f"{path}.not", depth + 1)
            return Condition(operator, children=(child,))
        if type(nested) is not list or not nested:
            raise PlaybookError(f"{path}.{operator}: expected a nonempty list")
        children = tuple(_condition(item, facts, f"{path}.{operator}[{i}]", depth + 1)
                         for i, item in enumerate(nested))
        return Condition(operator, children=children)

    operator = data.get("operator")
    if operator not in ("exists", "equals", "contains"):
        raise PlaybookError(f"{path}.operator: expected exists, equals or contains")
    required = ("fact", "operator") if operator == "exists" else ("fact", "operator", "value")
    _fields(data, required, path)
    fact = data["fact"]
    if type(fact) is not str or fact not in facts:
        raise PlaybookError(f"{path}.fact: expected a declared fact")
    if operator == "exists":
        return Condition(operator, fact)
    kind = facts[fact]
    if (operator == "contains") != (kind == "string_list"):
        raise PlaybookError(f"{path}.operator: {operator} is incompatible with {kind}")
    expected = "string" if operator == "contains" else kind
    if type(data["value"]) is not SCALAR_TYPES[expected]:
        raise PlaybookError(f"{path}.value: expected {expected}")
    return Condition(operator, fact, data["value"])


def validate_semantics(playbook: Playbook) -> None:
    """Enforce the meanings used by the CSRF review for YAML and in-memory rules."""
    if playbook.id != "csrf":
        return
    if type(playbook.version) is not int or playbook.version not in (2, 3):
        raise PlaybookError("playbook.version: CSRF review requires version 2 or 3")
    expected = {"CSRF-001": "csrf.documented", "CSRF-002": "csrf.test_passed"}
    seen = set()
    for rule in playbook.rules:
        if rule.id not in expected:
            raise PlaybookError(f"{rule.id}: unexpected rule for CSRF version {playbook.version}")
        fact = expected[rule.id]
        condition = rule.condition
        if (rule.id in seen or condition.operator != "equals" or condition.fact != fact
                or condition.value is not True or condition.children
                or (fact, "boolean") not in playbook.facts):
            raise PlaybookError(f"{rule.id}: expected exactly one rule checking {fact} equals true")
        seen.add(rule.id)
    for rule_id, fact in expected.items():
        if rule_id not in seen:
            raise PlaybookError(f"{rule_id}: missing rule checking {fact} equals true")


def validate_playbook(data):
    _fields(data, ("id", "version", "facts", "rules"), "playbook")
    name = _identifier(data["id"], "playbook.id")
    version = data["version"]
    if type(version) is not int or version < 1:
        raise PlaybookError("playbook.version: expected a positive integer")
    facts = data["facts"]
    if type(facts) is not dict or not facts:
        raise PlaybookError("playbook.facts: expected a nonempty mapping")
    for fact, kind in facts.items():
        if fact not in FACT_TYPES:
            raise PlaybookError(f"playbook.facts.{fact}: unknown fact")
        if kind != FACT_TYPES[fact]:
            raise PlaybookError(f"playbook.facts.{fact}: expected {FACT_TYPES[fact]}")
    if type(data["rules"]) is not list or not data["rules"]:
        raise PlaybookError("playbook.rules: expected a nonempty list")
    rules = []
    seen = set()
    for index, item in enumerate(data["rules"]):
        path = f"rules[{index}]"
        if type(item) is dict and type(item.get("id")) is str:
            path += f" ({item['id']})"
        _fields(item, ("id", "condition", "review_message"), path)
        rule_id = _identifier(item["id"], f"{path}.id")
        if rule_id in seen:
            raise PlaybookError(f"{path}.id: duplicate rule ID")
        seen.add(rule_id)
        message = item["review_message"]
        if type(message) is not str or not message.strip():
            raise PlaybookError(f"{path}.review_message: expected nonempty text")
        condition = _condition(item["condition"], facts, f"{path}.condition")
        rules.append(Rule(rule_id, condition, message))
    playbook = Playbook(name, version, tuple(facts.items()), tuple(rules))
    validate_semantics(playbook)
    return playbook


def read_yaml(path):
    with Path(path).open("rb") as stream:
        content = stream.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise PlaybookError("Playbook exceeds the size limit")
    try:
        data = yaml.load(content.decode("utf-8-sig"), Loader=_Loader)
    except PlaybookError:
        raise
    except (yaml.YAMLError, ValueError, OverflowError) as exc:
        raise PlaybookError(f"Invalid YAML: {exc}") from exc
    return data


def load_playbook(path):
    return validate_playbook(read_yaml(path))
