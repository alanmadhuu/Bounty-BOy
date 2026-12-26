"""Explicit reconciliation of manual steps and sanitized source records."""

from collections import defaultdict
from dataclasses import dataclass

from .knowledge import check_version, ensure_schema, inventory, log_event


@dataclass(frozen=True)
class Capture:
    import_id: int
    position: int
    origin: str
    method: str
    route: str
    app_version: str | None
    action_id: int | None

    @property
    def source(self):
        return self.import_id, self.position

    @property
    def context(self):
        return self.origin, self.method, self.route


@dataclass(frozen=True)
class ManualAction:
    action_id: int
    note: str
    applicable: bool | None
    sources: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class Reconciliation:
    project: str
    session_id: str
    role: str
    actions: tuple[ManualAction, ...]
    captures: tuple[Capture, ...]
    possible_overlaps: tuple[tuple[tuple[int, int], ...], ...]
    skipped: tuple[str, ...]

    @property
    def unmapped(self):
        return tuple(c for c in self.captures if c.action_id is None)

    @property
    def missing_captures(self):
        return tuple(a for a in self.actions if not a.sources)


def reconciliation_from_inventory(data):
    captures = tuple(Capture(**{name: record[name] for name in Capture.__dataclass_fields__})
                     for record in data["observations"])
    groups = defaultdict(list)
    links = defaultdict(list)
    for capture in captures:
        if capture.action_id is not None:
            links[capture.action_id].append(capture.source)
        if capture.route != "unlabeled":
            groups[capture.context].append(capture)
    overlaps = tuple(
        tuple(c.source for c in group) for group in groups.values()
        if len({c.import_id for c in group}) > 1 and any(c.action_id is None for c in group)
    )
    actions = tuple(ManualAction(
        step["action_id"], step["note"],
        None if step["applicable"] is None else bool(step["applicable"]),
        tuple(links[step["action_id"]]),
    ) for step in data["manual_actions"])
    session = data["session"]
    return Reconciliation(data["project"], session["session_id"], session["role"],
                          actions, captures, overlaps, tuple(data["unvisited"]))


def preview_reconciliation(store, project, session_id):
    """Suggest possible overlap only. Matching metadata is insufficient to merge visits."""
    return reconciliation_from_inventory(inventory(store, project, session_id))


def inventory_at(data, cutoff):
    """Rebuild the session's action state from the events visible at a UTC cutoff."""
    if any(event["kind"] == "baseline" and event["recorded_at"] > cutoff for event in data["events"]):
        raise ValueError("Action history is unavailable before the schema upgrade")
    if cutoff < data["session"]["started_at"]:
        raise ValueError("The session did not exist at this cutoff")
    imported = set()
    versions, links, applicability = {}, {}, {}
    has_context = False
    events = [event for event in data["events"] if event["recorded_at"] <= cutoff]
    for event in events:
        key = event["import_id"], event["position"]
        if event["kind"] == "import":
            imported.add(key[0])
        elif event["kind"] == "version":
            versions[key] = event["value"]
        elif event["kind"] == "link":
            links[key] = int(event["value"]) + 1
        elif event["kind"] == "applicable":
            applicability[key[1] + 1] = int(event["value"])
        elif event["kind"] == "context":
            has_context = True
    observations = []
    for record in data["observations"]:
        key = record["import_id"], record["position"]
        if key[0] not in imported:
            continue
        evidence = [dict(item) for item in record["evidence"] if item["recorded_at"] <= cutoff]
        for item in evidence:
            if item["superseded_at"] and item["superseded_at"] > cutoff:
                item.update(superseded_at=None, replacement_id=None, reviewer=None, rationale=None)
        observations.append(dict(
            record, action_id=links.get(key), app_version=versions.get(key), evidence=evidence,
            context=record["context"] if has_context else {"role": data["session"]["role"]},
            required_cases=[case for case in record["required_cases"] if case["recorded_at"] <= cutoff],
        ))
    return dict(data, captured_at=cutoff, events=events, observations=observations,
                imports=[item for item in data["imports"] if item["id"] in imported],
                manual_actions=[dict(a, applicable=applicability.get(a["action_id"]))
                                for a in data["manual_actions"]])


