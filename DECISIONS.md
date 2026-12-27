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

## Theme capture review

Keep REVIEW-CANDIDATE in a separate theme-only playbook. Evaluate the fixed demo's explicit token-free form and normal exchange independently of CSRF-002. The review rule has no route names or internal policy inputs. A visible token cannot establish that the demo validated it.

## Lab control coverage

Use an optional local server audit joined by opaque POST response ID and route. A separate YAML book reports control execution independently of capture markers and enforcement. Preserve the old CLI output when --audit is omitted. The audit contains no token values or request bodies. Treat both inputs as unauthenticated local evidence.

## Audited theme review

With --audit, use matched control execution for REVIEW-CANDIDATE and retain the original observation as CAPTURE-CANDIDATE. Missing matches yield UNKNOWN.

## Theme XML review v2

Use the ordinary theme-only POST, matching demo cookie exchange, absence of the known demo token and returned theme for the capture review. Keep the fixed lab route and JSON contracts.

## Browser export without form declarations

The theme lab now issues the demo token directly in the JSON field or response header used by the browser. Token-free GETs return an empty object. The reader still recognizes older token responses.

## XML review explanations

Keep the original Python matrix format by default. The CLI uses explain=True to add XML-REVIEW-REASON and XML-LIMITS. With an audit, the reason describes CAPTURE-CANDIDATE.

## Matching HTTP evidence

Compare exact HTTP message headers and bodies after accounting for the request target, matching cookie Path and response Date. Keep header order and values. Group only within the same local capture.

## Grouped theme review

The optional grouped view reuses the explained matrix and retains the original endpoint paths. Group membership reflects matching messages only. The XML-only shortlist uses the existing review rule.

## Manual review checklists

Use a separate theme-checklist.yaml book for manual questions. The lab route allowlist scopes the capture. Checklist selection uses only observed markers, independent of route names and policy settings.

## XML route discovery

Use capture order for XML-only lab routes at the fixed loopback origin. Skip the landing page. Require one complete successful GET and POST per route. Audited runs use the original server scope.

## Mixed lab captures

For XML-only review, collapse matching exchanges per method and route while retaining their positions. Retain conflicting repeats for evidence review. Ignore standalone GETs without the lab cookie. Keep audited input strict.

## Phase 1 evidence handling

Each XML file is a separate session. The evidence index refers to the original file by digest and one-based item position. A route with multiple distinct exchanges for a method is unresolved. This avoids guessing which request is authoritative. Conflicts describe changes in the messages and carry no enforcement verdict.

## Theme XML pairing and profile versions

Use file order and route within one loopback capture as a pairing assumption. Never fall back past a failed GET. Evaluate each POST before comparing complete message pairs. Keep conflict and repeat links independently of the review result. Leave audited replay strict. Store the profile and rule versions alongside the evidence digest in each grouped CLI report. A matched review rule cannot confirm enforcement.

## Reusing the theme profile

Studio shares the client message format and uses a separate loopback handler with no audit or persistent storage. Keep its route names out of the reader and playbook. Compare embedded profiles and review questions across captures. Profile history describes revisions only. Reviewer decisions stay in the project record and XML replay creates none.

## Lab release verification

Use the existing library for reviewer identity and retirement. Compare normalized JSON values so integer position keys round-trip. Keep the closed demo rules unchanged. A successful offline compatibility check grants no approval. The bundle digest identifies declarative content and excludes capture data, reader code and reviewer identity.

## Phase 4 theme evidence matrix

Keep the matrix opt-in and use the same in-memory observations as the grouped report. Compare the original report before adding matrix data. Each capture has its own position namespace. No project data, audit information or role inference is added. The matrix reflects the current definitions and does not claim historical verification of individual markers omitted by older reports.

## Phase 5 lab checkpoint isolation

Keep archived reports immutable. Use an explicitly created local SQLite journal for each lab review because the exports have no project database run IDs. Bind each journal to the capture and definition digests and reviewer context. Use existing privacy and regression validators. Keep sanitized attachments distinct from enforcement observations and reviewer verdicts. Do not infer findings from test outcomes.

## Phase 6 reviewer reports

Derive export totals from the verified sessions and reviewer decisions from journal history. Keep the original preview format available. Compare only snapshots with matching capture identity, bundle, scope and compatible history. No inference of reviewer decisions from matches, skipped checkpoints or test attachments. A lab journal lacks verified project evidence for confirmation.

## Phase 7 queue and closure

Derive work from each verified POST and its journal history, with no duplicate queue table or rule-dependent ordering. Reserve event position zero for a journal closure because XML positions begin at one. Apply the terminal guard within the existing write transaction. Prior events remain readable. The coordinator never makes verdicts or triggers network actions.

## Phase 8 offline capture packaging

Use the existing loopback reader, grouped archive replay, journal preview and report renderer. Hash the original capture bytes to isolate sessions. Stage all generated files together in a temporary sibling directory. Compare expected bytes on subsequent imports and preserve existing reports. Verification checks reproducibility under current definitions, not authorship or server enforcement.

## Phase 9 editorial boundary

Use provider-independent JSON files after the offline release. A model may order facts and choose among supported sentences. The CLI derives all counts, verifies the Phase 8 snapshot and supplies citations. The brief identifier binds wording options and counts only. The final report digest stays local. Require opt-in, refuse overwrites and keep drafts outside the import folder. Do not infer approval or modify project records.
