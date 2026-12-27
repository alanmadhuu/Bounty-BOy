# Project decisions

- Use per-project SQLite storage to isolate sessions, evidence and saved runs. Verify project identity on open.
- Use validated YAML and deterministic three-state decisions. Keep coverage separate from reviewer findings.
- Preserve archived inputs for replay. New evidence belongs in a new review.
- Keep Python runtime dependencies in requirements.txt and test dependencies in requirements-dev.txt. Use Python 3.14 on Windows as the baseline.
- Test dashboard services with Python and exercise the graphical interface manually. Follow DEVELOPMENT_PLAN.md for the current testing approach.

## Module 10A

Use a loopback-only service and a per-launch token stored in the browser tab. Load saved reviews through read-only SQLite connections. Cancel pending requests on selection changes and discard late results even if cancellation fails.

## 14A - Use archived evidence first

Move the read-only part of Module 14 ahead of Module 11. Use one saved project, session and run. Within each playbook, key cells by action and rule. Prefer the saved decision when a gap repeats it. Keep rule-less gaps visible separately. Never reinterpret a missing cell as FALSE. This requires no migration, live lookups or changes to review semantics.

## Module 11 — Documentation version

Resolve an omitted documentation version inside the evidence write transaction using the selected session and source pair. Require a mapped capture. Store the resolved version with the evidence so replay retains the original value. Explicit versions support historical documentation. Keep source selection manual because an action may cover several captures.

## Modules 12 through 17

Use a separate SQLite library for registered knowledge and published playbooks. YAML drafts remain editable. Registration copies the definition once per ID and version. Publication binds a validated rule set to one knowledge revision and records the reviewer. Archive the approved inputs with each published review. Keep the existing direct YAML path for compatibility.

Use project-local tasks keyed by run, playbook, action and rule. Preserve task events separately from coverage. A request ID makes retries idempotent. Reviewer ownership uses local labels. New evidence requires a fresh review. A verified local suite failure and documented impact are required for a confirmed task verdict.

## Release checks for Modules 12 through 18

Validate local Markdown and YAML citation paths and heading anchors at registration and publication. Accept CSRF v3 with the same required facts and rule semantics as v2. Keep historical replay independent of current publication status.

New saved confirmations require a FALSE decision linked to a verified failing local suite result. The CLI requires reviewer and impact. The dashboard requires explicit confirmation and rationale. A checkpoint verdict also requires the matching evidence ID and impact. The saved archive preserves prior decisions for replay.

Bind the queue to the reviewer label and a digest of the local Windows username or effective Unix UID. Preserve the binding on restore. This identifies a local account. People sharing an account can use the same reviewer label. General gaps get stable run-local identifiers. Passed checks are optional.

## Archived evidence in the matrix

Use the archived evidence origin and output verification state for each matrix cell. Label local_demo and synthetic records as simulated even if the output digest matched. Preserve missing provenance as unknown.

## Bundled CSRF lab

Pin the teaching exercise to the original loopback XML after normalizing line endings. Keep its toy regression in memory and independent of project evidence. Use the existing CSRF v2 evaluator for both demonstrations.

## Lab cookie and token observations

Keep the lab marker rules in playbooks/csrf/lab.yaml. Interpret only the pinned demo conventions. Compare normal form observations with an independent in-memory state check. Keep the project importer and archived CSRF v2 contract separate from teaching data.

## CSRF lab v2

Use the toy state transition to assess the lab control. Record visible markers independently. Dummy tokens are predictable and the model supplies session cookies explicitly for all three SameSite labels.

## Loopback theme exercise

Keep two deliberately failing control models inside a loopback-only lab. The browser makes normal requests. The server computes anonymous, missing-token and incorrect-token outcomes in memory. Only lab responses supply those outcomes to the playbook. Treat the XML as unauthenticated test data.

## Capture-only browser run

Removed the server regression diagnostics from the browser lab. Only the captured normal exchange supplies marker evidence. A normal save leaves enforcement unknown.
