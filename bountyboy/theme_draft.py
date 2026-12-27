"""Opt-in editorial drafting for verified loopback reports. No model or network client."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from xml.etree.ElementTree import ParseError

from .theme_import import import_xml


def _facts(report):
    summary = report["summary"]
    facts = {
        "scope": [
            "The review covered {posts} POSTs across {captures} captures.".format(**summary),
            "The {captures} captures contained {posts} POSTs in total.".format(**summary),
        ],
        "matches": [
            "The lab rule matched {matches} POSTs across {matched_routes} routes counted per capture.".format(**summary),
            "Counting routes separately per capture, {matched_routes} routes accounted for {matches} matches.".format(**summary),
        ],
        "remaining": [
            "Of the remaining POSTs, {outside_rule} fell outside the rule and {unknown} remained unresolved.".format(**summary),
            "The review left {unknown} unresolved and classified {outside_rule} as outside the rule.".format(**summary),
        ],
    }
    for number, session in enumerate(report["sessions"], 1):
        rows = session["posts"]
        matched = sum(row["review"] == "TRUE" for row in rows)
        unknown = sum(row["review"] == "UNKNOWN" for row in rows)
        facts[f"capture-{number}"] = [
            f"Capture {number} had {len(rows)} POSTs, including {matched} matches and {unknown} unresolved.",
            f"In capture {number}, the rule matched {matched} of {len(rows)} POSTs. The unresolved count was {unknown}.",
        ]
    return facts


def request(report):
    facts = _facts(report)
    digest = sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()
    return {
        "brief": digest,
        "instruction": "Draft a concise local review summary. Choose one exact sentence per fact. "
                       "Order them for clarity, keeping remaining after matches. Return JSON only "
                       "with keys brief (copy the identifier) and sentences (array of selected strings).",
        "facts": facts,
    }


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate response fields")
    return dict(pairs)


def render(report, raw, report_digest):
    brief = request(report)
    if len(raw) > 65536:
        raise ValueError("Draft response exceeds 64 KiB")
    response = json.loads(raw, object_pairs_hook=_unique)
    if (not isinstance(response, dict) or set(response) != {"brief", "sentences"}
            or response["brief"] != brief["brief"] or not isinstance(response["sentences"], list)):
        raise ValueError("Expected a response for this summary brief")
    lookup = {text: key for key, options in brief["facts"].items() for text in options}
    sentences = response["sentences"]
    if not all(isinstance(line, str) and line in lookup for line in sentences):
        raise ValueError("Unsupported claim in draft")
    keys = [lookup[line] for line in sentences]
    if sorted(keys) != sorted(brief["facts"]) or keys.index("remaining") < keys.index("matches"):
        raise ValueError("Missing, repeated or misplaced summary facts")
    lines = ["# Draft for human review", "",
             "Check this summary against the local report before using it. "
             "A rule match does not establish enforcement or a vulnerability.", ""]
    for key, sentence in zip(keys, sentences):
        ref = f"sessions/{int(key.split('-')[1]) - 1}/posts" if key.startswith("capture-") else "summary"
        lines.append(f"- {sentence} (`report.json#/{ref}`)")
    lines.extend(["", f"Local report SHA-256 `{report_digest}`",
                  "", f"Recorded reviewer verdicts — {report['summary']['reviewer_verdicts']}"])
    return "\n".join(lines) + "\n"


def draft(paths, folder, response=None):
    manifest = import_xml(paths, folder, verify=True)
    raw = (folder / "report.json").read_bytes()
    digest = sha256(raw).hexdigest()
    if digest != manifest["files"]["report.json"]:
        raise ValueError("Report changed after verification")
    report = json.loads(raw)
    if response is None:
        return json.dumps(request(report), indent=2) + "\n"
    with response.open("rb") as stream:
        return render(report, stream.read(65537), digest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opt-in", required=True, action="store_true")
    parser.add_argument("--xml", type=Path, action="append", required=True)
    parser.add_argument("--import-dir", type=Path, required=True)
    parser.add_argument("--response", type=Path, help="Local JSON answer. Omit to prepare the brief.")
    parser.add_argument("--save", type=Path, help="Create a new file outside the import directory")
    args = parser.parse_args()
    try:
        text = draft(args.xml, args.import_dir, args.response)
        if args.save:
            suffix = ".md" if args.response else ".json"
            if args.save.suffix != suffix or args.save.resolve().is_relative_to(args.import_dir.resolve()):
                raise ValueError(f"Use a new {suffix} file outside the import directory")
            with args.save.open("x", encoding="utf-8") as stream:
                stream.write(text)
        else:
            print(text, end="")
    except (ValueError, OSError, ParseError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
