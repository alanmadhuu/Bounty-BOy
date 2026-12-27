"""Pair local lab POSTs with complete, independent control-execution records."""

import json
import re
import secrets
from threading import Lock

from .csrf_lab import _checks
from .reasoning import Fact

_LOCK = Lock()
_ID = re.compile(r"[a-f0-9]{32}")


def record(stream, route, checks):
    key = secrets.token_hex(16)
    event = {"version": 1, "id": key, "route": route, "checks": checks}
    with _LOCK:
        stream.write(json.dumps(event) + "\n")
        stream.flush()
    return key


def load_events(path, routes, controls):
    with path.open("rb") as stream:
        raw = stream.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError("Lab audit exceeds 1 MB")
    events = {}
    for line in raw.splitlines():
        event = json.loads(line)
        if not isinstance(event, dict) or set(event) != {"version", "id", "route", "checks"}:
            raise ValueError("Invalid lab event")
        key, route, checks = event["id"], event["route"], event["checks"]
        if (event["version"] != 1 or not isinstance(key, str) or not _ID.fullmatch(key)
                or key in events or not isinstance(route, str) or route not in routes
                or not isinstance(checks, dict) or checks.keys() != controls
                or any(type(value) is not bool for value in checks.values())):
            raise ValueError("Invalid, incomplete or duplicate lab event")
        events[key] = (route, checks)
    return events


def coverage(book, events, route, headers, seen):
    """Use only the matching event as evidence. No record means no facts."""
    ids = [h.split(b":", 1)[1].strip().decode("ascii") for h in headers
           if h.lower().startswith(b"x-lab-request-id:")]
    facts = ()
    if ids:
        key = ids[0]
        if len(ids) != 1 or key in seen or not _ID.fullmatch(key):
            raise ValueError("Ambiguous lab request ID")
        seen.add(key)
        if key in events:
            recorded_route, checks = events[key]
            if recorded_route != route:
                raise ValueError("Lab event route mismatch")
            labels = tuple(name for name, ran in checks.items() if ran)
            facts = (Fact("evidence.controls", labels),)
    return _checks(book, facts)
