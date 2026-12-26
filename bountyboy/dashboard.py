"""Local session and review dashboard. Launch with python -m bountyboy.dashboard --root PROJECTS."""

import argparse
import hmac
import json
import re
import secrets
import sqlite3
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .dashboard_archive import compare, documents, history, replay
from .dashboard_import import Previews, post
from .dashboard_mapping import live
from .dashboard_reviews import review_plan
from .coverage import CoverageStatus
from .history import HistoryError, list_runs, load_run
from .dashboard_details import action_table, source_links, text
from .reports import report_data
from .storage import ProjectStore, validate_name


ASSETS = Path(__file__).with_name("dashboard_assets")


def options(items, *, metadata=False):
    display = escape if metadata else text
    return "".join(f'<option value="{escape(key)}">{display(label)}</option>' for key, label in items)


def projects(store):
    if not store.root.is_dir():
        return ""
    names = []
    for folder in sorted(store.root.iterdir()):
        if not (folder / "project.db").is_file():
            continue
        try:
            with store.open(folder.name, readonly=True):
                names.append((folder.name, folder.name))
        except (ValueError, OSError, sqlite3.Error):
            continue
    return options(names)


def scope(store, project):
    with store.open(project, readonly=True) as db:
        return ", ".join(row[0] for row in db.execute("SELECT origin FROM origins ORDER BY origin"))


def sessions(store, project):
    with store.open(project, readonly=True) as db:
        names = {row[0] for row in db.execute("SELECT name FROM sessions")}
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='review_runs'").fetchone():
            names.update(row[0] for row in db.execute("SELECT DISTINCT session_id FROM review_runs"))
    return options((name, name) for name in sorted(names))


def runs(store, project, session):
    validate_name(session, "session ID")
    entries = list_runs(store, project, session, readonly=True)
    if not entries:
        with store.open(project, readonly=True) as db:
            if not db.execute("SELECT 1 FROM sessions WHERE name=?", (session,)).fetchone():
                raise LookupError
    return options(((rid, f"{stamp[:19].replace('T', ' ')} UTC · {rid[:8]}")
                   for rid, stamp in reversed(entries)), metadata=True)


def reviewer_panel(data):
    notes = "".join(f'<li><strong>{text(note["reviewer"])}</strong> · {text(note["disposition"] or "Note")}'
                    f'<p>{text(note["note"])}</p></li>' for note in data.get("notes", ()))
    findings = []
    for finding in data.get("findings", ()):
        links = ", ".join(f'{text(c["playbook_id"])} · Action {c["action_id"]} · {text(c["rule_id"])}'
                          for c in finding["checks"])
        findings.append(f'<li><strong>{text(finding["id"])}</strong> · {links}</li>')
    options = []
    verified = {item["id"] for item in data.get("evidence", ())
                if item["origin"] == "local_suite" and item["output_verified"] and item["outcome"] == "fail"}
    for book in data["playbooks"]:
        for item in book["decisions"]:
            if item["result"] != "FALSE" or not verified.intersection(item["evidence_ids"]):
                continue
            key = [book["playbook_id"], item["action_id"], item["rule_id"]]
            value = escape(json.dumps(key))
            options.append(f'<label class="choice"><input type="checkbox" name="checks" value="{value}">'
                           f'{text(key[0])} · Action {key[1]} · {text(key[2])} · {text(item["result"])}</label>')
    confirmation = ""
    if options:
        confirmation = f"""<details><summary>Confirm a finding</summary>
            <form id="confirm-form">
              <fieldset><legend>Checks to link to one finding</legend>{''.join(options)}</fieldset>
              <div class="entry-fields">
                <label>Finding ID<input name="finding" required></label>
                <label>Reviewer<input name="reviewer" required></label>
                <label>Rationale<textarea name="rationale" required></textarea></label>
              </div>
              <label class="choice"><input type="checkbox" name="confirmed" required>
                I verified the finding and its impact. Save a new review with this decision.</label>
              <button>Confirm and save</button>
            </form></details>"""
    for task in data.get("tasks", ()):
        details = "".join(f'<p>{text(event["verdict"] or event["state"])} | {text(event["reason"])} | '
                          f'{text(event["impact"])} | {text(event["limitations"])} | '
                          f'Evidence {text(", ".join(map(str, event["evidence"])))}</p>'
                          for event in task["events"])
        findings.append(f'<li>{text(task["task"])} | {text(task["reviewer"])} | '
                        f'{text(task["state"])} | {text(task.get("description") or "")}{details}</li>')
    return f"""<section class="panel" id="reviewer-panel"><h2>Reviewer decisions</h2>
        <ul class="records">{''.join(findings)}{notes or '<li>No reviewer notes.</li>'}</ul>
        <details><summary>Add note</summary>
          <form class="entry-fields" id="note-form">
            <label>Reviewer<input name="reviewer" required></label>
            <label>Disposition<select name="disposition"><option value="">Note</option>
              <option>open</option><option>accepted</option><option>dismissed</option></select></label>
            <label>Note<textarea name="note" required></textarea></label>
            <button>Record note</button>
          </form>
        </details>{confirmation}</section>"""


