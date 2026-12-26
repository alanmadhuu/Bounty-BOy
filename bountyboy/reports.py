"""Render the same archived review as Markdown and JSON."""

import json
import re

from .history import SavedRun
from .privacy import approved_text


def _utc(value):
    return value.replace("+00:00", "Z") if value else None


def report_data(run: SavedRun):
    coverage = run.report
    mapping = coverage["reconciliation"]
    observations = run.snapshot["observations"]
    evidence = []
    for record in observations:
        for item in record["evidence"]:
            evidence.append({
                "id": item["id"], "source": [record["import_id"], record["position"]],
                "action_id": record["action_id"], "control": item["control"],
                "kind": item["kind"], "origin": item["evidence_origin"],
                "label": item["source_label"], "summary": item["summary"],
                "app_version": item["app_version"], "build": item["build"],
                "environment": item["environment"], "role": item["role"],
                "run_id": item["run_id"], "case_id": item["case_id"],
                "outcome": item["outcome"], "output_ref": item["output_ref"],
                "output_verified": item["output_verified"], "executed_at": _utc(item["executed_at"]),
                "replacement_id": item["replacement_id"], "reviewer": item["reviewer"],
                "rationale": item["rationale"], "superseded_at": _utc(item["superseded_at"]),
            })
    confirmed = {}
    for link in run.findings:
        if link.confirmed_by_reviewer:
            confirmed.setdefault(link.finding_id, [])
    for link in run.findings:
        if link.finding_id in confirmed:
            check = {"playbook_id": link.playbook_id, "action_id": link.action_id, "rule_id": link.rule_id}
            if check not in confirmed[link.finding_id]:
                confirmed[link.finding_id].append(check)
    context = observations[0]["context"] if observations else run.snapshot.get("context", {})
    return {
        **({"tasks": list(run.tasks)} if run.tasks else {}),
        **({"publications": [p["publication"] for p in run.policies if "publication" in p]}
           if any("publication" in p for p in run.policies) else {}),
        "project": mapping["project"], "session_id": run.session_id, "role": mapping["role"],
        "build": context.get("build"), "environment": context.get("environment"),
        "run_id": run.id, "captured_at": _utc(coverage["captured_at"]),
        "engine_version": run.engine_version, "snapshot_digest": run.snapshot_digest,
        "manual_actions": mapping["actions"], "skipped": mapping["skipped"],
        "captures": mapping["captures"], "possible_overlaps": mapping["possible_overlaps"],
        "imports": run.snapshot["imports"], "import_gaps": coverage["import_gaps"],
        "installed": coverage["installed"], "selected": coverage["selected"],
        "counts": coverage["counts"], "review_items": coverage["review_items"],
        "confirmed_findings": coverage["confirmed_findings"],
        "playbooks": coverage["playbooks"], "evidence": sorted(evidence, key=lambda item: item["id"]),
        "findings": [{"id": key, "checks": checks} for key, checks in sorted(confirmed.items())],
        "notes": [dict(note, recorded_at=_utc(note["recorded_at"])) for note in run.notes],
    }


def _text(value):
    if value is None:
        return "unknown"
    text = approved_text("report field", str(value))
    return re.sub(r"([\\`*{}\[\]()#+!_>|<~])", r"\\\1", text).replace("\r", "").replace("\n", " ")


def _sources(sources):
    return ", ".join(f"{batch}/{position}" if position else f"import {batch}"
                     for batch, position in sources) or "none"