def action_records(data):
    """Project each reviewed action once, retaining all its source references."""
    mapping = reconciliation_from_inventory(data)
    raw = {(r["import_id"], r["position"]): r for r in data["observations"]}
    groups = [(a.action_id, a.sources) for a in mapping.actions if a.applicable and a.sources]
    if all(a.applicable is None for a in mapping.actions):
        # Legacy sessions have no explicit applicability decisions.
        groups.extend((None, (c.source,)) for c in mapping.unmapped if c.app_version)
    records = []
    for action_id, sources in groups:
        record = dict(raw[sources[0]], action_id=action_id, sources=sources)
        record["evidence"] = [item for source in sources for item in raw[source]["evidence"]]
        record["required_cases"] = [case for source in sources for case in raw[source]["required_cases"]]
        # A scalar common to the action must not depend on which capture came first.
        for name in ("status", "incomplete"):
            if len({raw[source][name] for source in sources}) > 1:
                record["fields"] = dict(record["fields"], **{name: "conflicting"})
        records.append(record)
    return tuple(records)


def reconcile_action(store, project, session_id, action_id, *, applicable, sources=(), app_version=None, allow_group=True):
    """Record a reviewer decision and append approved source links in one transaction."""
    if type(action_id) is not int or action_id < 1 or type(applicable) is not bool:
        raise ValueError("Expected an action ID and boolean applicability")
    sources = tuple(sources)
    if app_version is not None:
        check_version(app_version)
    with store.open(project) as db:
        ensure_schema(db)
        step = action_id - 1
        if not db.execute("SELECT 1 FROM steps WHERE session_id=? AND position=? AND skipped=0",
                          (session_id, step)).fetchone():
            raise ValueError("Expected a visited action in this session")
        db.execute("""INSERT INTO action_reviews VALUES (?, ?, ?)
                      ON CONFLICT(session_id, step) DO UPDATE SET applicable=excluded.applicable""",
                   (session_id, step, applicable))
        log_event(db, session_id, "applicable", position=step, value=int(applicable))
        existing = db.execute(
            """SELECT origin, method, route, app_version FROM action_links
               JOIN records USING (import_id, position)
               LEFT JOIN action_versions USING (import_id, position)
               WHERE session_id=? AND step=?""", (session_id, step)).fetchone()
        for import_id, position in sources:
            if type(import_id) is not int or type(position) is not int:
                raise ValueError("Expected numeric source references")
            row = db.execute(
                """SELECT origin, method, route, app_version, action_links.step
                   FROM records JOIN imports ON imports.id=records.import_id
                   LEFT JOIN action_versions USING (import_id, position)
                   LEFT JOIN action_links USING (import_id, position)
                   WHERE imports.session_id=? AND records.import_id=? AND records.position=?""",
                (session_id, import_id, position)).fetchone()
            if row is None or row[2] == "unlabeled":
                raise ValueError("Expected a labeled capture in this session")
            if row[4] is not None and row[4] != step:
                raise ValueError("Capture already linked to another action")
            version = app_version or row[3] or (existing[3] if existing else None)
            if not version or (row[3] and row[3] != version):
                raise ValueError("Expected a consistent application version")
            identity = (*row[:3], version)
            if existing and existing != identity:
                raise ValueError("Action has a different origin, method, route or version")
            existing = identity
            if row[3] is None:
                db.execute("INSERT INTO action_versions VALUES (?, ?, ?)", (import_id, position, version))
                log_event(db, session_id, "version", import_id, position, version)
            if row[4] is None and not allow_group and db.execute(
                    "SELECT 1 FROM action_links WHERE session_id=? AND step=?", (session_id, step)).fetchone():
                raise ValueError("Confirm grouping before adding another source")
            if row[4] is None:
                db.execute("INSERT INTO action_links VALUES (?, ?, ?, ?)",
                           (session_id, step, import_id, position))
                log_event(db, session_id, "link", import_id, position, step)
