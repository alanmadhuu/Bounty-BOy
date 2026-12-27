"""Closed loopback exercise. Only the disposable theme model can be changed."""

import argparse
from base64 import b64decode
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from xml.etree import ElementTree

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
  const form=await (await fetch(path)).json();
  const headers={"Content-Type":"application/json"};
  const body={theme:"dark"};
  if(form.location==="field")body.lab_token=form.token;
  if(form.location==="header")headers["X-CSRF-Token"]=form.token;
  const res=await fetch(path,{method:"POST",headers,body:JSON.stringify(body)});
  const item=document.createElement("li");
  item.textContent=path+" | "+(res.ok?(await res.json()).theme:"error "+res.status);
  document.querySelector("ol").append(item);
 }
 document.querySelector("output").textContent="Run complete";
};
</script>""".replace("PATHS", json.dumps(list(CASES)))


def transition(policy, session_ok, supplied, context_ok):
    if not session_ok or (policy == "token" and supplied != "sample") or (policy == "context" and not context_ok):
        return "light"
    return "dark"


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, cookie=None):
        html = isinstance(body, str)
        raw = (body if html else json.dumps(body)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html" if html else "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        if cookie:
            self.send_header("Set-Cookie", cookie)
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
        self.reply({"location": location, "token": "sample" if location != "absent" else None}, cookie)

    def do_POST(self):
        if self.path not in CASES or self.headers.get("Host") != ORIGIN[7:]:
            return self.send_error(404)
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
        theme = transition(policy, session, supplied, context)
        self.reply({"theme": theme})


def _message(item, key):
    element = item.find(key)
    if element is None or element.get("base64") != "true" or not element.text:
        raise ValueError("Expected base64 lab messages")
    head, separator, body = b64decode(element.text, validate=True).partition(b"\r\n\r\n")
    if not separator:
        raise ValueError("Missing lab message boundary")
    return head.split(b"\r\n"), body


def matrix(path):
    """Read normal exchanges from this fixed loopback exercise only."""
    with Path(path).open("rb") as stream:
        raw = stream.read(2000001)
    if len(raw) > 2000000 or b"<!ENTITY" in raw.upper():
        raise ValueError("Expected a small lab export")
    book = load_playbook(ROOT / "playbooks/csrf/lab.yaml")
    pairs = {route: {} for route in CASES}
    for item in ElementTree.fromstring(raw).findall("item"):
        route = item.findtext("path")
        if route not in pairs or item.findtext("url") != ORIGIN + route:
            continue
        method = item.findtext("method")
        if method not in ("GET", "POST") or method in pairs[route]:
            raise ValueError("Expected exactly one GET and POST per lab route")
        if item.findtext("status") != "200":
            raise ValueError("Incomplete normal lab exchange")
        pairs[route][method] = item
    rows = {}
    for route, pair in pairs.items():
        if len(pair) != 2:
            raise ValueError("Expected five complete lab exchanges")
        form_headers, form_body = _message(pair["GET"], "response")
        headers, submission = _message(pair["POST"], "request")
        _, result = _message(pair["POST"], "response")
        form, body, saved = map(json.loads, (form_body, submission, result))
        if not all(isinstance(obj, dict) for obj in (form, body, saved)):
            raise ValueError("Invalid theme exchange")
        if set(saved) != {"theme"} or saved["theme"] not in ("light", "dark"):
            raise ValueError("Expected a diagnostics-free theme response")
        if body.get("theme") != "dark" or form.get("location") not in ("field", "header", "absent"):
            raise ValueError("Unexpected lab form")
        cookie = next((h for h in form_headers if h.startswith(b"Set-Cookie: bb_theme=")), b"")
        field = bool(body.get("lab_token"))
        header = b"X-CSRF-Token: sample" in headers
        labels = []
        if cookie:
            labels.append("lab.response.session")
        if b"Cookie: bb_theme=example" in headers:
            labels.append("lab.request.session")
        if form.get("token"):
            labels.append("lab.response.token")
        if field or header:
            labels.append("lab.request.token")
        rows[route] = _observations(book, labels, {
            "USER-CHANGE": None, "COOKIE-IDENTITY": None, "UNPREDICTABLE": None,
            "TOKEN-FIELD": field, "TOKEN-HEADER": header,
            "SAMESITE": b"; SameSite=" in cookie if cookie else None,
            "FETCH-SITE": any(h.startswith(b"Sec-Fetch-Site:") for h in headers),
            "ORIGIN": any(h.startswith(b"Origin:") for h in headers),
            "REFERER": any(h.startswith(b"Referer:") for h in headers),
        })
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--xml", type=Path)
    args = parser.parse_args()
    if args.xml:
        print(json.dumps(matrix(args.xml), indent=2))
        return
    with ThreadingHTTPServer(("127.0.0.1", 39182), Handler) as server:
        print(ORIGIN, flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
