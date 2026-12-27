"""Report saved loopback observations separately from manual decisions."""
from collections import Counter
from html import escape
import json
import re


def _index(sessions):
    result = {}
    for session in sessions:
        key = session["capture"]
        if key in result:
            raise ValueError("Duplicate capture in report")
        result[key] = session
    return result


def _compare(sessions, previous):
    old = _index(previous["sessions"])
    current = _index(sessions)
    if current.keys() != old.keys():
        raise ValueError("Different captures in saved review")
    changes = []
    for digest, session in current.items():
        earlier = old[digest]
        for key in ("scope", "bundle", "source"):
            if earlier.get(key) != session.get(key):
                raise ValueError("Different review scope or playbook")
        if earlier.get("closure") != session.get("closure"):
            if "closure" in earlier:
                raise ValueError("Saved closure differs from current journal")
            changes.append({"capture": digest, "source": session["source"], "post": None,
                            "from": "open", "to": "closed", "events_added": 1})
        before = {row["post"]: row for row in earlier["posts"]}
        if len(before) != len(earlier["posts"]) or set(before) != {r["post"] for r in session["posts"]}:
            raise ValueError("Different POST positions in saved review")
        for row in session["posts"]:
            prior = before[row["post"]]
            if any(prior.get(key) != value for key, value in row.items() if key not in ("history", "state")):
                raise ValueError("Saved observations differ from replay")
            history = prior["history"]
            verdict = history[-1].get("verdict") if history else None
            if prior.get("verdict", verdict) != verdict:
                raise ValueError("Saved verdict differs from history")
            prior_state = history[-1]["state"] if history else "pending"
            if prior["state"] != prior_state or row["history"][:len(history)] != history:
                raise ValueError("Saved history is not an earlier checkpoint")
            if len(history) != len(row["history"]):
                changes.append({"capture": digest, "source": session["source"], "post": row["post"],
                                "from": prior_state, "to": row["state"],
                                "events_added": len(row["history"]) - len(history)})
    return changes


def report(sessions, compare=None):
    _index(sessions)
    counts = Counter()
    routes = set()
    exported = []
    for session in sessions:
        rows = []
        for row in session["posts"]:
            counts[row["review"]] += 1
            if row["review"] == "TRUE":
                routes.add((session["capture"], row["route"]))
            decision = next((e for e in reversed(row["history"]) if "verdict" in e), None)
            if decision:
                counts["verdicts"] += 1
            rows.append({**row, "verdict": decision["verdict"] if decision else None})
        exported.append({**session, "posts": rows})
    summary = {"captures": len(sessions), "posts": sum(len(s["posts"]) for s in sessions),
               "matches": counts["TRUE"], "matched_routes": len(routes), "outside_rule": counts["FALSE"],
               "unknown": counts["UNKNOWN"], "reviewer_verdicts": counts["verdicts"]}
    result = {"format": "theme-report-v1", "summary": summary, "sessions": exported}
    if compare is not None:
        try:
            result["changes"] = _compare(sessions, json.loads(compare.read_bytes()))
        except (KeyError, TypeError, AttributeError, IndexError) as exc:
            raise ValueError("Invalid saved review") from exc
    return result


def _cell(value):
    text = escape(" ".join(str(value).split()))
    return re.sub(r"([\\|*_`\[\]])", r"\\\1", text)


def markdown(data):
    totals = data["summary"]
    lines = ["# Local theme review", "",
             "{posts} POSTs across {captures} captures. {matches} matched on {matched_routes} routes, "
             "{outside_rule} fell outside the rule and {unknown} remained unknown.".format(**totals),
             "", f"Reviewer verdicts recorded: {totals['reviewer_verdicts']}. "
             "A rule match alone cannot establish server enforcement.", ""]
    if "changes" in data:
        lines += ["## Checkpoint changes", ""]
        if not data["changes"]:
            lines.append("No changes since the saved review.")
        for change in data["changes"]:
            target = "journal" if change["post"] is None else f"POST {change['post']}"
            lines.append(f"- {_cell(change['source'])} {target} "
                         f"{change['from']} to {change['to']} ({change['events_added']} new events)")
    for session in data["sessions"]:
        lines += ["", f"## {_cell(session['source'])}", "",
                  f"Capture SHA-256 `{session['capture']}`", "",
                  f"Playbook bundle `{session['bundle']}`", ""]
        if "scope" in session:
            lines.append(" / ".join(f"{key} {_cell(session['scope'][key])}" for key in
                                    ("project", "build", "role", "environment", "reviewer")))
        else:
            lines.append("XML preview without a reviewer journal.")
        if "closure" in session:
            closed = session["closure"]
            lines.append(f"Closed {_cell(closed['recorded'])} — {_cell(closed['reason'])}")
        lines += ["", "GET | POST | Route | HTTP | Review | Enforcement | State | Verdict | Reason",
                  "--- | --- | --- | --- | --- | --- | --- | --- | ---"]
        for row in session["posts"]:
            why = row["why"].rstrip(".") + "."
            for key, label in (("repeat_of", "Repeat of"), ("differs_from", "Differs from")):
                if row[key]:
                    why += f" {label} POST {row[key]}."
            review = {"TRUE": "Review", "FALSE": "Outside rule", "UNKNOWN": "Unknown"}[row["review"]]
            cells = (row["get"] or "-", row["post"], row["route"], row["status"] or "-", review,
                     row["enforcement"], row["state"], row["verdict"] or "-", why)
            lines.append(" | ".join(_cell(c) for c in cells))
        lines += ["", "Skipped XML items — " + (", ".join(map(str, session["skipped"])) or "none"), ""]
        for row in session["posts"]:
            for event in row["history"]:
                lines.append(f"- POST {row['post']} at {_cell(event['recorded'])} "
                             f"({_cell(event['request'])}, {event['state']}) — {_cell(event['reason'])}")
                if "limitations" in event:
                    lines.append(f"  - Limitations — {_cell(event['limitations'])}")
                if "attachment" in event:
                    item = event["attachment"]
                    test = item["result"]
                    lines.append(f"  - Local suite {_cell(test['run_id'])} / {_cell(test['case_id'])} "
                                 f"({_cell(test['outcome'])}), reference {_cell(test['output_ref'])}, "
                                 f"SHA-256 `{item['sha256']}`")
        lines += ["", "### Open evidence questions", ""] + [f"- {_cell(q)}" for q in session["questions"]]
    return "\n".join(lines).strip()
