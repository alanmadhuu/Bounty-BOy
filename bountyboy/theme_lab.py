"""Closed loopback exercise. Only the disposable theme model can be changed."""

import argparse
from base64 import b64decode
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from hashlib import sha256
import json
import re
from pathlib import Path
from xml.etree import ElementTree

from . import lab_audit
from .csrf_lab import ROOT, _observations
from .playbooks import load_playbook

ORIGIN = "http://127.0.0.1:39182"
CASES = {
    "/lab/protected/theme": ("field", "Lax", "token"),
    "/lab/unprotected/theme": ("absent", "None", "off"),
    "/lab/ignored/theme": ("field", "Lax", "off"),
    "/lab/header/theme": ("header", "Strict", "token"),
    "/lab/context/theme": ("absent", "None", "context"),
}
PAGE = """<!doctype html><meta charset=utf-8><title>Theme control lab</title>
<style>body{font:18px system-ui;max-width:46rem;margin:8vh auto;background:#13232c;color:#eef8fc}
button{font:inherit;padding:.6em 1em}li{padding:.6em}small{color:#bad5da}</style>
<h1>Theme control lab</h1><small>Disposable local sessions &middot; five controls</small>
<p><button>Run theme checks</button></p><ol></ol><output></output>
<script>
document.querySelector("button").onclick=async function(){
 this.disabled=true;
 for(const path of PATHS){
  const response=await fetch(path);
  const form=await response.json();
  const headers={"Content-Type":"application/json"};
  const body={theme:"dark"};
  if(form.lab_token)body.lab_token=form.lab_token;
  const token=response.headers.get("X-CSRF-Token");
  if(token)headers["X-CSRF-Token"]=token;
  const res=await fetch(path,{method:"POST",headers,body:JSON.stringify(body)});
  const item=document.createElement("li");
  item.textContent=path+" | "+(res.ok?(await res.json()).theme:"error "+res.status);
  document.querySelector("ol").append(item);
 }
 document.querySelector("output").textContent="Run complete";
};
</script>""".replace("PATHS", json.dumps(list(CASES)))


CONTROLS = {"theme.origin", "theme.token", "theme.context"}


