"""Command-line workflow for local BountyBoy projects."""

import argparse
import json
import sqlite3
import sys
from concurrent.futures import CancelledError
from dataclasses import asdict
from pathlib import Path

from .actions import preview_reconciliation, reconcile_action
from .coverage import FindingLink
from .csrf import record_csrf_evidence
from .history import _save, add_review_note, compare_runs, list_runs, load_run, replay_run, rerun_on_snapshot, save_run
from .knowledge import inventory
from . import library, tasks
from .playbooks import load_playbook
from .privacy import preview_text
from .regression import import_output, require_cases, set_context, supersede_run
from .matrix import display_matrix, evidence_matrix
from .reports import export_reports
from .sessions import ImportLimits, preview_burp, save_preview, start_session
from .storage import ProjectStore, validate_name


CSRF = Path(__file__).resolve().parents[1] / "playbooks" / "csrf" / "setup.yaml"


def _source(value):
    try:
        batch, position = map(int, value.split("/"))
        if batch > 0 and position > 0:
            return batch, position
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("Expected import/position, such as 1/2")


def parser():
    root = argparse.ArgumentParser(prog="bountyboy", description="Offline project and evidence review")
    root.add_argument("--root", default="projects", help="Project directory (default: projects)")
    commands = root.add_subparsers(dest="command", required=True)

    lab = commands.add_parser("csrf-lab", help="Explain the bundled loopback CSRF exercise")
    lab.add_argument("--json", action="store_true")

    def command(name, help_text, *, session=True):
        sub = commands.add_parser(name, help=help_text)
        sub.add_argument("project")
        if session:
            sub.add_argument("session")
        return sub

    commands.add_parser("projects", help="List project IDs")
    create = command("create", "Create a project with approved origins", session=False)
    create.add_argument("origins", nargs="+")
    session = command("session", "Log a manual browsing session")
    session.add_argument("--role", required=True)
    session.add_argument("--action", action="append", default=[])
    session.add_argument("--skip", action="append", default=[])
    for name in ("preview", "import"):
        sub = command(name, "Inspect a Burp XML export" if name == "preview" else "Preview and save a Burp XML export")
        sub.add_argument("file", type=Path)
        sub.add_argument("--route", action="append", default=[], metavar="PATH=LABEL")
        sub.add_argument("--max-bytes", type=int, default=ImportLimits().max_bytes)
        sub.add_argument("--max-records", type=int, default=ImportLimits().max_records)
        if name == "import":
            sub.add_argument("--save", action="store_true", required=True, help="Commit the preview")
    command("inventory", "Show manual actions, source links, overlaps and missing captures")
    mapping = command("map", "Link source records to a manual action")
    mapping.add_argument("action", type=int)
    mapping.add_argument("--source", action="append", type=_source, default=[])
    mapping.add_argument("--version")
    mapping.add_argument("--inapplicable", action="store_true")
    context = command("context", "Set the expected regression build and environment")
    context.add_argument("build")
    context.add_argument("environment")
    cases = command("cases", "Declare required regression cases")
    cases.add_argument("source", type=_source)
    cases.add_argument("cases", nargs="+")
    document = command("document", "Attach CSRF documentation")
    document.add_argument("source", type=_source)
    document.add_argument("version", nargs="?", help="Defaults to the mapped application version")
    document.add_argument("label")
    document.add_argument("summary")
    result = command("result", "Import a sanitized local suite result from project evidence")
    result.add_argument("--source", type=_source, help="Require this capture and current local context")
    result.add_argument("reference", help="Output reference without the .json extension")
    resolve = command("resolve", "Supersede a conflicting suite result")
    resolve.add_argument("old", type=int)
    resolve.add_argument("new", type=int)
    resolve.add_argument("reviewer")
    resolve.add_argument("rationale")
    review = command("review", "Save a review, using the CSRF playbook by default")
    selection = review.add_mutually_exclusive_group()
    selection.add_argument("--playbook", type=Path, action="append")
    selection.add_argument("--published", nargs=3, metavar=("LIBRARY", "ID", "VERSION"))
    for name in ("register", "publish", "retire", "retire-control"):
        task = commands.add_parser(name)
        task.add_argument("library", type=Path)
        if name in ("register", "publish"):
            task.add_argument("draft", type=Path)
        if name != "register":
            task.add_argument("id")
            task.add_argument("version", type=int)
        if name == "publish":
            task.add_argument("reviewer")
    review.add_argument("--select", action="append", metavar="ID")
    review.add_argument("--from-run", help="Use an earlier snapshot")
    review.add_argument("--reviewer")
    review.add_argument("--impact")
    review.add_argument("--confirm", action="append", nargs=4, default=[],
                        metavar=("PLAYBOOK", "ACTION", "RULE", "FINDING"))
    queue = command("queue", "List or initialize unresolved checks for a reviewer")
    queue.add_argument("run")
    queue.add_argument("reviewer")
    queue.add_argument("--include-passed", action="store_true")
    checkpoint = command("checkpoint", "Save a manual review decision")
    for field in ("run", "task", "reviewer", "state", "reason", "request"):
        checkpoint.add_argument(field)
    checkpoint.add_argument("--verdict", choices=tasks.VERDICTS)
    checkpoint.add_argument("--evidence", type=int, action="append", default=[])
    checkpoint.add_argument("--limitations", default="")
    checkpoint.add_argument("--impact", default="")
    matrix = command("matrix", "Show archived checks by manual action")
    matrix.add_argument("run")
    matrix.add_argument("--open", action="store_true", help="Show only FALSE and UNKNOWN checks")
    matrix.add_argument("--json", action="store_true", help="Include cell evidence and source references")
    command("history", "List saved runs")
    command("replay", "Verify an archived run offline").add_argument("run")
    compare = command("compare", "Compare two saved reviews")
    compare.add_argument("before")
    compare.add_argument("after")
    compare.add_argument("--other-session", help="Compare coverage across two explicitly named sessions")
    note = command("note", "Append a reviewer note to a saved run")
    note.add_argument("run")
    note.add_argument("reviewer")
    note.add_argument("text")
    note.add_argument("--disposition")
    export = command("export", "Write an archived report to the project's reports directory")
    export.add_argument("run")
    export.add_argument("name")
    export.add_argument("--format", choices=("md", "json", "both"), default="both")
    return root


