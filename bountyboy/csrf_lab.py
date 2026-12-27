"""Offline teaching exercise for the fixed, bundled loopback capture."""

from base64 import b64decode
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree

from .playbooks import load_playbook
from .reasoning import Fact, Observation, Snapshot, evaluate

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/burp-demo.xml"
DIGEST = "56368fa1d125d7ebe02e9ad18963d4d897665167ce9eff8a87a4395f613324ba"


def _checks(book, facts):
    observation = Observation(1, 1, facts, action_id=1)
    decisions = evaluate(book, Snapshot("lab", "demo", (observation,)))
    return {d.rule_id: d.result.value for d in decisions}


def _theme_regression(require_approval):
    theme = "light"

    def save(value, approved):
        nonlocal theme
        if approved or not require_approval:
            theme = value

    save("dark", approved=False)
    rejected = theme == "light"
    save("dark", approved=True)
    return rejected and theme == "dark"


def exercise():
    raw = FIXTURE.read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Expected the original bundled Burp demo")
    book = load_playbook(ROOT / "playbooks/csrf/setup.yaml")
    rows = {}
    for position, item in enumerate(ElementTree.fromstring(raw), 1):
        path = item.findtext("path").split("?")[0]
        request = b64decode(item.findtext("request"), validate=True)
        response = b64decode(item.findtext("response"), validate=True)
        method = request.split(b" ", 1)[0].decode("ascii")
        status = int(response.split(b" ", 2)[1])
        key = (method, path, status)
        if key not in rows:
            reason = ("The demo returns form data. No settings update was captured."
                      if path == "/settings" else "The demo redirects to Settings. No update was captured.")
            rows[key] = dict(method=method, path=path, status=status, positions=[],
                             checks=_checks(book, ()), reason=reason)
        rows[key]["positions"].append(position)

    # A deliberately broken toy form changes its in-memory state without approval.
    # This is independent of the XML and never becomes project evidence.
    simulated = _checks(book, (Fact("csrf.test_passed", _theme_regression(False)),))
    protected = _checks(book, (Fact("csrf.test_passed", _theme_regression(True)),))
    return {"playbook": book.id, "version": book.version, "capture": list(rows.values()),
            "simulation": {"action": "Save theme", "checks": simulated, "protected": protected,
                           "reason": "The simulated form changed the theme without approval."}}


def describe(data):
    yield f"Bundled Burp demo | {data['playbook']} v{data['version']}"
    for row in data["capture"]:
        refs = ", ".join(map(str, row["positions"]))
        yield f"{row['method']} {row['path']} | {row['status']} | items {refs}"
        yield f"  {row['reason']}"
        yield "  " + " | ".join(f"{key} {value}" for key, value in row["checks"].items())
    yield "Capture: no failed checks. Enforcement remains unknown."
    demo = data["simulation"]
    yield f"Separate simulation | {demo['action']} | CSRF-002 {demo['checks']['CSRF-002']}"
    yield demo["reason"]
    yield f"Protected simulation | CSRF-002 {demo['protected']['CSRF-002']} | Only approved changes persisted."