def overview(data):
    counts = data["counts"]
    if sum(counts.values()) != data["selected"]:
        raise HistoryError("Inconsistent coverage")
    context = " · ".join(text(data[key]) for key in ("role", "build", "environment") if data[key])
    metrics = (("Visited actions", len(data["manual_actions"])), ("Skipped", len(data["skipped"])),
               ("Captures", len(data["captures"])), ("Unmapped", sum(
                   capture["action_id"] is None for capture in data["captures"])))
    summary = "".join(f'<div><dt>{label}</dt><dd>{count}</dd></div>' for label, count in metrics)
    statuses = "".join(
        f'<button type="button" data-status="{status}" aria-pressed="false">'
        f'<span>{status.value.capitalize()}</span><strong>{counts[status.value]}</strong></button>'
        for status in CoverageStatus
    )
    rows = []
    for book in data["playbooks"]:
        decisions = book["decisions"]
        resolved = sum(d["result"] != "UNKNOWN" for d in decisions)
        unknown = sum(g["rule_id"] is not None for g in book["gaps"])
        status = text(book["status"])
        rows.append(f'<tr data-status="{status}"><th scope="row">{text(book["playbook_id"])} '
                    f'<small>v{book["version"]}</small></th><td><span class="status">{status.capitalize()}</span>'
                    f'</td><td>{resolved}</td><td>{unknown}</td></tr>')
        if book["error"]:
            rows.append(f'<tr data-status="{status}"><td colspan="4" role="alert">{text(book["error"])}</td></tr>')
    if not rows:
        rows.append('<tr><td colspan="4">No playbooks selected.</td></tr>')
    skipped = "".join(f"<li>{text(note)}</li>" for note in data["skipped"])
    skipped_details = f"<details><summary>Skipped actions</summary><ul>{skipped}</ul></details>" if skipped else ""
    gaps = list(data["import_gaps"])
    for book in data["playbooks"]:
        gaps.extend(g for g in book["gaps"] if g not in data["import_gaps"])
    names = {a["action_id"]: a["note"] for a in data["manual_actions"]}
    gap_rows = []
    for gap in gaps:
        action = gap["action_id"]
        name = names.get(action)
        label = f"Action {action} · {text(name)}" if name is not None else "Capture"
        refs = source_links(gap["sources"])
        rule = text(gap["rule_id"]) if gap["rule_id"] else ""
        gap_rows.append(f"<li><strong>{label}</strong><span>{rule} {refs}</span>"
                        f"<p>{text(gap['reason'])}</p></li>")
    return f"""<header class="review-head"><div><p class="eyebrow">Saved review</p>
        <h1>{text(data['project'])} <span>/</span> {text(data['session_id'])}</h1>
        <p class="context">{context}</p></div>
        <div class="stamp"><time>{escape(data['captured_at'][:19].replace('T', ' '))} UTC</time>
        <code>{escape(data['run_id'])}</code></div></header>
        <section class="totals" aria-label="Review totals">
        <div><span>Review items</span><strong>{data['review_items']}</strong></div>
        <div><span>Confirmed findings</span><strong>{data['confirmed_findings']}</strong></div>
        <dl>{summary}</dl></section>
        <section class="panel"><div class="heading"><h2>Playbook coverage</h2>
        <p>{data['installed']} installed · {data['selected']} selected</p></div>
        <div class="statuses" aria-label="Filter playbooks">{statuses}</div>
        <div class="table-wrap"><table id="coverage"><thead><tr><th>Playbook</th><th>Coverage</th>
        <th>Evaluated</th><th>Unknown</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
        <p id="empty-filter" hidden>No playbooks match this status.</p></section>
        <section class="panel"><div class="heading"><h2>Evidence gaps</h2><p>{len(gaps)} unresolved</p></div>
        <ul class="gaps">{''.join(gap_rows) or '<li>No unresolved checks in this review.</li>'}</ul>
        {skipped_details}</section>
        {action_table(data)}
        {reviewer_panel(data)}"""