def _print(data):
    print(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True))


def _run(store, args, run_id, session=None):
    run = load_run(store, args.project, run_id)
    if run.session_id != (session or args.session):
        raise ValueError("Review belongs to another session")
    return run


def _compare(store, args):
    before = _run(store, args, args.before)
    after = _run(store, args, args.after, args.other_session)
    if before.session_id == after.session_id:
        _print(asdict(compare_runs(store, args.project, args.before, args.after)))
        return
    # Action numbers are local to each visit. Compare the two coverage summaries independently.
    def summary(run):
        report = run.report
        return {"session": run.session_id, "run_id": run.id, "counts": report["counts"],
                "role": report["reconciliation"]["role"], "review_items": report["review_items"],
                "confirmed_findings": report["confirmed_findings"],
                "playbooks": [{"id": p["playbook_id"], "version": p["version"], "status": p["status"],
                               "decisions": p["decisions"], "gaps": p["gaps"]} for p in report["playbooks"]]}
    _print({"before": summary(before), "after": summary(after)})


def _import_preview(store, args):
    routes = {}
    for entry in args.route:
        path, separator, label = entry.partition("=")
        if not separator or not path.startswith("/") or path in routes:
            raise ValueError("Expected a unique route in PATH=LABEL form")
        routes[path] = label
    preview = preview_burp(store, args.project, args.session, args.file, routes,
                           limits=ImportLimits(args.max_bytes, args.max_records))
    _print(dict(asdict(preview), total=preview.total, accepted=preview.accepted))
    if args.command == "import":
        print(f"Import {save_preview(store, preview)} saved")


def _result(store, args):
    evidence = import_output(store, args.project, args.session, args.reference, expected_source=args.source)
    print(f"Evidence {evidence}")
    print("Run review to evaluate current evidence in a new snapshot.")


