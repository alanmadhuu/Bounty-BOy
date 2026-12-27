"""Read-only projection of archived decisions. No re-evaluation or live inventory."""


def _provenance(run):
    index = {}
    for record in getattr(run, "snapshot", {}).get("observations", []):
        for item in record.get("evidence", []):
            origin = item.get("evidence_origin")
            if origin in ("synthetic", "local_demo"):
                label = "simulated"
            elif origin == "local_suite":
                label = "verified local output" if item.get("output_verified") is True else "unverified local output"
            elif origin == "attestation":
                label = "manual attestation"
            else:
                label = "unknown origin"
            index[item["id"]] = {
                "id": item["id"], "origin": origin, "label": label,
                "source": [record["import_id"], record["position"]],
                "kind": item.get("kind"), "recorded_at": item.get("recorded_at"),
            }
    return index


def evidence_matrix(run, *, open_only=False):
    report = run.report
    mapping = report["reconciliation"]
    publications = {p["definition"]["id"]: p["publication"]
                    for p in getattr(run, "policies", ()) if "publication" in p}
    evidence = _provenance(run)
    books = []
    for book in report["playbooks"]:
        cells = {}
        general = []
        for gap in book["gaps"]:
            if gap["rule_id"] is None:
                general.append(gap)
                continue
            cells.setdefault(gap["action_id"], {})[gap["rule_id"]] = {
                "result": "UNKNOWN", "explanation": gap["reason"],
                "sources": gap["sources"], "evidence_ids": [],
            }
        # UNKNOWN decisions also appear as gaps. Retain the richer decision once.
        for decision in book["decisions"]:
            cells.setdefault(decision["action_id"], {})[decision["rule_id"]] = {
                key: decision[key] for key in ("result", "explanation", "sources", "evidence_ids")
            }
        rows = []
        for action in mapping["actions"]:
            checks = cells.get(action["action_id"], {})
            if open_only:
                checks = {k: v for k, v in checks.items() if v["result"] != "TRUE"}
                if not checks:
                    continue
            for check in checks.values():
                check["evidence"] = [
                    evidence.get(eid, {"id": eid, "origin": None, "label": "unknown origin"})
                    for eid in check["evidence_ids"]
                ]
            rows.append({**action, "checks": checks})
        if book["playbook_id"] in publications:
            publication = publications[book["playbook_id"]]
            knowledge = publication["knowledge"]
            for row in rows:
                for rule, check in row["checks"].items():
                    check["required_evidence"] = knowledge["evidence"][rule]
        books.append({key: book[key] for key in ("playbook_id", "version", "status", "error")}
                     | {"rows": rows, "gaps": general})
        if book["playbook_id"] in publications:
            books[-1]["publication"] = publication
    return {"project": mapping["project"], "session": run.session_id,
            "run_id": run.id, "captured_at": report["captured_at"], "role": mapping["role"],
            "skipped": mapping["skipped"], "playbooks": books, "import_gaps": report["import_gaps"]}


def display_matrix(matrix):
    yield f"Run {matrix['run_id']} | {matrix['role']} | {matrix['captured_at']}"
    for item in matrix["skipped"]:
        yield f"Skipped: {item}"
    for gap in matrix["import_gaps"]:
        yield f"Import: {gap['reason']}"
    for book in matrix["playbooks"]:
        yield f"{book['playbook_id']} v{book['version']} | {book['status']}"
        if book["playbook_id"] == "csrf":
            yield "CSRF-001: documentation | CSRF-002: local test result"
            yield "Burp import: header and cookie observations unavailable."
        if "publication" in book:
            knowledge = book["publication"]["knowledge"]
            yield f"Knowledge {knowledge['id']} v{knowledge['version']}"
        if book["error"]:
            yield f"Error: {book['error']}"
        for gap in book["gaps"]:
            if gap not in matrix["import_gaps"]:
                yield f"{gap['reason']} {gap['sources']}"
        rules = sorted({key for row in book["rows"] for key in row["checks"]})
        if not book["rows"]:
            yield "No matching action rows."
            continue
        yield " | ".join(["Action", *rules])
        for row in book["rows"]:
            label = f"{row['action_id']} {row['note']}"
            if row["applicable"] is False:
                label += " (inapplicable)"
            yield " | ".join([label, *(row["checks"].get(r, {}).get("result", "-") for r in rules)])
        for row in book["rows"]:
            for rule, cell in row["checks"].items():
                for item in cell["evidence"]:
                    source = "/".join(map(str, item.get("source", []))) or "unknown"
                    yield f"  {row['action_id']} {rule} evidence {item['id']} [{source}] {item['label']}"
                if cell["result"] != "TRUE":
                    if "required_evidence" in cell:
                        yield f"  {row['action_id']} {rule} needs {cell['required_evidence']}"
                    refs = ", ".join(f"{i}/{j}" for i, j in cell["sources"]) or "none"
                    yield f"  {row['action_id']} {rule} [{refs}] {cell['explanation']}"