def markdown(data):
    lines = ["# BountyBoy review", "",
             f"Project {_text(data['project'])} · Session {_text(data['session_id'])} · Role {_text(data['role'])}",
             f"Build {_text(data['build'])} · Environment {_text(data['environment'])}",
             f"Run {data['run_id']} · Snapshot {data['captured_at']} · Engine {data['engine_version']}",
             "", "## Manual coverage", ""]
    for action in data["manual_actions"]:
        state = {True: "applicable", False: "outside scope", None: "undecided"}[action["applicable"]]
        lines.append(f"- Action {action['action_id']} · {_text(action['note'])} · {state} · Sources {_sources(action['sources'])}")
    if not data["manual_actions"]:
        lines.append("No visited actions.")
    for capture in data["captures"]:
        source = _sources([(capture["import_id"], capture["position"])])
        label = f"{capture['method']} · {_text(capture['origin'])} · {_text(capture['route'])}"
        lines.append(f"- Capture {source} · {label} · Version {_text(capture['app_version'])}")
    for group in data["possible_overlaps"]:
        lines.append(f"- Possible overlap · {_sources(group)}")
    lines.extend(["", "## Skipped actions", ""])
    lines.extend([f"- {_text(note)}" for note in data["skipped"]] or ["None."])
    lines.extend(["", "## Playbook coverage", "",
                  f"Installed {data['installed']} · Selected {data['selected']}",
                  f"Review items {data['review_items']} · Confirmed findings {data['confirmed_findings']}", ""])
    for name, count in sorted(data["counts"].items()):
        lines.append(f"- {name} · {count}")
    for book in data["playbooks"]:
        lines.append(f"- {_text(book['playbook_id'])} v{book['version']} · {book['status']}")
        if book["error"]:
            lines.append(f"  - Error · {_text(book['error'])}")
    lines.extend(["", "## Evidence gaps", ""])
    for gap in data["import_gaps"]:
        lines.append(f"- Import · {_sources(gap['sources'])} · {_text(gap['reason'])}")
    for book in data["playbooks"]:
        for gap in book["gaps"]:
            if gap in data["import_gaps"]:
                continue
            action = f"Action {gap['action_id']}" if gap["action_id"] is not None else "Unmapped"
            lines.append(f"- {_text(book['playbook_id'])} · {action} · {_text(gap['rule_id'])} · "
                         f"Sources {_sources(gap['sources'])} · {_text(gap['reason'])}")
    if not data["import_gaps"] and not any(book["gaps"] for book in data["playbooks"]):
        lines.append("None.")
    lines.extend(["", "## Rule outcomes", ""])
    for book in data["playbooks"]:
        for decision in book["decisions"]:
            refs = ", ".join(map(str, decision["evidence_ids"])) or "none"
            lines.append(f"- {_text(book['playbook_id'])} · Action {decision['action_id']} · "
                         f"{_text(decision['rule_id'])} · {decision['result']} · "
                         f"Sources {_sources(decision['sources'])} · Evidence {refs}")
            lines.append(f"  - {_text(decision['explanation'])}")
            if decision["result"] != "TRUE":
                lines.append(f"  - {_text(decision['review_message'])}")
    if not any(book["decisions"] for book in data["playbooks"]):
        lines.append("No evaluated rules.")
    lines.extend(["", "## Evidence", ""])
    for item in data["evidence"]:
        lines.append(f"- Evidence {item['id']} · Source {_sources([item['source']])} · "
                     f"{_text(item['origin'])} · {_text(item['label'])} · {_text(item['summary'])}")
        if item["run_id"]:
            lines.append(f"  - Run {_text(item['run_id'])} · Case {_text(item['case_id'])} · "
                         f"{item['outcome']} · Output {_text(item['output_ref'])} · "
                         f"Verified {item['output_verified']} · Build {_text(item['build'])} · "
                         f"Environment {_text(item['environment'])} · Role {_text(item['role'])}")
        if item["replacement_id"]:
            lines.append(f"  - Superseded by evidence {item['replacement_id']} · {_text(item['reviewer'])} · "
                         f"{_text(item['rationale'])}")
    if not data["evidence"]:
        lines.append("None.")
    lines.extend(["", "## Reviewer-confirmed findings", ""])
    for finding in data["findings"]:
        checks = ", ".join(f"{_text(c['playbook_id'])} / {c['action_id']} / {_text(c['rule_id'])}"
                           for c in finding["checks"])
        lines.append(f"- {_text(finding['id'])} · {checks}")
    if not data["findings"]:
        lines.append("None.")
    lines.extend(["", "## Reviewer notes", ""])
    for note in data["notes"]:
        lines.append(f"- {_text(note['reviewer'])} · {_text(note['disposition'])} · {_text(note['note'])}")
    if not data["notes"]:
        lines.append("None.")
    for publication in data.get("publications", []):
        knowledge = publication["knowledge"]
        lines.extend(["", "## Knowledge revision", "",
                      f"- {_text(knowledge['id'])} v{knowledge['version']} | {_text(publication['reviewer'])}"])
    if data.get("tasks"):
        lines.extend(["", "## Review tasks", ""])
        for task in data["tasks"]:
            lines.append(f"- {_text(task['task'])} | {_text(task['state'])} | {_text(task['reviewer'])}")
            if task.get("description"):
                lines.append(f"  - {_text(task['description'])} | {_sources(task['sources'])}")
            for event in task["events"]:
                verdict = event["verdict"] or event["state"]
                refs = ", ".join(map(str, event["evidence"])) or "none"
                lines.append(f"  - `{verdict}` | {_text(event['reason'])} | "
                             f"{_text(event['limitations'])} | {_text(event['impact'])} | Evidence {refs}")
    return "\n".join(lines) + "\n"


def report_documents(run, format="both"):
    if format not in ("md", "json", "both"):
        raise ValueError("Expected md, json or both")
    data = report_data(run)
    documents = {}
    if format in ("md", "both"):
        documents["md"] = markdown(data)
    if format in ("json", "both"):
        documents["json"] = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    for text in documents.values():
        approved_text("report content", text)
    return documents


def export_reports(store, project, run, name, format="both"):
    if run.snapshot["project"] != project:
        raise ValueError("Review belongs to another project")
    documents = report_documents(run, format)
    return tuple(store.export_report(project, name, text, extension=ext)
                 for ext, text in documents.items())