def transition(policy, session_ok, supplied, context_ok, *, checks=None):
    if not session_ok:
        return "light"
    if policy == "token":
        if checks is not None:
            checks["theme.token"] = True
        if supplied != "sample":
            return "light"
    if policy == "context":
        if checks is not None:
            checks["theme.context"] = True
        if not context_ok:
            return "light"
    return "dark"


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, cookie=None, *, request_id=None, token_header=None):
        html = isinstance(body, str)
        raw = (body if html else json.dumps(body)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html" if html else "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        if cookie:
            self.send_header("Set-Cookie", cookie)
        if token_header:
            self.send_header("X-CSRF-Token", token_header)
        if request_id:
            self.send_header("X-Lab-Request-ID", request_id)
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.headers.get("Host") != ORIGIN[7:]:
            return self.send_error(403)
        if self.path == "/":
            return self.reply(PAGE)
        if self.path not in CASES:
            return self.send_error(404)
        location, mode, _ = CASES[self.path]
        cookie = f"bb_theme=example; Path={self.path}; SameSite={mode}; HttpOnly"
        if mode == "None":
            cookie += "; Secure"
        body = {"lab_token": "sample"} if location == "field" else {}
        self.reply(body, cookie, token_header="sample" if location == "header" else None)

    def do_POST(self):
        if self.path not in CASES or self.headers.get("Host") != ORIGIN[7:]:
            return self.send_error(404)
        checks = dict.fromkeys(CONTROLS, False)
        checks["theme.origin"] = True
        if self.headers.get("Origin") != ORIGIN or self.headers.get("Content-Type") != "application/json":
            return self.send_error(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 256:
                raise ValueError
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or body.get("theme") != "dark":
                raise ValueError
        except ValueError:
            return self.send_error(400)
        location, mode, policy = CASES[self.path]
        session = "bb_theme=example" in self.headers.get("Cookie", "").split("; ")
        header = self.headers.get("X-CSRF-Token")
        field = body.get("lab_token")
        supplied = field if location == "field" else header
        fetch = self.headers.get("Sec-Fetch-Site")
        referer = self.headers.get("Referer")
        context = fetch == "same-origin" and referer == ORIGIN + "/"
        theme = transition(policy, session, supplied, context, checks=checks)
        stream = getattr(self.server, "audit", None)
        key = lab_audit.record(stream, self.path, checks) if stream else None
        self.reply({"theme": theme}, request_id=key)


def _message(item, key):
    element = item.find(key)
    if element is None or not element.text or element.get("base64") not in ("true", "false"):
        raise ValueError("Expected encoded lab messages")
    if element.get("base64") == "true":
        raw = b64decode(element.text, validate=True)
    else:
        # XML parsers normalize line endings in plain Burp messages.
        raw = element.text.replace("\r\n", "\n").replace("\n", "\r\n").encode()
    head, separator, body = raw.partition(b"\r\n\r\n")
    if not separator:
        raise ValueError("Missing lab message boundary")
    return head.split(b"\r\n"), body


def _capture_reason(row, rule, labels):
    if row[rule.id] == "TRUE":
        return rule.review_message
    reasons = []
    if row["TOKEN-FIELD"] == "TRUE":
        reasons.append("The POST contained a lab_token body field.")
    if row["TOKEN-HEADER"] == "TRUE":
        reasons.append("The POST contained an X-CSRF-Token header.")
    if row["RESPONSE-TOKEN"] == "TRUE" and row["REQUEST-TOKEN"] == "FALSE":
        reasons.append("The GET response showed a demo token.")
    if row["REQUEST-TOKEN"] == row["RESPONSE-TOKEN"] == "FALSE" and "lab.theme.no-token" not in labels:
        reasons.append("The POST included fields beyond the theme.")
    if row["RESPONSE-SESSION"] == "FALSE":
        reasons.append("The GET response lacked the demo cookie.")
    if row["REQUEST-SESSION"] == "FALSE":
        reasons.append("The POST lacked the expected demo cookie.")
    if "lab.theme.dark-returned" not in labels:
        reasons.append("The response returned light.")
    return " ".join(reasons)


def _exchange_evidence(route, pair):
    """Compare the complete messages while accounting for route and capture time."""
    path = route.encode("ascii")
    evidence = []
    for method in ("GET", "POST"):
        if method not in pair:
            continue
        request, body = _message(pair[method], "request")
        target = method.encode("ascii") + b" " + path + b" "
        if request[0].startswith(target):
            request[0] = request[0].replace(target, method.encode("ascii") + b" <route> ", 1)
        response, result = _message(pair[method], "response")
        headers = []
        for line in response:
            if line.lower().startswith(b"date:"):
                continue
            if line.lower().startswith(b"set-cookie:"):
                line = line.replace(b"; Path=" + path + b";", b"; Path=<route>;")
            headers.append(line)
        evidence.append((tuple(request), body, tuple(headers), result))
    return tuple(evidence)


def _add_evidence_matches(rows, pairs):
    groups = {}
    for route, pair in pairs.items():
        groups.setdefault(_exchange_evidence(route, pair), []).append(route)
    for group in groups.values():
        for route in group:
            row = rows[route]
            row["XML-MATCHES"] = [other for other in group if other != route]
            row["XML-MATCH-REASON"] = _comparison_reason(row, len(group) > 1)


def _comparison_reason(row, matched):
    if not matched:
        return "No other route has the same GET and POST messages."
    reason = (
        "The GET and POST requests and responses match after accounting for "
        "the request target, cookie Path and response Date."
    )
    if row["REQUEST-TOKEN"] == "TRUE":
        reason += " The submissions carried a token. The messages cannot show whether it was checked."
    else:
        reason += " The submissions lacked a demo token. The messages cannot show whether the server used the context headers."
    return reason


def _collect(items, audited, records):
    """Index every item. Preserve variants and isolate unreadable messages."""
    pairs = {route: {} for route in CASES} if audited else {}
    positions = {}
    variants = {}
    problems = {}
    for index, item in enumerate(items, 1):
        route = item.findtext("path")
        method = item.findtext("method")
        status = item.findtext("status")
        entry = {"position": index, "state": "skipped", "reason": "Outside lab scope"}
        records.append(entry)
        if not route or item.findtext("url") != ORIGIN + route or (audited and route not in pairs):
            continue
        entry.update(route=route, method=method, status=status)
        if not re.fullmatch(r"(?:/[a-zA-Z0-9_-]+)+/?", route) or method not in ("GET", "POST"):
            entry["reason"] = "Landing page or unsupported lab request"
            continue
        pair = pairs.setdefault(route, {})
        refs = positions.setdefault(route, {}).setdefault(method, [])
        refs.append(index)
        if audited and (len(refs) > 1 or status != "200"):
            raise ValueError("Expected one successful GET and POST per audited route")
        missing = [key for key in ("request", "response") if not item.findtext(key)]
        if missing and audited:
            raise ValueError("Missing audited HTTP message")
        if missing:
            entry.update(state="missing", missing=missing, reason="Missing HTTP message")
            problems.setdefault(route, set()).add("Missing HTTP evidence")
            continue
        try:
            evidence = _exchange_evidence(route, {method: item})[0]
        except ValueError:
            if audited:
                raise
            entry.update(state="unreadable", reason="Missing or malformed HTTP message")
            problems.setdefault(route, set()).add("Unreadable exchange")
            continue
        entry.pop("reason")
        entry["state"] = "observed"
        versions = variants.setdefault((route, method), {})
        key = (status, evidence)
        if key in versions:
            entry.update(state="repeat", repeat_of=versions[key])
            continue
        if versions:
            (first_status, first), first_index = next(iter(versions.items()))
            parts = ("request_headers", "request_body", "response_headers", "response_body")
            changes = [name for name, old, new in zip(parts, first, evidence) if old != new]
            if first_status != status:
                changes.append("status")
            entry.update(state="conflict", differs_from=first_index, changed=changes)
            problems.setdefault(route, set()).add(f"Conflicting {method} exchanges")
        versions[key] = index
        if status != "200":
            problems.setdefault(route, set()).add("Missing status or non-200 response")
        pair.setdefault(method, item)
    return pairs, positions, problems


def _unresolved(reasons, refs):
    return {
        "REVIEW-CANDIDATE": "UNKNOWN",
        "CSRF-002": "UNKNOWN",
        "XML-POSITIONS": refs,
        "XML-ISSUES": sorted(reasons),
    }


def _evaluate_pair(route, pair, refs, book, review, explain, audit_context):
    if explain:
        rule = next(rule for rule in review.rules if rule.id == "REVIEW-CANDIDATE")
    form_headers, form_body = _message(pair["GET"], "response")
    headers, submission = _message(pair["POST"], "request")
    response_headers, result = _message(pair["POST"], "response")
    form = json.loads(form_body) if form_body.strip() else {}
    body, saved = map(json.loads, (submission, result))
    if not all(isinstance(obj, dict) for obj in (form, body, saved)):
        raise ValueError("Invalid theme exchange")
    if set(saved) != {"theme"} or saved["theme"] not in ("light", "dark"):
        raise ValueError("Expected a diagnostics-free theme response")
    if body.get("theme") != "dark":
        raise ValueError("Unexpected lab form")
    cookie = next((h for h in form_headers if h.startswith(b"Set-Cookie: bb_theme=")), b"")
    field = "lab_token" in body
    header = any(h.lower().startswith(b"x-csrf-token:") for h in headers)
    labels = []
    if cookie:
        labels.append("lab.response.session")
    cookies = [part.strip() for h in headers if h.lower().startswith(b"cookie:")
               for part in h.split(b":", 1)[1].split(b";")]
    if b"bb_theme=example" in cookies:
        labels.append("lab.request.session")
    issued = bool(form.get("token") or form.get("lab_token")) or any(
        h.lower().startswith(b"x-csrf-token:") for h in form_headers
    )
    if issued:
        labels.append("lab.response.token")
    if field or header:
        labels.append("lab.request.token")
    row = _observations(book, labels, {
        "USER-CHANGE": None, "COOKIE-IDENTITY": None, "UNPREDICTABLE": None,
        "TOKEN-FIELD": field, "TOKEN-HEADER": header,
        "SAMESITE": b"; SameSite=" in cookie if cookie else None,
        "FETCH-SITE": any(h.startswith(b"Sec-Fetch-Site:") for h in headers),
        "ORIGIN": any(h.startswith(b"Origin:") for h in headers),
        "REFERER": any(h.startswith(b"Referer:") for h in headers),
    })
    # Only the fixed demo's ordinary theme-only submission is eligible.
    if set(body) == {"theme"} and not header and not issued:
        labels.append("lab.theme.no-token")
    if saved["theme"] == "dark":
        labels.append("lab.theme.dark-returned")
    row.update(_observations(review, labels, {}))
    if explain:
        if any(len(items) > 1 for items in refs.values()):
            row["XML-POSITIONS"] = refs
        row["XML-REVIEW-REASON"] = _capture_reason(row, rule, labels)
        row["XML-LIMITS"] = (
            "The capture leaves token validation, Origin and context enforcement, "
            "cookie dependency and persistent state change unknown."
        )
    if audit_context is not None:
        audit_book, events, seen = audit_context
        row["CAPTURE-CANDIDATE"] = row["REVIEW-CANDIDATE"]
        row.update(lab_audit.coverage(audit_book, events, route, response_headers, seen))
    return row


def _assess_posts(route, refs, items, records, book, review):
    """Use XML order, including failed GETs, within one route and capture."""
    latest = None
    results = {}
    for index in sorted(refs.get("GET", []) + refs.get("POST", [])):
        entry = records[index - 1]
        if entry["method"] == "GET":
            latest = index
            continue
        positions = {"GET": [latest] if latest else [], "POST": [index]}
        issues = set()
        if latest is None:
            issues.add("No preceding GET for this route")
        for pos in positions["GET"] + [index]:
            source = records[pos - 1]
            if source.get("reason"):
                issues.add(f"Item {pos} {source['reason']}")
            if source["status"] != "200":
                issues.add(f"Item {pos} HTTP {source['status'] or 'unknown'} outside the successful theme exchange")
        if not issues:
            pair = {"GET": items[latest - 1], "POST": items[index - 1]}
            try:
                row = _evaluate_pair(route, pair, positions, book, review, True, None)
                row["XML-POSITIONS"] = positions
                results[index] = row
                continue
            except (ValueError, RecursionError):
                issues.add("Malformed or unsupported theme exchange")
        results[index] = _unresolved(issues, positions)
    return results


def _read_capture(path, audit=None, *, explain=False):
    """Read normal theme exchanges from the fixed loopback origin."""
    with Path(path).open("rb") as stream:
        raw = stream.read(2000001)
    if len(raw) > 2000000 or b"<!ENTITY" in raw.upper():
        raise ValueError("Expected a small lab export")
    book = load_playbook(ROOT / "playbooks/csrf/lab.yaml")
    review = load_playbook(ROOT / "playbooks/csrf/theme.yaml")
    audit_context = None
    if audit is not None:
        events = lab_audit.load_events(Path(audit), CASES, CONTROLS)
        audit_context = (load_playbook(ROOT / "playbooks/csrf/theme-audit.yaml"), events, set())
    records = []
    items = ElementTree.fromstring(raw).findall("item")
    pairs, positions, problems = _collect(items, audit is not None, records)
    rows = {}
    posts = {}
    for route, pair in pairs.items():
        refs = positions.get(route, {})
        issues = problems.get(route, set())
        if len(refs) != 2:
            if audit is not None:
                raise ValueError("Expected a complete GET and POST pair for each lab route")
            if not issues and "GET" in pair:
                headers, _ = _message(pair["GET"], "response")
                if not any(h.lower().startswith(b"set-cookie: bb_theme=") for h in headers):
                    for index in refs["GET"]:
                        records[index - 1].update(state="skipped", reason="Standalone GET without demo cookie")
                    continue
            issues.add("Incomplete GET and POST pair")
        if audit is not None:
            rows[route] = _evaluate_pair(route, pair, refs, book, review, explain, audit_context)
            continue
        observations = _assess_posts(route, refs, items, records, book, review)
        posts.update(observations)
        if not observations:
            rows[route] = _unresolved(issues, refs)
            continue
        first = next(iter(observations.values()))
        if issues or any("XML-ISSUES" in obs for obs in observations.values()):
            if all("XML-ISSUES" in obs for obs in observations.values()):
                for obs in observations.values():
                    issues.update(obs["XML-ISSUES"])
                row = _unresolved(issues, refs)
            else:
                row = {"XML-POSITIONS": refs, "XML-ISSUES": sorted(issues), "CSRF-002": "UNKNOWN"}
            row["POST-ASSESSMENTS"] = observations
            rows[route] = row
        else:
            row = dict(first)
            if not explain:
                row = {k: v for k, v in row.items() if not k.startswith("XML-")}
            elif any(len(values) > 1 for values in refs.values()):
                row["XML-POSITIONS"] = refs
            else:
                row.pop("XML-POSITIONS")
            rows[route] = row
    if not rows:
        raise ValueError("No loopback lab exchanges found")
    if explain:
        _add_evidence_matches(rows, {route: pairs[route] for route in rows if "XML-ISSUES" not in rows[route]})
    return rows, {"source": Path(path).name, "sha256": sha256(raw).hexdigest(), "items": records}, posts, items, book, review


def matrix(path, audit=None, *, explain=False):
    return _read_capture(path, audit, explain=explain)[0]


def _profile(book, review, checklist):
    profile = json.loads((ROOT / "playbooks/csrf/theme-profile.json").read_text(encoding="utf-8"))
    _validate_profile(profile, book, review, checklist)
    return profile


def _validate_profile(profile, book, review, checklist):
    if not isinstance(profile, dict):
        raise ValueError("Expected a lab profile object")
    for key in ("name", "category"):
        if not isinstance(profile.get(key), str) or not profile[key].strip():
            raise ValueError(f"Invalid lab profile {key}")
    for key in ("references", "requirements", "observations", "limitations", "expected_controls",
                "questions", "fixtures", "history"):
        values = profile.get(key)
        if not isinstance(values, list) or not values or not all(isinstance(v, str) and v.strip() for v in values):
            raise ValueError(f"Invalid lab profile {key}")
    version = profile.get("version")
    if type(version) is not int or version < 1 or not profile["history"][-1].startswith(f"{version} "):
        raise ValueError("Lab profile history mismatch")
    if profile.get("books") != {
        b.id: b.version for b in (book, review, checklist)
    }:
        raise ValueError("Lab profile version mismatch")
    if set(profile["questions"]) != {rule.id for rule in checklist.rules}:
        raise ValueError("Lab profile checklist mismatch")
    if not set(profile["observations"]) <= {rule.id for rule in book.rules}:
        raise ValueError("Unknown lab profile observation")


def grouped_review(path, *, include_evidence=False):
    """Summarize the fixed lab capture once per set of matching exchanges."""
    return grouped_capture(path, include_evidence=include_evidence)[0]


def grouped_capture(path, *, include_evidence=True):
    """Return the existing report and its per-POST observations from one read."""
    rows, evidence, posts, items, book, review = _read_capture(path, explain=True)
    unresolved = {route: row for route, row in rows.items() if row.get("REVIEW-CANDIDATE") == "UNKNOWN"}
    checklist = load_playbook(ROOT / "playbooks/csrf/theme-checklist.yaml")
    groups = []
    by_message = {}
    assessments = []
    for index, row in sorted(posts.items()):
        entry = evidence["items"][index - 1]
        route = entry["route"]
        gets = row["XML-POSITIONS"]["GET"]
        assessments.append({
            "post": index, "get": gets[0] if gets else None, "route": route,
            "status": entry["status"], "review": row["REVIEW-CANDIDATE"],
            "why": row.get("XML-REVIEW-REASON") or ". ".join(row["XML-ISSUES"]),
            "enforcement": row["CSRF-002"],
        })
        if "XML-ISSUES" in row:
            continue
        pair = {"GET": items[gets[0] - 1], "POST": items[index - 1]}
        key = _exchange_evidence(route, pair)
        if key in by_message:
            group = by_message[key]
            group["posts"].append(index)
            if route not in group["endpoints"]:
                group["endpoints"].append(route)
                group["comparison"] = _comparison_reason(row, True)
            continue
        markers = []
        if row["REQUEST-TOKEN"] == "TRUE":
            markers.append("lab.request.token")
        if row["REQUEST-SESSION"] == "TRUE":
            markers.append("lab.request.session")
        checks = _observations(checklist, markers, {
            "TOKEN-FIELD": row["TOKEN-FIELD"] == "TRUE",
            "TOKEN-HEADER": row["TOKEN-HEADER"] == "TRUE",
        })
        groups.append({
            "checklist": [rule.review_message for rule in checklist.rules if checks[rule.id] == "TRUE"],
            "endpoints": [route], "posts": [index],
            "review": row["REVIEW-CANDIDATE"],
            "why": row["XML-REVIEW-REASON"],
            "comparison": _comparison_reason(row, False),
            "enforcement": row["CSRF-002"],
        })
        by_message[key] = groups[-1]
    repeats = {route: row["XML-POSITIONS"] for route, row in rows.items() if "XML-POSITIONS" in row and "XML-ISSUES" not in row}
    return {
        **({"evidence": evidence, "post_assessments": assessments,
            "profile": _profile(book, review, checklist)} if include_evidence else {}),
        "unknown_posts": [obs for obs in assessments if obs["review"] == "UNKNOWN"],
        **({"unresolved": unresolved} if unresolved else {}),
        **({"repeated_exchanges": repeats} if repeats else {}),
        "shortlist": [group for group in groups if group["review"] == "TRUE"],
        "other_groups": [group for group in groups if group["review"] != "TRUE"],
        "xml_limits": next((row["XML-LIMITS"] for row in posts.values() if "XML-LIMITS" in row), "No complete, consistent theme pairs."),
    }, posts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--xml", type=Path, action="append")
    parser.add_argument("--audit", type=Path, help="Create a fresh local audit or read it with --xml")
    parser.add_argument("--grouped", action="store_true", help="Show the XML-only review shortlist and matching groups")
    args = parser.parse_args()
    if args.grouped:
        if not args.xml or args.audit:
            parser.error("--grouped requires --xml alone")
        reports = [grouped_review(path, include_evidence=True) for path in args.xml]
        print(json.dumps(reports[0] if len(reports) == 1 else {"sessions": reports}, indent=2))
        return
    if args.xml:
        if len(args.xml) != 1:
            parser.error("Use --grouped for multiple XML sessions")
        print(json.dumps(matrix(args.xml[0], args.audit, explain=True), indent=2))
        return
    with ThreadingHTTPServer(("127.0.0.1", 39182), Handler) as server:
        with args.audit.open("x", encoding="utf-8") if args.audit else nullcontext() as audit:
            print(ORIGIN, flush=True)
            server.audit = audit
            server.serve_forever()


if __name__ == "__main__":
    main()
