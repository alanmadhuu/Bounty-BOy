# BountyBoy dashboard plan

**First milestone** — Open a saved review, find the action that needs attention and trace its decision to the evidence. A reviewer should be able to explain why Profile is unresolved in the first release run and what changed in the second.

**Full workflow** — Select a project, log a visit, preview a Burp export, reconcile captures, attach evidence, run a review, compare visits and export both reports. Browsing stays manual. The dashboard works offline with the existing per-project SQLite databases.

## Proposed UI

Use a desktop-first layout with a persistent project and session selector. On saved reviews, show the run ID, capture time and a **Saved review** label. On the current inventory, show **Live session**. Keep role, build and environment visible when available. A change of project clears session, run, filters and pending edits.

The main navigation has four destinations. **Sessions** handles imports and action mapping. **Reviews** opens the coverage overview and decision details. **History** lists runs and comparisons. **Reports** previews and exports a selected run. Evidence is accessible from an action or decision without losing the current filters.

### Review overview

Example using the first release visit. The numbers come from the saved report.

```text
Project A   /   First visit   /   Saved review              Member · build-2 · local
Run d88c094b…                                             Compare     Export

CSRF v2   Partially evaluated       2 review items       0 confirmed findings
2 visited   1 skipped   2 captures   0 unmapped           View skipped actions

Action          Documentation     Local test        Evidence      Next step
Settings        TRUE              TRUE              1, 2          View evidence
Profile         UNKNOWN           UNKNOWN           —             Review gaps

Selected action · Profile                                Source 1/2
CSRF-001   Documentation missing                         Add documentation
CSRF-002   Local regression result missing               Attach result
```

On a saved run, the next-step buttons open the corresponding live session with the action selected. The archived view stays fixed. On narrower screens, move the detail panel below the list and keep the project and session visible. Use text labels and icons alongside color. Make each action, gap and evidence reference reachable by keyboard.

### Display rules

- Show installed and selected totals and all five coverage statuses. Clicking a status filters the playbook list. The sum of status counts must equal the selected total.
- Keep rule outcomes, review items and reviewer-confirmed findings distinct. A fully evaluated playbook can contain a FALSE result. A zero finding count still leaves unresolved checks visible.
- Show skipped actions, unmapped captures, missing captures, undecided applicability and import diagnostics. Preserve the original import and position for each capture. A grouped action can reference several records.
- Show test origin, case, version, role, build, environment, output verification and supersession history. Explain missing required cases and conflicting results. A reviewer can inspect both sides of a conflict.
- Never infer a match between different sessions from action numbers alone. Compare visits side by side. For two runs on the same snapshot, show changed rules and before-and-after decisions.

## Architecture

Use a local Python service with server-rendered HTML and a small amount of JavaScript for filters, previews and selection. This fits the existing Python project and keeps the first version usable without a separate frontend build. Serve assets locally and bind only to loopback. Use an explicit project root and a per-launch session token. Validate the request origin and protect writes against cross-site requests.

Reuse the existing Python functions directly. Keep the CLI and dashboard on the same business logic. Browser requests carry project, session and run IDs. The service verifies ownership on every request, including exports. Keep database paths, raw XML, credentials, query values and raw HTTP bodies out of browser responses. Use the existing validation and sanitization functions for manual text. Escape all displayed content.

Use `history.load_run` and `reports.report_data` for saved views. Use `knowledge.inventory` and `actions.preview_reconciliation` for live work. Keep coverage calculations in `coverage.run_coverage`. A UI action that changes evidence or mappings should tell the reviewer that a fresh review is available.

## Build order and tests

### 10A. Project selection and read-only reviews

Build the local service, project picker, session list, saved-run selector and overview. Include empty, loading, unavailable and damaged-archive states. Start with existing CLI-created projects.

**Tests** — Open two projects with identical session names. Switch while a request is pending and verify the old response cannot populate the new screen. Check a missing snapshot, unknown run, empty session and wrong-project run ID. Compare the overview with the saved JSON.

**Done when** — Opening a review shows the correct project, session, run and counts without modifying the review.

### 10B. Coverage and evidence details

Build the action table, filters, evidence panel and links from unknown checks to their reasons. Include playbook failures and source positions. Show a clear empty state for zero selected playbooks.

**Tests** — Reuse the five-status fixture from `tests/test_coverage.py`. Verify that a FALSE check can appear under fully evaluated. Follow each unknown result to its action and reason. Check conflicting results, superseded evidence and missing required cases. Verify that linked captures count once and retain every source.

**Done when** — A reviewer can explain each unresolved check and identify the relevant evidence from the saved view.

### 10C. Session creation and import preview