def review(store, project, session, run_id):
    validate_name(session, "session ID")
    if not re.fullmatch(r"[a-f0-9]{32}", run_id):
        raise LookupError
    run = load_run(store, project, run_id, readonly=True)
    if run.session_id != session:
        raise LookupError
    return overview(report_data(run))


class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        # Avoid recording project IDs, request parameters or credentials.
        pass

    def send_content(self, status, body, content_type="text/html"):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        origin = self.server.origin
        if (self.headers.get("Host") != origin.removeprefix("http://")
                or self.headers.get("Origin") != origin
                or self.headers.get("Sec-Fetch-Site") == "cross-site"
                or not hmac.compare_digest(self.headers.get("X-Dashboard-Token", "").encode(),
                                           self.server.token.encode())):
            return self.send_content(403, "Request denied", "text/plain")
        post(self)

    def do_GET(self):
        origin = self.server.origin
        if (self.headers.get("Host") != origin.removeprefix("http://")
                or self.headers.get("Origin", origin) != origin
                or self.headers.get("Sec-Fetch-Site") == "cross-site"):
            return self.send_content(403, "Request denied", "text/plain")
        url = urlsplit(self.path)
        assets = {"/": ("index.html", "text/html"), "/dashboard.css": ("dashboard.css", "text/css")}
        for script in ("dashboard.js", "imports.js", "mapping.js", "reviews.js", "archive.js"):
            assets["/" + script] = (script, "text/javascript")
        if url.path in assets:
            filename, kind = assets[url.path]
            return self.send_content(200, (ASSETS / filename).read_text(encoding="utf-8"), kind)
        if not hmac.compare_digest(self.headers.get("X-Dashboard-Token", "").encode(),
                                   self.server.token.encode()):
            return self.send_content(403, "Open the dashboard using its launch link.", "text/plain")
        endpoints = {"/history": (history, ("project",)),
                     "/replay": (replay, ("project", "session", "run")),
                     "/compare": (compare, ("project", "session", "run", "other_session", "other")),
                     "/documents": (documents, ("project", "session", "run", "name")),
                     "/plan": (review_plan, ("project", "session", "base")),
                     "/live": (live, ("project", "session")), "/scope": (scope, ("project",)),
                     "/projects": (projects, ()), "/sessions": (sessions, ("project",)),
                     "/runs": (runs, ("project", "session")), "/review": (review, ("project", "session", "run"))}
        if url.path not in endpoints:
            return self.send_content(404, "Unavailable", "text/plain")
        handler, fields = endpoints[url.path]
        try:
            params = parse_qs(url.query, max_num_fields=5)
            if set(params) != set(fields) or any(len(values) != 1 for values in params.values()):
                raise LookupError
            content = handler(self.server.store, *(params[key][0] for key in fields))
        except HistoryError as exc:
            if str(exc) == "Review run not found":
                return self.send_content(404, "Saved review unavailable.", "text/plain")
            return self.send_content(409, "Damaged archive. The saved review or its snapshot is missing or invalid.", "text/plain")
        except sqlite3.OperationalError:
            return self.send_content(404, "Project unavailable.", "text/plain")
        except (KeyError, TypeError, IndexError, sqlite3.DatabaseError):
            return self.send_content(409, "Damaged archive.", "text/plain")
        except (LookupError, ValueError, OSError):
            return self.send_content(404, "Project, session or review unavailable.", "text/plain")
        self.send_content(200, content, "application/json" if url.path in ("/live", "/plan", "/history", "/replay", "/compare", "/documents") else "text/html")


def create_server(root, port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), DashboardHandler)
    server.previews = Previews()
    server.store = ProjectStore(root)
    server.token = secrets.token_urlsafe(32)
    server.origin = f"http://127.0.0.1:{server.server_port}"
    return server


def main():
    parser = argparse.ArgumentParser(description="BountyBoy sessions and saved reviews")
    parser.add_argument("--root", required=True, type=Path, help="Folder containing the project directories")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    with create_server(args.root, args.port) as server:
        print(f"Open {server.origin}/#{server.token}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
