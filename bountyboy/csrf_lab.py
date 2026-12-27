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


def _toy_form(book, name, *, issue_token, enforce):
    """Pair a toy form response with its normal submission in memory."""
    session = "demo-session-value"
    token = "demo-form-value"
    response = {"cookies": {"lab_session": session}, "form": {}}
    if issue_token:
        response["form"]["lab_token"] = token
    request = {"cookies": response["cookies"].copy(), "form": response["form"].copy()}
    markers = []
    for direction, message in (("response", response), ("request", request)):
        if message["cookies"].get("lab_session"):
            markers.append(f"lab.{direction}.session")
        if message["form"].get("lab_token"):
            markers.append(f"lab.{direction}.token")

    def saved_theme(submission):
        if submission["cookies"].get("lab_session") != session:
            return "light"
        if enforce and submission["form"].get("lab_token") != token:
            return "light"
        return "dark"

    missing = saved_theme({**request, "form": {}})
    wrong = saved_theme({**request, "form": {"lab_token": "other"}})
    valid = saved_theme(request)
    passed = missing == wrong == "light" and valid == "dark"
    checks = _checks(book, (Fact("evidence.controls", tuple(markers)), Fact("csrf.test_passed", passed)))
    if valid != "dark":
        reason = "The normal save failed. The control test is inconclusive."
    elif missing == "dark" and wrong == "dark":
        reason = "Both missing and incorrect tokens allowed a theme change."
    else:
        reason = "Only the matching token allowed a theme change."
    return {"path": f"/lab/{name}/theme", "method": "POST", "checks": checks,
            "flagged": valid == "dark" and checks["CSRF-002"] == "FALSE", "reason": reason}


def _capture_markers(book, request, response):
    """Interpret only the pinned demo's exact message conventions."""
    markers = []
    if b"Cookie: lab_session=" in request.split(b"\r\n\r\n", 1)[0]:
        markers.append("lab.request.session")
    if b"Set-Cookie: lab_session=" in response.split(b"\r\n\r\n", 1)[0]:
        markers.append("lab.response.session")
    if request.partition(b"\r\n\r\n")[2] == b"lab_token=demo-token":
        markers.append("lab.request.token")
    if response.partition(b"\r\n\r\n")[2] == b"demo-token":
        markers.append("lab.response.token")
    return _checks(book, (Fact("evidence.controls", tuple(markers)),))


def exercise():
    raw = FIXTURE.read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Expected the original bundled Burp demo")
    book = load_playbook(ROOT / "playbooks/csrf/setup.yaml")
    lab = load_playbook(ROOT / "playbooks/csrf/lab.yaml")
    rows = {}
    for position, item in enumerate(ElementTree.fromstring(raw), 1):
        path = item.findtext("path").split("?")[0]
        request = b64decode(item.findtext("request"), validate=True)
        response = b64decode(item.findtext("response"), validate=True)
        method = request.split(b" ", 1)[0].decode("ascii")
        status = int(response.split(b" ", 2)[1])
        markers = _capture_markers(lab, request, response)
        key = (method, path, status, tuple(markers.items()))
        if key not in rows:
            reason = ("The demo returns form data. No settings update was captured."
                      if path == "/settings" else "The demo redirects to Settings. No update was captured.")
            rows[key] = dict(method=method, path=path, status=status, positions=[],
                             checks=_checks(book, ()), markers=markers, reason=reason)
        rows[key]["positions"].append(position)

    cases = [
        _toy_form(lab, "protected", issue_token=True, enforce=True),
        _toy_form(lab, "unprotected", issue_token=False, enforce=False),
        _toy_form(lab, "ignored", issue_token=True, enforce=False),
    ]

    def legacy_checks(case):
        passed = case["checks"]["CSRF-002"] == "TRUE"
        return _checks(book, (Fact("csrf.test_passed", passed),))

    protected, unprotected, _ = cases
    return {"playbook": book.id, "version": book.version, "capture": list(rows.values()),
            "lab_playbook": lab.id, "lab_version": lab.version, "cases": cases,
            "simulation": {"action": "Save theme",
                           "checks": legacy_checks(unprotected),
                           "protected": legacy_checks(protected),
                           "reason": unprotected["reason"]}}


def _markers(checks):
    return " | ".join(f"{key} {value}" for key, value in checks.items() if key != "CSRF-002")


def describe(data):
    yield f"Bundled Burp demo | {data['playbook']} v{data['version']}"
    for row in data["capture"]:
        refs = ", ".join(map(str, row["positions"]))
        yield f"{row['method']} {row['path']} | {row['status']} | items {refs}"
        yield f"  {_markers(row['markers'])}"
        yield f"  {row['reason']}"
        yield "  " + " | ".join(f"{key} {value}" for key, value in row["checks"].items())
    yield "Capture: no failed checks. Enforcement remains unknown."
    yield f"Separate simulation | {data['lab_playbook']} v{data['lab_version']}"
    for case in data["cases"]:
        label = "FLAG" if case["flagged"] else "PASS"
        yield f"{label} {case['method']} {case['path']} | {case['reason']}"
        yield f"  {_markers(case['checks'])}"
