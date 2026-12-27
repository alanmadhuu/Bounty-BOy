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
        # Independent toy states. No foreign request is transmitted.
        self.reply({"fixture": "bb-theme-v1", "path": self.path, "theme": theme,
                    "anonymous": transition(policy, False, supplied, context),
                    "missing": transition(policy, session, None, False),
                    "incorrect": transition(policy, session, "incorrect", False),
                    "session": session, "field": bool(field), "header": bool(header),
                    "origin": bool(self.headers.get("Origin")), "referer": bool(referer),
                    "fetch": fetch, "same_site": mode})


def matrix(path):
    """Consume only complete, lab-owned diagnostic receipts in a Burp export."""
    with Path(path).open("rb") as stream:
        raw = stream.read(2000001)
    if len(raw) > 2000000 or b"<!ENTITY" in raw.upper():
        raise ValueError("Expected a small lab export")
    book = load_playbook(ROOT / "playbooks/csrf/lab.yaml")
    forms, receipts = {}, {}
    for item in ElementTree.fromstring(raw).findall("item"):
        route = item.findtext("path")
        if route not in CASES or item.findtext("url") != ORIGIN + route:
            continue
        response = item.find("response")
        if response is None or response.get("base64") != "true":
            raise ValueError("Expected base64 lab responses")
        head, _, payload = b64decode(response.text).partition(b"\r\n\r\n")
        data = json.loads(payload)
        if not isinstance(data, dict):
            raise ValueError("Expected a lab object")
        if item.findtext("method") == "GET":
            if route in forms or b"Set-Cookie: bb_theme=example" not in head:
                raise ValueError("Expected one lab form and cookie per route")
            forms[route] = data
        elif item.findtext("method") == "POST":
            if route in receipts or data.get("fixture") != "bb-theme-v1" or data.get("path") != route:
                raise ValueError("Expected one lab receipt per route")
            states = ("theme", "anonymous", "missing", "incorrect")
            flags = ("session", "field", "header", "origin", "referer")
            if any(data.get(k) not in ("light", "dark") for k in states):
                raise ValueError("Incomplete theme observations")
            if any(type(data.get(k)) is not bool for k in flags):
                raise ValueError("Incomplete lab flags")
            receipts[route] = data
    if forms.keys() != CASES.keys() or receipts.keys() != CASES.keys():
        raise ValueError("Expected five lab forms and five receipts")
    rows = {}
    for route, result in receipts.items():
        labels = ["lab.response.session"]
        if forms[route]["token"]:
            labels.append("lab.response.token")
        if result["session"]:
            labels.append("lab.request.session")
        if result["header"] or result["field"]:
            labels.append("lab.request.token")
        saved = result["theme"] == "dark"
        checks = _observations(book, labels, {
            "USER-CHANGE": saved, "COOKIE-IDENTITY": saved and result["anonymous"] == "light",
            "UNPREDICTABLE": False, "TOKEN-FIELD": result["field"], "TOKEN-HEADER": result["header"],
            "SAMESITE": result["same_site"], "FETCH-SITE": result["fetch"],
            "ORIGIN": result["origin"], "REFERER": result["referer"],
        }, result["missing"] == result["incorrect"] == "light" if saved else None)
        rows[route] = checks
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
