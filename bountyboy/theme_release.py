"""Offline compatibility check for the closed theme exercise."""
import argparse
from hashlib import sha256
import json
import sqlite3
from pathlib import Path

from . import library, theme_lab
from .playbooks import read_yaml, validate_playbook

FOLDER = theme_lab.ROOT / "playbooks/csrf"


def release(database=None):
    knowledge = library.definition(FOLDER / "theme-knowledge.yaml")
    sources = [read_yaml(FOLDER / name) for name in ("lab.yaml", "theme.yaml", "theme-checklist.yaml")]
    books = [validate_playbook(source) for source in sources]
    profile = theme_lab._profile(*books)
    for ref in profile["references"]:
        library._citation(ref)
    review = books[1]
    if set(knowledge["evidence"]) != {rule.id for rule in review.rules}:
        raise ValueError("Theme knowledge and review rules differ")
    bundle = {"profile": profile, "knowledge": knowledge, "definitions": sources}
    encoded = json.dumps(bundle, sort_keys=True, separators=(",", ":")).encode()
    result = {"bundle": bundle, "sha256": sha256(encoded).hexdigest(), "rule_approval": None}
    if database is not None:
        active = library.published(database, review.id, review.version)
        record = json.loads(active.publication)
        if record["definition"] != sources[1] or record["knowledge"] != knowledge:
            raise ValueError("Published theme rule or knowledge differs from the working copy")
        result["rule_approval"] = {key: record[key] for key in ("reviewer", "approved_at")}
    return result


def check(pairs, database=None, *, matrix=False):
    snapshot = release(database)
    sessions = []
    for xml, archive in pairs:
        baseline = json.loads(archive.read_bytes())
        # XML position keys become strings when the CLI saves JSON.
        report, posts = theme_lab.grouped_capture(xml)
        report = json.loads(json.dumps(report))
        if report["profile"] != snapshot["bundle"]["profile"]:
            raise ValueError("Profile changed during replay")
        if report != baseline:
            raise ValueError(f"{xml.name} differs from archived report {archive.name}")
        session = {"archive": archive.name, "report": report}
        if matrix:
            session["matrix"] = evidence_matrix(report, posts)
        sessions.append(session)
    if release(database) != snapshot:
        raise ValueError("Release changed during replay")
    return {"release": snapshot, "sessions": sessions}


def evidence_matrix(report, posts):
    """Project existing lab observations without inferring control behavior."""
    columns = report["profile"]["observations"]
    evidence = report["evidence"]
    rows = []
    for decision in report["post_assessments"]:
        index = decision["post"]
        item = evidence["items"][index - 1]
        values = {key: posts[index].get(key, "UNKNOWN") for key in columns}
        rows.append({
            **decision, "observations": values,
            "documented_requirement": "UNKNOWN",
            "repeat_of": item.get("repeat_of"), "differs_from": item.get("differs_from"),
            "missing_observations": [key for key, value in values.items() if value == "UNKNOWN"],
        })
    return {
        "source": evidence["source"], "sha256": evidence["sha256"],
        "columns": columns, "rows": rows,
        "skipped": [item["position"] for item in evidence["items"] if item["state"] == "skipped"],
        "unpaired_routes": {route: row["XML-POSITIONS"] for route, row in report.get("unresolved", {}).items()
                            if not row["XML-POSITIONS"].get("POST")},
        "questions": ["Which requirements apply to this action and build?",
                      "Which local test verifies the required behavior?"],
    }


def markdown(result):
    release_info = result["release"]
    approval = "Library verified" if release_info["rule_approval"] else "No approval verified"
    lines = ["# Local theme evidence", "", f"Rule publication - {approval}",
             f"Bundle `{release_info['sha256']}`", "",
             "GET and POST numbers refer to one-based XML items in each file.",
             "UNKNOWN marks evidence gaps. Review is the saved lab rule decision."]
    for session in result["sessions"]:
        data = session["matrix"]
        lines.extend(["", f"## {data['source']}", "", f"SHA-256 `{data['sha256']}`", "",
                      "Skipped items - " + (", ".join(map(str, data["skipped"])) or "none"), ""])
        headers = ["GET", "POST", "Route", "HTTP", *data["columns"], "Review", "Documented",
                   "Enforcement", "Related POST", "Why"]
        lines.extend([" | ".join(headers), " | ".join(["---"] * len(headers))])
        for row in data["rows"]:
            related = (f"Repeat of {row['repeat_of']}" if row["repeat_of"] else
                       f"Differs from {row['differs_from']}" if row["differs_from"] else "-")
            cells = [row["get"] or "-", row["post"], row["route"], row["status"] or "-",
                     *row["observations"].values(), row["review"], row["documented_requirement"],
                     row["enforcement"], related, row["why"]]
            lines.append(" | ".join(str(cell).replace("|", "&#124;").replace("\n", " ") for cell in cells))
        lines.append("")
        for route, refs in data["unpaired_routes"].items():
            lines.append(f"- {route} has no POST for GET items {refs.get('GET', [])}.")
        lines.extend(f"- {question}" for question in data["questions"])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", nargs=2, action="append", required=True, type=Path, metavar=("XML", "ARCHIVE"))
    parser.add_argument("--library", type=Path, help="Require an active publication of the exact review rule and knowledge")
    parser.add_argument("--matrix", choices=("json", "markdown"), help="Show the verified lab evidence matrix")
    args = parser.parse_args()
    try:
        result = check(args.pair, args.library, matrix=bool(args.matrix))
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.error(str(error))
    print(markdown(result) if args.matrix == "markdown" else json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
