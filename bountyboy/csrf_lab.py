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


def _observations(book, markers, details, passed=None):
    # Evaluate only observations the fixture can answer. An absent association
    # (such as cookie identity in a GET) has no negative evidence.
    known = {key for key, value in details.items() if value is not None}
    labels = tuple(markers) + tuple(f"lab.{key.lower()}" for key in known if details[key])
    facts = [Fact("evidence.controls", labels)]
    if passed is not None:
        facts.append(Fact("csrf.test_passed", passed))
    checks = _checks(book, tuple(facts))
    for key in details.keys() - known:
        checks[key] = "UNKNOWN"
    return checks


def _toy_form(book, name, *, location, policy, same_site):
    """Fixed in-memory examples. The normal exchange and regression are independent."""
    token = "demo-form-value"
    session = "demo-session-value"
    site = "https://theme.invalid"
    response = {"session": session, "token": token if location else None}
    def token_fields(value):
        if location == "hidden field":
            return {"form": {"lab_token": value}, "headers": {}}
        if location == "custom header":
            return {"form": {}, "headers": {"X-CSRF-Token": value}}
        return {"form": {}, "headers": {}}

    normal = {"session": response["session"], **token_fields(response["token"]),
              "Origin": site, "Referer": site + "/form", "Sec-Fetch-Site": "same-origin"}

    def save(submission):
        if submission["session"] != session:
            return "light"
        supplied = (submission["form"].get("lab_token") if location == "hidden field"
                    else submission["headers"].get("X-CSRF-Token"))
        if policy == "token" and supplied != token:
            return "light"
        if policy == "context" and (submission["Origin"] != site
                                    or submission["Referer"] != site + "/form"
                                    or submission["Sec-Fetch-Site"] != "same-origin"):
            return "light"
        return "dark"

    approved = save(normal) == "dark"
    anonymous = save({**normal, "session": None}) == "dark"
    foreign = {**normal, "Origin": "https://other.invalid", "Referer": "https://other.invalid/",
               "Sec-Fetch-Site": "cross-site"}
    missing = save({**foreign, "form": {}, "headers": {}}) == "dark"
    wrong = save({**foreign, "form": {"lab_token": "other"}, "headers": {"X-CSRF-Token": "other"}}) == "dark"
    details = {"USER-CHANGE": approved, "COOKIE-IDENTITY": approved and not anonymous,
               "UNPREDICTABLE": False, "TOKEN-FIELD": bool(normal["form"].get("lab_token")),
               "TOKEN-HEADER": bool(normal["headers"].get("X-CSRF-Token")), "SAMESITE": same_site,
               "FETCH-SITE": normal["Sec-Fetch-Site"], "ORIGIN": bool(normal["Origin"]),
               "REFERER": bool(normal["Referer"])}
    markers = ["lab.request.session", "lab.response.session"]
    if response["token"]:
        markers.append("lab.response.token")
    if details["TOKEN-FIELD"] or details["TOKEN-HEADER"]:
        markers.append("lab.request.token")
    checks = _observations(book, markers, details, not (missing or wrong) if approved else None)
    if not approved:
        reason = "The normal save failed. The test is inconclusive."
    elif missing or wrong:
        reason = "The simulated foreign submission changed the theme."
        reason += " The form ignored its token." if location else " The form required no token."
    elif policy == "context":
        reason = "The toy context checks rejected both foreign submissions."
    else:
        reason = "The toy token check rejected missing and incorrect tokens."
    return {"path": f"/lab/{name}/theme", "method": "POST", "checks": checks,
            "same_site": same_site, "token_location": location, "fetch_site": normal["Sec-Fetch-Site"],
            "regression": {"normal_saved": approved, "anonymous_saved": anonymous,
                           "missing_saved": missing, "incorrect_saved": wrong},
            "flagged": checks["CSRF-002"] == "FALSE", "reason": reason}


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
    # The pinned XML has no context headers or session cookie attributes.
    return _observations(book, markers, {
        "USER-CHANGE": None, "COOKIE-IDENTITY": None, "UNPREDICTABLE": None,
        "TOKEN-FIELD": False, "TOKEN-HEADER": False, "SAMESITE": None,
        "FETCH-SITE": False, "ORIGIN": False, "REFERER": False,
    })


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
        _toy_form(lab, "protected", location="hidden field", policy="token", same_site="Lax"),
        _toy_form(lab, "unprotected", location=None, policy="none", same_site="None"),
        _toy_form(lab, "ignored", location="hidden field", policy="none", same_site="Lax"),
        _toy_form(lab, "header", location="custom header", policy="token", same_site="Strict"),
        _toy_form(lab, "context", location=None, policy="context", same_site="None"),
    ]

    def legacy_checks(case):
        passed = case["checks"]["CSRF-002"] == "TRUE"
        return _checks(book, (Fact("csrf.test_passed", passed),))

    protected, unprotected = cases[:2]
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
    yield "Normal exchange | user change | cookie identity | SameSite | token | unpredictable | Sec-Fetch-Site | Origin | Referer"
    for case in data["cases"]:
        check = case["checks"]
        yield " | ".join([case["path"], check["USER-CHANGE"], check["COOKIE-IDENTITY"],
                          case["same_site"], case["token_location"] or "absent", check["UNPREDICTABLE"],
                          case["fetch_site"], check["ORIGIN"], check["REFERER"]])
    yield "Fixed dummy values. Cookie policy is descriptive. Browser delivery is outside this simulation."
    for case in data["cases"]:
        label = {"FALSE": "FLAG", "TRUE": "PASS", "UNKNOWN": "UNKNOWN"}[case["checks"]["CSRF-002"]]
        yield f"{label} {case['method']} {case['path']} | {case['reason']}"
