"""Evaluate validated playbooks against immutable, session-scoped facts."""

from dataclasses import dataclass
from enum import StrEnum

from .playbooks import FACT_TYPES, SCALAR_TYPES, Condition, Playbook, validate_semantics
from .actions import action_records


class Truth(StrEnum):
    TRUE = "TRUE"
    FALSE = "FALSE"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class Fact:
    name: str
    value: str | int | bool | tuple[str, ...] | None = None
    state: str = "collected"
    evidence_ids: tuple[int, ...] = ()

    def __post_init__(self):
        if type(self.value) not in (str, int, bool, type(None)):
            if type(self.value) is not tuple or any(type(v) is not str for v in self.value):
                raise TypeError("Fact values must be immutable scalars or tuples of strings")
        object.__setattr__(self, "evidence_ids", tuple(sorted(set(self.evidence_ids))))


@dataclass(frozen=True)
class Observation:
    import_id: int
    position: int
    facts: tuple[Fact, ...]
    action_id: int | None = None
    sources: tuple[tuple[int, int], ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "facts", tuple(self.facts))


@dataclass(frozen=True)
class Snapshot:
    project: str
    session_id: str
    observations: tuple[Observation, ...]

    def __post_init__(self):
        object.__setattr__(self, "observations", tuple(self.observations))


@dataclass(frozen=True)
class Decision:
    project: str
    session_id: str
    import_id: int
    position: int
    playbook_id: str
    version: int
    rule_id: str
    result: Truth
    explanation: str
    evidence_ids: tuple[int, ...]
    review_message: str
    action_id: int | None = None
    sources: tuple[tuple[int, int], ...] = ()


def current_tests(record):
    context = record.get("context", {})
    return [e for e in record["evidence"]
            if e["control"] == "csrf" and e.get("kind") == "test"
            and e.get("evidence_origin") in ("local_demo", "local_suite")
            and e.get("output_verified")
            and not e.get("superseded_at") and e["app_version"] == record.get("app_version")
            and all(e[key] == context.get(key) for key in ("build", "environment", "role"))]


def _csrf_facts(record):
    version = record.get("app_version")
    for kind, name in (("documentation", "csrf.documented"), ("test", "csrf.test_passed")):
        entries = [e for e in record["evidence"] if e["control"] == "csrf" and e.get("kind") == kind]
        current = (current_tests(record) if kind == "test" else
                   [e for e in entries if version and e["app_version"] == version])
        if current:
            if kind == "test":
                outcomes = {}
                for entry in current:
                    outcomes.setdefault(entry["case_id"], set()).add(entry["outcome"])
                ids = tuple(e["id"] for e in current)
                required = {case["case_id"] for case in record["required_cases"]}
                missing = sorted(required - outcomes.keys())
                if any(len(values) > 1 for values in outcomes.values()):
                    yield Fact(name, state="conflicting", evidence_ids=ids)
                elif any(e["outcome"] == "fail" for e in current):
                    yield Fact(name, False, evidence_ids=ids)
                elif not required:
                    yield Fact(name, state="missing required case list", evidence_ids=ids)
                elif missing:
                    yield Fact(name, state="missing required cases " + ", ".join(missing), evidence_ids=ids)
                else:
                    yield Fact(name, True, evidence_ids=ids)
                continue
            for entry in current:
                yield Fact(name, True, evidence_ids=(entry["id"],))
        else:
            state = "missing"
            if entries:
                state = "different version" if all(e["app_version"] != version for e in entries) else "unverified or outside context"
            if kind == "test" and record["required_cases"]:
                required = sorted({case["case_id"] for case in record["required_cases"]})
                state += ". Missing required cases " + ", ".join(required)
            yield Fact(name, state=state, evidence_ids=tuple(e["id"] for e in entries))


def snapshot_from_inventory(inventory) -> Snapshot:
    """Build the same action-level facts for every validated playbook."""
    return snapshot_from_actions(inventory, action_records(inventory))