def _review(store, args):
    if args.published:
        path, name, version = args.published
        books = [library.published(path, name, int(version))]
    else:
        books = [load_playbook(path) for path in args.playbook or [CSRF]]
    selected = args.select or [book.id for book in books]
    if args.from_run:
        _run(store, args, args.from_run)
        if args.confirm:
            raise ValueError("Use a fresh review to record new confirmations")
        run_id = rerun_on_snapshot(store, args.project, args.from_run, books, selected)
    else:
        findings = [FindingLink(book, int(action), rule, validate_name(finding, "finding ID"), True)
                    for book, action, rule, finding in args.confirm]
        if findings:
            if not args.reviewer or not args.impact or not args.impact.strip():
                raise ValueError("Confirmation requires --reviewer and --impact")
            run_id = _save(store, args.project, inventory(store, args.project, args.session),
                           books, selected, None, findings, note=(args.reviewer, args.impact, "confirmed"))
        else:
            run_id = save_run(store, args.project, args.session, books, selected)
    report = _run(store, args, run_id).report
    _print({"run_id": run_id, "counts": report["counts"], "review_items": report["review_items"],
            "confirmed_findings": report["confirmed_findings"], "playbooks": report["playbooks"]})


def execute(args):
    store = ProjectStore(args.root)
    cmd = args.command
    if cmd == "csrf-lab":
        from .csrf_lab import describe, exercise
        data = exercise()
        if args.json:
            _print(data)
        else:
            print("\n".join(describe(data)))
        return
    if cmd == "register":
        return _print(library.register(args.library, args.draft))
    if cmd == "publish":
        return _print(library.publish(args.library, args.draft, args.id, args.version, args.reviewer))
    if cmd == "retire-control":
        return library.retire_control(args.library, args.id, args.version)
    if cmd == "retire":
        return library.retire(args.library, args.id, args.version)
    if cmd == "projects":
        if store.root.is_dir():
            for path in sorted(store.root.iterdir()):
                if (path / "project.db").is_file():
                    with store.open(path.name):
                        print(path.name)
        return
    project = validate_name(args.project, "project ID")
    if cmd == "create":
        print(f"Project {project}", flush=True)
        store.create(project, args.origins)
        return
    session = validate_name(args.session, "session ID")
    if cmd != "matrix" or not args.json:
        print(f"Project {project} · Session {session}", flush=True)
    target = (store, project, session)
    if cmd == "session":
        start_session(*target, args.role, args.action, args.skip)
    elif cmd in ("preview", "import"):
        _import_preview(store, args)
    elif cmd == "inventory":
        mapping = preview_reconciliation(*target)
        _print(dict(asdict(mapping), unmapped=[asdict(c) for c in mapping.unmapped],
                    missing_captures=[asdict(a) for a in mapping.missing_captures]))
    elif cmd == "map":
        reconcile_action(*target, args.action, applicable=not args.inapplicable,
                         sources=args.source, app_version=args.version)
    elif cmd == "context":
        set_context(*target, build=args.build, environment=args.environment)
    elif cmd == "cases":
        require_cases(*target, *args.source, args.cases)
    elif cmd == "document":
        eid = record_csrf_evidence(*target, *args.source, app_version=args.version,
                                   source_label=args.label, summary=args.summary, kind="documentation")
        print(f"Evidence {eid}")
    elif cmd == "result":
        _result(store, args)
    elif cmd == "resolve":
        supersede_run(*target, args.old, args.new, reviewer=args.reviewer, rationale=args.rationale)
    elif cmd == "review":
        _review(store, args)
    elif cmd == "history":
        _print(list_runs(*target))
    elif cmd == "compare":
        _compare(store, args)
    else:
        run = _run(store, args, args.run)
        if cmd == "queue":
            _print(tasks.queue(store, project, run, args.reviewer, include_passed=args.include_passed))
        elif cmd == "checkpoint":
            tasks.checkpoint(store, project, run, args.task, args.reviewer, args.state,
                             args.reason, args.request, verdict=args.verdict, evidence=args.evidence,
                             limitations=args.limitations, impact=args.impact)
        elif cmd == "matrix":
            data = evidence_matrix(run, open_only=args.open)
            if args.json:
                _print(data)
            else:
                for line in display_matrix(data):
                    print(line)
        elif cmd == "replay":
            report = replay_run(store, project, args.run)
            _print(dict(asdict(report), counts=report.counts, selected=report.selected))
        elif cmd == "note":
            add_review_note(store, project, args.run, args.reviewer, args.text, disposition=args.disposition)
        elif cmd == "export":
            for path in export_reports(store, project, run, args.name, args.format):
                print(path)


def main(argv=None):
    try:
        execute(parser().parse_args(argv))
    except (KeyboardInterrupt, CancelledError):
        print("Cancelled", file=sys.stderr)
        return 130
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(preview_text(str(exc)).text, file=sys.stderr)
        return 1
    return 0
