"""Live session mapping and sanitized evidence for the local dashboard."""

import json
from dataclasses import asdict

from .actions import reconcile_action, reconciliation_from_inventory
from .csrf import record_csrf_evidence
from .knowledge import inventory
from .regression import import_output, read_output, require_cases, set_context, supersede_run
from .storage import validate_name


def live(store, project, session):
    validate_name(session, "session ID")
    with store.open(project, readonly=True) as db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 2:
            row = db.execute("SELECT role FROM session_log WHERE session_id=?", (session,)).fetchone()
            if not row:
                raise ValueError("Unknown session")
            steps = db.execute("SELECT position+1, note, skipped FROM steps WHERE session_id=? ORDER BY position",
                               (session,)).fetchall()
            data = {"project": project, "session": {"session_id": session, "role": row[0]},
                    "manual_actions": [{"action_id": n, "note": note, "applicable": None}
                                       for n, note, skipped in steps if not skipped],
                    "unvisited": [note for _, note, skipped in steps if skipped],
                    "context": {}, "observations": [
                        dict(zip(("import_id", "position", "origin", "method", "route", "status"), capture),
                             app_version=None, action_id=None, required_cases=[], evidence=[], context={})
                        for capture in db.execute(
                            """SELECT r.import_id, r.position, r.origin, r.method, r.route, r.status
                               FROM records r JOIN imports i ON i.id=r.import_id
                               WHERE i.session_id=? ORDER BY r.import_id, r.position""", (session,))]}
        elif version != 8:
            raise ValueError("Session requires migration")
    if version == 8:
        data = inventory(store, project, session, readonly=True)
    mapping = reconciliation_from_inventory(data)
    result = asdict(mapping)
    result["context"] = data["context"]
    result["captures"] = []
    outputs = {}
    for path in (store._directory(project) / "evidence").glob("*.json"):
        try:
            ref, run = read_output(store, project, session, path.stem)
        except (ValueError, TypeError, KeyError, OSError, OverflowError, RecursionError):
            continue
        if run.origin in ("local_demo", "local_suite"):
            outputs.setdefault(ref, []).append(run)
    for record in data["observations"]:
        capture = {key: record[key] for key in ("import_id", "position", "origin", "method", "route",
                                                 "status", "app_version", "action_id")}
        ref = record["import_id"], record["position"]
        context = record["context"]
        capture["outputs"] = sorted(run.output_ref for run in outputs.get(ref, ())
                                    if (run.app_version, run.build, run.environment, run.role) ==
                                    (record["app_version"], context.get("build"),
                                     context.get("environment"), context.get("role")))
        capture["cases"] = [case["case_id"] for case in record["required_cases"]]
        capture["evidence"] = [{key: item[key] for key in (
            "id", "kind", "source_label", "summary", "app_version", "case_id", "outcome",
            "evidence_origin", "build", "environment", "role", "output_verified",
            "replacement_id", "reviewer", "rationale")} for item in record["evidence"]]
        result["captures"].append(capture)
    return json.dumps(result)


def source(value):
    if not isinstance(value, list) or len(value) != 2 or any(type(v) is not int or v < 1 for v in value):
        raise ValueError("Expected a capture reference")
    return tuple(value)


def update(store, project, session, path, data):
    target = store, project, validate_name(session, "session ID")
    if path == "/map":
        refs = [source(item) for item in data["sources"]]
        if len(refs) != len(set(refs)) or (len(refs) > 1 and data.get("group") is not True):
            raise ValueError("Explicit grouping required")
        version = data.get("version") or None
        if refs and not version:
            raise ValueError("Enter the application version")
        reconcile_action(*target, data["action"], applicable=data["applicable"], sources=refs,
                         app_version=version, allow_group=data.get("group") is True)
    elif path == "/context":
        set_context(*target, build=data["build"], environment=data["environment"])
    elif path == "/resolve":
        ids = data["old"], data["new"]
        if any(type(n) is not int or n < 1 for n in ids):
            raise ValueError
        supersede_run(*target, *ids, reviewer=data["reviewer"], rationale=data["rationale"])
    else:
        ref = source(data["source"])
        if path == "/cases":
            with store.open(project, readonly=True) as db:
                if not db.execute("SELECT 1 FROM action_links WHERE session_id=? AND import_id=? AND position=?",
                                  (session, *ref)).fetchone():
                    raise ValueError("Expected a mapped source")
            if not isinstance(data["cases"], list):
                raise ValueError
            require_cases(*target, *ref, data["cases"])
        elif path == "/document":
            return {"evidence_id": record_csrf_evidence(
                *target, *ref, app_version=data["version"], source_label=data["label"],
                summary=data["summary"], kind="documentation", require_current=True)}
        elif path == "/result":
            return {"evidence_id": import_output(*target, data["reference"], expected_source=ref)}
        else:
            raise ValueError
    return {"saved": True}
