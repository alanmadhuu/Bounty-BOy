"""Read archived runs and publish reports for an explicitly selected review."""

import json
from dataclasses import asdict
from hashlib import sha256

from .dashboard_reviews import archive
from .history import compare_runs, replay_run
from .reports import report_data, report_documents
from .storage import validate_name


def history(store, project):
    with store.open(project, readonly=True) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='review_runs'").fetchone():
            return "[]"
        rows = db.execute("""SELECT session_id, id, created_at FROM review_runs
                             ORDER BY created_at DESC, id DESC""")
        return json.dumps([{"session": session, "run": run, "created_at": stamp}
                           for session, run, stamp in rows])


def replay(store, project, session, run):
    saved = archive(store, project, session, run)
    replay_run(store, project, run, readonly=True)
    return json.dumps(report_data(saved), ensure_ascii=False)


def compare(store, project, session, run, other_session, other):
    before = archive(store, project, session, run)
    after = archive(store, project, other_session, other)
    result = {"before": report_data(before), "after": report_data(after)}
    if session == other_session:
        result["changes"] = asdict(compare_runs(store, project, run, other, readonly=True))
    return json.dumps(result, ensure_ascii=False)


def report_preview(store, project, session, run, name):
    saved = archive(store, project, session, run)
    docs = report_documents(saved)
    targets = store.report_targets(project, name, docs)
    existing = [target.name for target in targets if target.exists()]
    digest = sha256(docs["json"].encode("utf-8"))
    for target in targets:
        if target.name in existing:
            with target.open("rb") as stream:
                digest.update(target.name.encode("utf-8"))
                for chunk in iter(lambda: stream.read(65536), b""):
                    digest.update(chunk)
    return {"run": run, "name": name, "documents": docs, "existing": existing,
            "revision": digest.hexdigest()}


def documents(store, project, session, run, name):
    return json.dumps(report_preview(store, project, session, run, name), ensure_ascii=False)


def export(store, project, session, data):
    name = validate_name(data["name"], "report name")
    preview = report_preview(store, project, session, data["run"], name)
    if data["revision"] != preview["revision"]:
        raise ValueError("Review or report changed. Preview again.")
    selected = data["format"]
    if selected not in ("md", "json", "both"):
        raise ValueError("Choose a report format")
    docs = {key: value for key, value in preview["documents"].items()
            if selected == "both" or selected == key}
    replace = data.get("replace") is True
    approved = set(preview["existing"]) if replace else set()
    if replace and data.get("existing") != preview["existing"]:
        raise ValueError("Report names changed. Preview again.")
    paths = store.export_report_set(project, name, docs, approved=approved)
    return {"run": data["run"], "files": [path.name for path in paths]}