Add project creation, authorized origins, role, visited actions and skipped steps. Select a local XML file, approve route labels and preview accepted, excluded and unreadable items before saving. Store only a short-lived preview reference in the browser. Bind that reference to the selected project and session.

**Tests** — Import `tests/burp-demo.xml` and expect three accepted records with statuses 200, 302 and 200. Cancel, retry, change projects during preview and try a stale preview. Check malformed XML, limit violations, failed writes and the 20,000-record fixture. Inspect requests, responses and logs for planted secrets.

**Done when** — A canceled or failed import leaves the project unchanged. An exact retry produces one import and the preview counts match the saved inventory.

### 10D. Action mapping and local evidence

Show manual steps beside sanitized captures. Allow explicit grouping, applicability decisions, version binding, required cases, documentation and verified suite output selection. Show a preview of overlapping imports. Require a reviewer decision before grouping. Provide a conflict resolution form with reviewer and rationale.

**Tests** — Import A, retry it, then import A+B. Reconcile A once with both source references and keep B distinct. Test incorrect origin, method, session and build. Verify that an unrelated pass, a missing output file or a changed output cannot complete the review. Test duplicate suite imports and resolution history.

**Done when** — Every capture is traceable, and a missing capture or unresolved mapping remains visible.

### 10E. Run reviews and record decisions

Add playbook selection, fresh review, rerun on a saved snapshot, notes and explicit reviewer confirmation. Show the selected policy versions and scope before saving. Preserve existing decisions on rerun. Display a distinct review item for each unresolved check unless a reviewer links checks to one finding.

**Tests** — Run CSRF with missing, passing, failing, stale and conflicting evidence. Verify that repeated clicks cannot accidentally create duplicate runs. Link two rules to one finding and confirm the count is one. Check that a failed test does not automatically confirm a finding.

**Done when** — Users can complete a review and record their decisions without editing SQLite or using the CLI.

### 10F. History, comparison and reports

Add run history, offline replay, same-session rule comparisons and side-by-side visits. Preview and export Markdown and JSON from the selected archive. Show filenames and require an explicit choice before replacing an existing report.

**Tests** — Replay after changing live mappings and removing a test output. Change a rule and verify that the original run and notes survive. Compare reports with `tests/fixtures/first.md` and `tests/fixtures/first.json`. Check special characters, zero findings with unresolved gaps, failed playbooks, interrupted writes and cross-project export attempts.

**Done when** — Both reports match the selected run on totals, decisions, skipped steps and evidence references.

## Test strategy

| Layer | Method | What to verify |
|---|---|---|
| Python regression | Run the existing pytest suite on every change | Preserve CLI, storage, evidence, replay and coverage behavior |
| Service integration | Exercise requests against temporary SQLite projects | Ownership, validation, safe errors, rollback and concurrent updates |
| Browser workflow | Use Playwright with a local test server and isolated projects | Navigate, preview, save, map, review, compare and export using visible controls |
| Accessibility | Keyboard-only walkthrough, screen reader and automated checks | Focus order, labels, status announcements and usable tables at 200% zoom |
| Visual checks | Review screenshots at 1440, 1024 and 390 pixels wide | Long labels, empty states, warnings, table overflow and detail panels |
| Performance | Load a 20,000-record fixture and measure memory and interaction time | Paginate large lists, keep input responsive and record results on the test machine |
| Privacy and offline use | Block outbound traffic and inspect rendered pages, logs and exports | No remote assets, raw traffic, secret values or unrelated project data |

## Dashboard release exercise

1. Create isolated projects A and B. Use the local demo to visit Settings and Profile and skip Billing. Capture the two selected records in Burp. Keep a separate record of the graphical click-through, which was unavailable in the previous release check.
2. Preview and import the export twice into A. Verify one import and two captures. Confirm B remains empty.
3. Attach documentation and a passing suite result to Settings only. Block outbound networking while keeping loopback available. Run the review twice.
4. Expect one partially evaluated playbook, two review items, zero confirmed findings and one skipped action. Check that the two Profile decisions are UNKNOWN and the Settings decisions reference the correct evidence.
5. Create a second session with evidence for both actions. Expect full coverage and zero review items. Compare visits, replay the first run and export both formats for each visit.
6. Verify both exports against the archived decisions and inspect project files for planted secrets and cross-project data. Record expected and actual results, UI screenshots, fixture versions and failures in the release notes.

**Release gate** — The automated suite, browser workflow and manual exercise pass. The dashboard and CLI agree on the same saved run. Any unavailable graphical test is recorded as pending.

## Scope for the first dashboard

Start with 10A and 10B. Defer a visual playbook editor, automated browsing, AI features and multi-user hosting. The first dashboard needs a reliable path from a coverage gap to its source evidence.
