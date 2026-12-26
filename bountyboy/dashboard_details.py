"""Render source and evidence links from a single archived report."""

from collections import defaultdict
from html import escape

from .history import HistoryError
from .privacy import preview_text


def text(value):
    return escape(preview_text(str(value)).text)


def source_links(sources):
    links = []
    for batch, position in sources:
        target = f"source-{batch}-{position}" if position else f"import-{batch}"
        label = f"{batch}/{position}" if position else f"Import {batch}"
        links.append(f'<a href="#{target}">{label}</a>')
    return " · ".join(links) or "No capture"


def evidence_link(number):
    return f'<a href="#evidence-{number}">Evidence {number}</a>'


def source_panel(data):
    rows = []
    for batch in data["imports"]:
        number = batch["id"]
        diagnostic = "Complete" if batch["diagnostics_complete"] else "Incomplete"
        rows.append(f'<li id="import-{number}" tabindex="-1"><strong>Import {number}</strong> '
                    f'· {diagnostic} diagnostics · {batch["excluded"]} excluded · '
                    f'{batch["unreadable"]} unreadable</li>')
        for issue in batch["issues"]:
            position = issue["position"]
            rows.append(f'<li id="source-{number}-{position}" tabindex="-1">'
                        f'{number}/{position} · {text(issue["reason"])}</li>')
    for capture in data["captures"]:
        batch, position = capture["import_id"], capture["position"]
        action = capture["action_id"]
        owner = f"Action {action}" if action is not None else "Unmapped"
        version = text(capture["app_version"] or "Unknown")
        rows.append(f'<li id="source-{batch}-{position}" tabindex="-1">'
                    f'<strong>Capture {batch}/{position}</strong> · {owner} · '
                    f'{text(capture["method"])} {text(capture["route"])} · Version {version}</li>')
    return "".join(rows) or "<li>No imported sources.</li>"


def evidence_panel(data):
    rows = []
    for item in data["evidence"]:
        number = item["id"]
        fields = [("Origin", item["origin"]), ("Version", item["app_version"])]
        if item["run_id"]:
            fields.extend([("Run", item["run_id"]), ("Case", item["case_id"]),
                           ("Outcome", item["outcome"]), ("Build", item["build"]),
                           ("Environment", item["environment"]), ("Role", item["role"]),
                           ("Output verified", "Yes" if item["output_verified"] else "No")])
        metadata = " · ".join(f"{label} {text(value or 'Unknown')}" for label, value in fields)
        replacement = item["replacement_id"]
        history = ""
        if replacement:
            history = (f'<p>Superseded by {evidence_link(replacement)} · {text(item["reviewer"])} '
                       f'· {text(item["rationale"])}</p>')
        rows.append(f'<li id="evidence-{number}" tabindex="-1"><strong>Evidence {number}</strong> '
                    f'· {text(item["label"])} · Source {source_links([item["source"]])}'
                    f'<p>{text(item["summary"])}</p><p class="metadata">{metadata}</p>{history}</li>')
    return "".join(rows) or "<li>No attached evidence.</li>"


def action_table(data):
    actions = {item["action_id"]: item for item in data["manual_actions"]}
    checks = defaultdict(list)
    missing = defaultdict(list)
    captures = {(c["import_id"], c["position"]): c["action_id"] for c in data["captures"]}
    evidence = {item["id"]: item for item in data["evidence"]}
    for book in data["playbooks"]:
        evaluated = {(d["action_id"], d["rule_id"]) for d in book["decisions"]}
        for gap in book["gaps"]:
            key = gap["action_id"], gap["rule_id"]
            if key[0] in actions and key[1] and key not in evaluated:
                missing[key[0]].append((book, gap))
        for decision in book["decisions"]:
            action = decision["action_id"]
            if action not in actions or any(captures.get(tuple(src)) != action for src in decision["sources"]):
                raise HistoryError("Invalid decision source")
            for number in decision["evidence_ids"]:
                item = evidence.get(number)
                if not item or item["action_id"] != action or item["source"] not in decision["sources"]:
                    raise HistoryError("Invalid decision evidence")
            checks[action].append((book, decision))

    rows = []
    for action, item in actions.items():
        state = {True: "Applicable", False: "Outside scope", None: "Undecided"}[item["applicable"]]
        label = f'Action {action} · {text(item["note"])}'
        if not checks[action] and not missing[action]:
            rows.append(f'<tr><th scope="row">{label}</th><td>{state}</td>'
                        f'<td>No evaluated rules</td><td>{source_links(item["sources"])}</td></tr>')
        for book, gap in missing[action]:
            rule = text(gap["rule_id"])
            rows.append(f'<tr data-result="UNKNOWN"><th scope="row">{label}<small>{state}</small></th>'
                        f'<td>{text(book["playbook_id"])} · {rule}</td>'
                        f'<td><a href="#reason-{len(rows)}">UNKNOWN</a></td>'
                        f'<td>{source_links(gap["sources"])}</td></tr>'
                        f'<tr class="reason" data-result="UNKNOWN" id="reason-{len(rows)}" tabindex="-1">'
                        f'<td colspan="4"><strong>{rule}</strong> · {text(gap["reason"])}</td></tr>')
        for book, decision in checks[action]:
            result = decision["result"]
            rule = text(decision["rule_id"])
            refs = " · ".join(evidence_link(n) for n in decision["evidence_ids"])
            sources = source_links(decision["sources"])
            reason = text(decision["explanation"])
            guidance = text(decision["review_message"]) if result != "TRUE" else ""
            rows.append(f'<tr data-result="{escape(result)}"><th scope="row">{label}'
                        f'<small>{state}</small></th><td>{text(book["playbook_id"])} · {rule}'
                        f'<small>{text(book["status"])}</small></td>'
                        f'<td><a href="#reason-{len(rows)}">{escape(result)}</a></td>'
                        f'<td>{sources}<p>{refs or "No linked evidence"}</p></td></tr>'
                        f'<tr class="reason" data-result="{escape(result)}" id="reason-{len(rows)}" tabindex="-1">'
                        f'<td colspan="4"><strong>{rule}</strong> · {reason}<p>{guidance}</p></td></tr>')
    if not rows:
        rows.append('<tr><td colspan="4">No visited actions.</td></tr>')
    return f"""<section class="panel"><div class="heading"><h2>Actions and decisions</h2>
        <label>Result <select id="result-filter"><option value="">All results</option>
        <option>TRUE</option><option>FALSE</option><option>UNKNOWN</option></select></label></div>
        <div class="table-wrap"><table id="actions"><thead><tr><th>Action</th><th>Playbook and rule</th>
        <th>Result</th><th>Sources and evidence</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
        <p id="empty-results" hidden>No decisions match this result.</p></section>
        <section class="panel"><h2>Evidence</h2><ul class="records">{evidence_panel(data)}</ul></section>
        <section class="panel"><h2>Imported sources</h2><ul class="records">{source_panel(data)}</ul></section>"""