def snapshot_from_actions(inventory, records) -> Snapshot:
    observations = []
    for record in records:
        facts = []
        for name in ("origin", "method", "route", "status", "incomplete"):
            state = record["fields"].get(name, "collected" if name == "incomplete" else "missing")
            facts.append(Fact(name, record.get(name) if state == "collected" else None, state))
        evidence = record["evidence"]
        controls = tuple(sorted({item["control"] for item in evidence}))
        facts.append(Fact("evidence.controls", controls if controls else None,
                          "collected" if controls else "missing",
                          tuple(item["id"] for item in evidence)))
        facts.extend(_csrf_facts(record))
        observations.append(Observation(record["import_id"], record["position"], tuple(facts),
                                        record["action_id"], record["sources"]))
    return Snapshot(inventory["project"], inventory["session"]["session_id"], tuple(observations))


@dataclass(frozen=True)
class _Result:
    truth: Truth
    reason: str
    evidence_ids: tuple[int, ...] = ()


def _check_fact(condition: Condition, facts: tuple[Fact, ...]) -> _Result:
    name = condition.fact
    matches = [fact for fact in facts if fact.name == name]
    ids = tuple(sorted({ref for fact in matches for ref in fact.evidence_ids}))
    if not matches:
        return _Result(Truth.UNKNOWN, f"{name} is missing")
    states = {fact.state for fact in matches}
    values = {(type(fact.value), fact.value) for fact in matches if fact.state == "collected"}
    if "conflicting" in states or len(values) > 1 or ("absent" in states and values):
        return _Result(Truth.UNKNOWN, f"{name} has conflicting evidence", ids)
    gaps = states - {"collected", "absent"}
    if gaps:
        return _Result(Truth.UNKNOWN, f"{name} is {', '.join(sorted(gaps))}", ids)
    if "absent" in states:
        return _Result(Truth.FALSE, f"{name} is explicitly absent", ids)
    value = matches[0].value
    if value is None:
        return _Result(Truth.UNKNOWN, f"{name} has no recorded value", ids)
    expected = SCALAR_TYPES.get(FACT_TYPES[name], tuple)
    if type(value) is not expected:
        return _Result(Truth.UNKNOWN, f"{name} has an unexpected value type", ids)
    if condition.operator == "exists":
        return _Result(Truth.TRUE, f"{name} is recorded", ids)
    if condition.operator == "equals":
        matched = value == condition.value
    elif condition.operator == "contains":
        matched = condition.value in value
    else:
        raise ValueError(f"Unsupported operator {condition.operator}")
    truth = Truth.TRUE if matched else Truth.FALSE
    return _Result(truth, f"{name} recorded as {value!r}, {condition.operator} {condition.value!r} → {truth}", ids)


def _evaluate(condition: Condition, facts: tuple[Fact, ...]) -> _Result:
    if condition.fact is not None:
        return _check_fact(condition, facts)
    children = tuple(_evaluate(child, facts) for child in condition.children)
    results = {child.truth for child in children}
    if condition.operator == "not":
        truth = {Truth.TRUE: Truth.FALSE, Truth.FALSE: Truth.TRUE,
                 Truth.UNKNOWN: Truth.UNKNOWN}[children[0].truth]
    elif condition.operator == "all":
        truth = next(state for state in (Truth.FALSE, Truth.UNKNOWN, Truth.TRUE) if state in results)
    elif condition.operator == "any":
        truth = next(state for state in (Truth.TRUE, Truth.UNKNOWN, Truth.FALSE) if state in results)
    else:
        raise ValueError(f"Unsupported operator {condition.operator}")
    reasons = ", ".join(child.reason for child in children)
    ids = tuple(sorted({ref for child in children for ref in child.evidence_ids}))
    return _Result(truth, f"{condition.operator.upper()} ({reasons}) → {truth}", ids)


def evaluate(playbook: Playbook, snapshot: Snapshot) -> tuple[Decision, ...]:
    """Return one decision per evaluated action and rule."""
    validate_semantics(playbook)
    decisions = []
    rules = sorted(playbook.rules, key=lambda rule: rule.id)
    for record in sorted(snapshot.observations, key=lambda item: (item.import_id, item.position)):
        for rule in rules:
            result = _evaluate(rule.condition, record.facts)
            decisions.append(Decision(
                snapshot.project, snapshot.session_id, record.import_id, record.position,
                playbook.id, playbook.version, rule.id, result.truth, result.reason,
                result.evidence_ids, rule.review_message, record.action_id, record.sources,
            ))
    return tuple(decisions)
