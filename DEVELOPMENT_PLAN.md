# BountyBoy development plan

## Local CSRF exercise

Run python -m bountyboy csrf-lab or add --json. The command checks the bundled XML digest before reading it. It groups repeated Settings GETs, preserves the three item positions and runs the existing CSRF v2 rules with the available evidence. Both rules remain UNKNOWN for both routes. The request and response metadata establish neither documentation nor a local regression outcome.

The fixed XML exercise recognizes the demo token in the Settings response. The two GET routes leave identity, state change, token unpredictability and enforcement unknown. The lab-only playbook in playbooks/csrf/lab.yaml v2 records request and response cookies and tokens, user-specific changes, cookie identity, hidden fields, custom headers, SameSite, Sec-Fetch-Site, Origin and Referer. All in-memory examples use predictable dummy values. SameSite describes fixture metadata. The simulation supplies the cookie directly and does not reproduce browser delivery.

Run python -m bountyboy csrf-lab --json for the matrix and per-case state changes. A protected example saves the normal change and rejects both simulated foreign changes. An unprotected example allows an unintended change. Missing or incorrect tokens reach two independent submissions. The protected field and header examples enforce equality. The context example checks request context. The unprotected and ignored-token forms fail. Compare the protected and ignored examples, then the context and unprotected examples. Each pair has matching visible markers and different outcomes. Test with python -m pytest tests/test_csrf_lab.py -q.

## Current priority after the dashboard release

Reduce the time spent reading saved evidence. Keep the dashboard available and pause UI expansion. The BountyPilot handoff predates the implementation. Keep BountyBoy as the package name and use the following mapping to avoid restarting Phase 0.

| Original phase | Repository evidence | Remaining work or boundary |
|---|---|---|
| 0 Foundation | Python CLI, isolated SQLite projects, tests and YAML validation | Keep existing validators. No Pydantic migration planned. |
| 1 Discovery | sessions.Record retains position, origin, method, route label and optional status. actions.Reconciliation links sources to manual actions. | This is a limited import. Raw headers, cookies, parameters and bodies are unavailable to the matrix. A missing field means unknown. |
| 2 Knowledge and 3 Playbooks | Project facts, versioned YAML and one CSRF definition | Modules 12 and 13 cover reusable citations, review ownership and publication. |
| 4 Investigation | Three-state decisions, coverage, archive and new 14A matrix | Rows represent recorded actions. No automatic vulnerability identification. |
| 5 Execution and 8 Burp CLI | Manual XML import and local regression evidence | Live adapters, active tests and automated reconnaissance are outside this offline plan. |
| 6 Reporting and 7 Coordination | Saved reviews, comparison, replay and Markdown/JSON exports | Modules 15-17 added checkpoints, reviewer verdicts and a persistent queue. |
| 9 AI and 10 Validation | No runtime AI dependency. Two-visit synthetic exercise exists. | Keep AI deferred. Measure review effort under 18. |

### 14A. Saved review matrix (implemented ahead of 11)

Read one archived run, group by playbook and action, merge matching rule gaps and decisions, then render text or JSON. Preserve source and evidence IDs. This is the first part of Module 14. It can ship independently because it needs no new schema. The full property matrix still depends on Modules 11-13.

**Acceptance**: Verify the first fixture narrows four checks to two unresolved checks. Preserve FALSE, undecided applicability, skipped actions and failed playbooks. Reject a different project or session. Read the first snapshot unchanged after a second visit.

**Next development prompt for Module 11**: Use the two local fixtures to trace one action from import position through mapping to archived evidence. Compare the manual inputs needed by inventory, review and matrix. Record duplicate entries and elapsed review time. Test two roles and projects before proposing a schema change. Keep the archive immutable and document any missing provenance. Do not infer behavior from missing metadata.

The original release goal and numbered milestones below remain as implementation history and backlog.

**First release goal** — Browse an authorized application manually, import a saved Burp session into one project, and produce a repeatable CSRF control review offline. Every result should explain what was recorded, what remains unknown and which evidence supports it.

You choose the pages and actions to visit. BountyBoy never clicks links, crawls, replays requests or calls an AI service. A session describes only what you visited. A reviewer decides whether to record a confirmed finding.

## What the three engines can tell you

| Engine | Question | Output |
|---|---|---|
| Knowledge (module 3) | What did we observe? | Session facts, sources and collection gaps |
| Reasoning (modules 4–6) | What does the evidence support? | Rule decisions with explanations |
| Coverage (module 7) | What could we evaluate? | Playbook totals and unresolved questions by action |

The current Burp importer records method, origin, route label, source position and optional response status. Header and cookie observations remain unknown. The CSRF matrix uses separate documentation and local test evidence. Each referenced evidence record now carries its archived origin in the matrix.

An observed marker is a fact. A rule may flag it for review. Only a reviewer can confirm a finding after validating the weakness and its impact. For example, recorded cookie attributes can be inspected directly, while a single response cannot establish that authorization works across users or that a business workflow is secure.

Adding playbooks expands the questions you can ask of saved evidence. It cannot recover unvisited actions, omitted fields or unobserved server behavior. Even full coverage of the selected playbooks says nothing about vulnerabilities outside those checks.

## Manual workflow

1. Create or select a project and record its authorized origins. Start a named session such as “Account settings, signed in as test user.”
2. Browse through Burp manually. Note the actions you completed and any steps you skipped. Export the relevant history to a local file.
3. Preview the import. Check the project, session, origins and counts of accepted, excluded and unreadable records before saving.
4. Review the session inventory and attach any relevant control documentation or local regression test results. Mark gaps explicitly.
5. Run the selected playbooks offline, starting with CSRF. Check the coverage summary, follow each result back to its evidence, record your review and export a Markdown report.
6. After another manual visit, import a new session. Compare the two reviews without overwriting earlier decisions.

## Build order

Use Python, SQLite, YAML and pytest for the first release. Start with a CLI so the complete workflow can be tested before building a dashboard. Each module below builds on the preceding work. Advance when its exit criterion passes.

### 1. Project manager and storage

Create a separate `projects/<project-id>/project.db` for each project. Keep reports and sanitized evidence inside the same project directory. Store the project ID, allowed origins and schema version in the database. Verify the ID whenever opening a project.

**Tests** — Use temporary directories and real SQLite files. Create two projects with identically named sessions, reopen both and check isolation. Reject invalid paths and mismatched IDs. Interrupt a migration and verify rollback.

**Exit criterion** — A write, migration or export in project A leaves project B unchanged.

### 2. Manual session log and import adapter

Record session ID, time, user role, action notes and skipped steps. Obtain a sanitized export from a local demo app before choosing the first Burp format. Keep format-specific parsing behind an adapter so the core stays independent of the CLI repository.

Preview records in memory. Enforce the selected origins and discard credentials, cookie values, query values and raw bodies before persistence. Retain only approved metadata and sanitized route labels. Keep the original export outside the project.

**Tests** — Use fixtures for a valid export, empty file, malformed record, mixed origins and missing response. Plant fake secrets in input fields and check the database, logs, errors and reports for leaks. Cancel a preview and verify zero writes.

**Exit criterion** — Preview counts reconcile with the input. Unsupported formats fail clearly and leave the project intact.

### 3. Knowledge base and evidence history

Store sessions, imports, observations, control evidence and source references separately. Give each imported record a stable reference within its session. Keep repeated visits in different sessions distinct. Record which fields were collected, omitted or redacted.

**Tests** — Import the same file twice into one session, then into a second session. Verify that the first retry adds no duplicate observations and the second session retains its own history. Inject a failure halfway through an import and check transaction rollback.

**Exit criterion** — Every saved observation can be traced to one project, session, import and source record. The inventory distinguishes incomplete records from unvisited steps.

### 4. Playbook loader and validator

Start with one configuration file, `playbooks/csrf/setup.yaml`. Define a version, stable rule IDs, permitted fact names, expected types, conditions and review messages. Support a small set of comparisons and logical operators. Load YAML as data only. Reject executable expressions, arbitrary SQL and unknown fields.

**Tests** — Validate one good fixture and invalid variants with duplicate IDs, missing versions, unknown operators, wrong types and excessive nesting. Check that errors identify the affected rule and field.

**Exit criterion** — A reviewer can change a review requirement in YAML and validate it without editing Python. Invalid playbooks create no results.

### 5. Deterministic reasoning engine

Read an immutable snapshot of the selected session's facts. Evaluate each rule using three-valued logic. Return the rule ID, result, explanation and evidence references. Keep database writes outside the evaluator.

| Result | Meaning |
|---|---|
| TRUE | Recorded evidence satisfies the condition. |
| FALSE | Complete evidence explicitly contradicts the condition. |
| UNKNOWN | Evidence is missing, redacted, incomplete or conflicting. |

For example, a check for the presence of a permitted metadata field can return FALSE only if the relevant collection was complete. A missing response yields UNKNOWN. A field's presence alone cannot establish whether CSRF protection works.

**Tests** — Use parameterized truth tables for AND, OR and NOT, including UNKNOWN. Test present, explicitly absent, redacted and conflicting facts. Shuffle input order and repeat the run with networking disabled.

**Exit criterion** — Identical facts and playbook versions produce identical ordered decisions and evidence references, excluding run timestamps and IDs.

### 6. CSRF control review

Use the first playbook to check whether a reviewer documented the intended CSRF protection, supplied a local regression test result and linked both to the relevant application version and action. Keep documentation status separate from test outcome. Report missing evidence as a review task.

**Tests** — Use a local demo application's test suite and synthetic evidence. Cover a documented passing control, a recorded failing test, an outdated test, contradictory records and an action with no evidence. Compare the output with the acceptance table below.

**Exit criterion** — The playbook explains each review task and never turns absent documentation or a failed check into an automatically confirmed vulnerability.

## Next work after Module 6

Modules 6A–6E and the four pre-coverage fixes below are complete. The original audit ran 91 tests. The latest verification ran 176 tests. Use the shared action snapshot and the recorded evidence history when building Module 7.

### 6A. Prevent incorrect CSRF conclusions

**Observed** — The review assigns meaning by rule ID. In a temporary copy of the playbook, changing the test rule to check documentation made a documented action with a failed test show as complete. The edited YAML passed validation.

**Build** — Validate the CSRF playbook's meaning before evaluation. Require a supported version and distinct documentation and test rules. Require each to check its corresponding boolean fact for true. Allow message edits. Reject incompatible policy changes with the rule ID and expected condition. Require current documentation and a current passing result for the same action before displaying “evidence complete.”

**Acceptance tests** — Substitute the documentation fact for the test fact, swap conditions, invert a boolean, use a presence check and supply an unsupported version. Each invalid policy must stop before producing decisions. Run all six acceptance cases again with a message-only edit. A failure must still link to its test record.

### 6B. Protect sensitive project data

**Observed** — A fake cookie pasted into a manual step appeared verbatim in SQLite. The importer filters traffic, but roles, notes, evidence summaries and report text follow other write paths. The original export may also contain private data.

**Build** — Apply shared validation to manual inputs before writing. Reject pasted raw HTTP, credential headers and recognizable secret values with a field-specific error that omits the input. Show a sanitized preview for free text and export only approved fields. Document the limits of automatic detection. Add a project retention policy covering source exports, local databases, temporary reports and backups. Keep user-owned source deletion under explicit user control.

**Acceptance tests** — Plant unique fake credentials and personal data in each input path. Check database files, journals, logs, errors, temporary files and reports. Verify rejected writes leave no new rows. Confirm an ordinary note with punctuation and Unicode survives unchanged. Test report-write failure and cleanup.

#### Project retention policy

Use `bountyboy.privacy.preview_text(value)` before displaying or approving manual text. A match withholds the whole field. Correct the source text before saving. Session, evidence and report writes repeat validation. Export only reviewed text and approved metadata. Review reports before sharing.

Detection uses patterns for HTTP traffic, credentials and common personal identifiers. It can miss names, addresses, unfamiliar tokens, encoded values and secrets without recognizable context. It can also flag harmless text. Existing files and backups may contain older entries. Review them separately.

| Material | Retention and disposal |
|---|---|
| Original Burp exports | Keep outside project storage with restricted access. Once import and verification finish, the owner decides whether to delete or retain each source. BountyBoy never deletes source files. |
| Project database, journals, evidence and reports | Keep only for the assessment and required review period. Record a disposal date at project creation. At expiry, close connections and remove the project directory and exported copies through the owner's approved process. |
| Temporary reports | Remove after publication or failure. After a crash, check the report directory for abandoned temporary files once writers have stopped. |
| Backups | Restrict access and encrypt backups. Track copies and apply the same disposal date unless a documented retention obligation requires longer storage. |

Retention dates and disposal are manual project-owner responsibilities. File deletion alone cannot guarantee physical erasure.

### 6C. Reconcile manual actions with captured records

**Observed** — Importing one record and then a cumulative export containing that record plus one repeat produced three reviews labeled “settings.” A manually logged visit with no captured record disappeared from the review. A route label alone cannot distinguish viewing and saving settings. Whole-file digests handle exact retries only.

**Build** — Give each manual action a stable ID within its session. Let the reviewer link zero, one or several observations to it and record whether CSRF review applies. Preserve origin, method, approved route label, role, application version and source positions. Keep unmapped records, visits missing a capture, skipped steps and explicitly inapplicable actions visible. Offer a reconciliation preview for overlapping exports. Preserve intentional repeats and ambiguous matches until reviewed. Keep the original source links when records are grouped.

**Acceptance tests** — Import A, retry A, then import A+B. After reconciliation, count A once and retain both source references. Preserve two genuine repeats and distinguish identical paths across origins, roles and methods. Include a visit with no capture, an unlabeled record and a skipped action. Verify each appears in the correct category. Check that evidence for one action cannot complete another.

### 6D. Validate real exports and bound resource use

**Open risk** — Module 2 has synthetic XML coverage. Compatibility with an actual sanitized Burp export is still unverified. The importer holds the file bytes, decoded text, XML tree and preview records in memory. A large session can exhaust memory. A single unreadable count gives reviewers little help identifying lost coverage.

**Build** — Capture a sanitized fixture from the local demo using Burp's Save items workflow. Record the producing version, export settings and expected counts. Parse incrementally with configurable size and record limits. Bound retained preview data, calculate the digest while reading and preserve cancellation without project writes. Return sanitized reason codes and source positions for excluded or unreadable items.

**Acceptance tests** — Compare a real demo export against its manual inventory. Include encoded bodies, redirects, missing responses, mixed origins and unsupported records. Test just below and above each limit, cancellation and truncation near the end. Verify counts reconcile, memory stays within the documented budget and failed imports leave no partial data.

#### Module 6D verification

The local demo fixture in `tests/burp-demo.xml` came from Burp Suite Community Edition 2026.11.1 using Proxy → HTTP history → Save items with Base64 encoding enabled. Only synthetic loopback traffic was sent. The manual inventory contained three GET requests for settings, a redirect and settings again with a demo query. The importer matched statuses 200, 302 and 200 with three accepted, zero excluded and zero unreadable. The database retained approved route labels and omitted the query, raw traffic and demo token.

The default `ImportLimits` allow 64 MiB and 20,000 items, including rejected items. The reader hashes 64 KiB chunks, retains sanitized metadata and per-item diagnostics, and checks cancellation between chunks. A limit violation or malformed XML aborts the entire preview. Configure smaller limits through `preview_burp` for constrained environments.

The regression budgets in `tests/test_burp_stream.py` cover peak Python allocations measured by tracemalloc during preview. A 32 MiB encoded response must stay below 2 MiB and a 20,000-item export with short URLs below 12 MiB. The measured peaks were approximately 0.39 MiB and 5.27 MiB respectively. These are fixture-specific budgets. Native parser allocations, unusually long XML tokens and overall process memory can vary.

### 6E. Make regression evidence reproducible

**Open risk** — The in-process demo uses one test session. Its failing case simulates a stale form token. A manually entered pass currently carries the same weight as a result produced by the local suite. Conflicting outcomes stay unresolved indefinitely for the same version.

**Build** — Record evidence origin, test case and run IDs, build identifier, environment, role, execution time and a reference to sanitized test output. Distinguish reviewer attestations from imported suite results. Add an explicit supersession record with reviewer, timestamp and rationale. Keep previous evidence accessible. Expand local regression coverage to independent sessions, session expiry and normal form submission. Check both response and saved state.

**Acceptance tests** — Reimport a test run without duplicating evidence. Verify that another role, build or environment cannot satisfy a current check. Keep conflicting outcomes unknown until a reviewer resolves them. Reconstruct decisions before and after that resolution. Confirm the report identifies which checks ran in the demo and which used synthetic evidence.

### Pre-coverage verification after Module 6E

Schema version 7 adds required case declarations, output digests, mapping history and import diagnostics. The four audit cases below passed against temporary SQLite projects. The full suite passed 176 tests.

1. **Required regression cases and verified output.** Call `set_context`, then `require_cases` for a bound capture. Linked captures share the union of required cases. A local suite can write its sanitized result with `write_suite_output` before `import_run`. Each output reference identifies a JSON file in the project's evidence directory. Import checks the complete result against the project, session, capture, run and case. Inventory rechecks the SHA-256 digest. A missing or mismatched output blocks import. A changed file loses verification. Missing required cases or an absent case list leave a passing result UNKNOWN. Tests cover an unrelated passing case, a partial case list, changed output and a complete set. A digest verifies consistency with the submitted data. It cannot establish who ran the suite.
2. **Shared action-level evaluation.** Both the generic engine and CSRF review use `action_records` to combine linked captures. Decisions carry the action ID and all source positions. Conflicting scalar values remain unknown. Two linked captures produce one decision per rule. Unmapped and uncaptured work remains visible through reconciliation. Legacy sessions with no applicability decisions retain bound per-record reviews with no action ID. Module 7 must surface these as unresolved until mapped.
3. **Historical mapping replay.** The inventory records import, binding, context, applicability and link events. Use the review's `captured_at` UTC timestamp as the `as_of` cutoff to reproduce the mapping, required cases and evidence state. Tests reopen a project after adding a link and changing applicability, then reproduce the earlier reviews. Pre-upgrade mappings have only a migration baseline. Earlier cutoffs fail explicitly. Replay still requires intact output files and the original playbook. Module 8 will archive complete run inputs and policy versions.
4. **Persistent import diagnostics.** Each import retains sanitized source positions and reason codes for excluded and unreadable records. Retries preserve the same import. Reopening the project restores the diagnostics. Older imports with missing details expose `diagnostics_complete = false` until the matching source is reimported. Tests check that the stored reasons match the preview and omit raw traffic.

## Remaining modules

### 7. Coverage engine

Use the shared action snapshot, reviewed action IDs and applicability decisions. Count each applicable rule once per action. Surface missing captures, incomplete import diagnostics, missing required cases and unresolved mappings alongside the five playbook statuses. An unresolved action must never silently improve the coverage summary.

Run each selected playbook against the same saved session snapshot. Ship CSRF first and use synthetic playbooks to test aggregation. For each playbook, list the required checks for applicable observed actions. Link every UNKNOWN to the action, rule and reason the evidence was insufficient. Show skipped actions separately.

Assign each successfully evaluated playbook exactly one status.

| Status | Counting rule |
|---|---|
| Fully evaluated | Every required check returned TRUE or FALSE |
| Partially evaluated | Some required checks returned TRUE or FALSE and others returned UNKNOWN |
| Insufficient evidence | All required checks returned UNKNOWN |

If no checks apply, count the playbook as **not applicable**. If execution fails, count it as **failed** and show the error. Report installed and selected totals separately. The five status counts must sum to the selected total. Count review items and reviewer-confirmed findings separately by their unique IDs. A fully evaluated playbook can still have open review items.

**Tests** — Select five synthetic playbooks, one per status, and leave a sixth unselected. Assert six installed, five selected and one in each category. Include a FALSE result in the fully evaluated case. Verify that two rules referencing the same finding count it once. Test an empty selection and a session with only skipped actions. Neither should report full coverage.

**Exit criterion** — Every selected playbook is accounted for exactly once. A reviewer can trace each gap to the affected action and missing evidence or to a recorded execution error.

### 8. Review history and reproducibility

Snapshot the action mappings, evidence provenance, policy validation result and any supersession decisions used by the run. Test restoration into a fresh temporary project and compare decisions and references with the original.

Save the playbook version and content digest, engine version, sanitized input snapshot, decisions and reviewer notes. Keep human dispositions separate from computed results. Reproduce a review by rerunning its saved inputs offline. Preserve earlier runs when rules change.

**Tests** — Reopen a project and reproduce a saved run. Change one rule and verify the comparison identifies the change. Add reviewer notes, rerun and confirm the notes survive. Verify that missing snapshots produce an explicit error.

**Exit criterion** — A reviewer can explain why two runs differ and recover the evidence used in either one without revisiting the website.

Save the selected playbook versions and coverage breakdown with each run. Test adding a new playbook to an old snapshot. Verify that the original report stays unchanged and that newly required facts unavailable in the snapshot produce UNKNOWN.

### 9. CLI and reports

Include the sanitized import preview, overlap reconciliation, missing captures, role and build context, and evidence origin in the workflow. Test a report with zero confirmed findings and unresolved gaps.

Connect project selection, session creation, preview, import, review, comparison and export. Show the active project and session before saving. Include manual coverage, skipped actions, playbook status counts, evidence gaps, rule outcomes and reviewer-confirmed findings in separate report sections. When no findings are confirmed, still show unresolved checks and failed playbooks.

**Tests** — Run the CLI end to end against temporary projects. Compare Markdown and JSON output with reviewed reference files. Check empty sessions, interrupted imports, special characters in notes and attempts to export another project's records.

**Exit criterion** — A user can complete the manual workflow with no direct database edits. Both report formats agree on counts and evidence references.

#### CLI workflow and verification

Run from the repository root with Python 3.11 or later and the dependencies in `requirements.txt`. In the local Windows environment use `.venv\Scripts\python.exe -m bountyboy` in place of `python -m bountyboy`. Use `--root` before the command to select another project directory. The example uses the sanitized Burp fixture and a new project ID.

```powershell
python -m bountyboy create demo http://127.0.0.1:39078
python -m bountyboy session demo visit --role member --action Settings --action Redirect --skip Billing
python -m bountyboy preview demo visit tests/burp-demo.xml --route /settings=settings --route /redirect=redirect
python -m bountyboy import demo visit tests/burp-demo.xml --route /settings=settings --route /redirect=redirect --save
python -m bountyboy inventory demo visit
python -m bountyboy map demo visit 1 --source 1/1 --source 1/3 --version 2.0
python -m bountyboy map demo visit 2 --source 1/2 --version 2.0
python -m bountyboy context demo visit build-2 local
python -m bountyboy cases demo visit 1/1 settings-form
python -m bountyboy document demo visit 1/1 2.0 spec "Session-bound protection"
python -m bountyboy review demo visit
python -m bountyboy history demo visit
```

To import a suite result, first have the local suite write its sanitized output with `write_suite_output`. Use `python -m bountyboy result demo visit OUTPUT_REF` with the filename stem, then run the review again. Without that result, the test outcome remains UNKNOWN.

Replace the placeholders with IDs from the review or history output. The export command defaults to both formats in `projects/demo/reports`. Use distinct report names to preserve earlier exports.

```powershell
python -m bountyboy replay demo visit RUN_ID
python -m bountyboy note demo visit RUN_ID reviewer "Reviewed the evidence" --disposition open
python -m bountyboy export demo visit RUN_ID first --format both
python -m bountyboy review demo visit --from-run RUN_ID --playbook playbooks/csrf/setup.yaml
python -m bountyboy compare demo visit RUN_ID NEW_RUN_ID
```

For a second visit, use `compare demo visit RUN_ID NEW_RUN_ID --other-session second`. The comparison shows each session's results separately because action IDs are local to a visit. Use `python -m bountyboy --help` for all commands.

**Verification** — The 194-test suite passed. The CLI workflow used the Burp Community 2026.11.1 fixture and the in-process settings demo. It verified two projects, a repeated import, two reviewed actions, one skipped step, offline replay, a second visit and both report formats. The first review had one partially evaluated playbook, two review items and zero confirmed findings. The second had one fully evaluated playbook. The Markdown reference covers the full report. The JSON reference checks counts, source positions, evidence IDs and rule outcomes. Separate tests exercised cancellation, failed playbooks, special characters, reviewer confirmations and project isolation. A separate process smoke test verified the module entry point and both exports. The interactive manual release exercise remains a separate check.

## CSRF acceptance cases

Use one synthetic action per row. Unless specified, documentation and test evidence refer to the same action and application version.

| Input evidence | Expected review output |
|---|---|
| Documented control and passing local test | Evidence complete for this action |
| Documented control and failing local test | Review failed test and link its record |
| Passing test for an older version only | Current outcome unknown |
| Conflicting outcomes for the same version | Flag conflict and retain both sources |
| Manual visit with no control evidence | Insufficient evidence |
| Action listed as skipped | Outside observed coverage |

## Release test

Run automated tests on every change using synthetic fixtures and temporary databases. Before release, perform this manual exercise with a local demo app.

1. Create projects A and B. Browse two actions for A, skip a third and export the session.
2. Import twice into A. Verify that counts stay stable and B remains empty.
3. Attach a passing test to one action and leave the other undocumented. Disconnect networking and run the playbook twice.
4. Verify that both runs agree. With one documented action and one missing evidence, expect one partially evaluated CSRF playbook, one skipped action listed separately and zero confirmed findings. Check both report formats.
5. Add new evidence in a second session. Compare results, reproduce the original review and inspect both exports for secrets and cross-project data.

**Release gate** — All module tests, checks 6A–6E, the four pre-coverage checks and the manual exercise pass. Record the fixture version, expected and actual outcomes, and any failures in the release notes.

## Remaining work and build order

**Status on 26 December 2026** — Modules 1–9, including 6A–6E and the pre-coverage fixes, are implemented. The [release record](RELEASE_NOTES.md) documents 194 passing tests and an interactive local exercise through a text client. The graphical walkthrough remains open. Module 10A has read-only storage and history groundwork. Its interface and acceptance tests are pending. Modules 11–18 below are proposals.

Keep the BountyBoy name, Python CLI, per-project SQLite databases, YAML playbooks, existing validators, pytest and JSON/Markdown reports. The BountyPilot handoff describes a longer-term design. Its phase numbers do not replace this project's milestones. Keep existing archives readable and retain explicit reviewer decisions.

### Two workflows

- **Knowledge preparation** — A maintainer records sources and control requirements, drafts a versioned definition and playbook, validates both and submits them for human approval. The library contains no project traffic. Publishing a revision leaves earlier versions available for replay.
- **Project review** — A reviewer selects a project, imports a manually recorded visit, checks the evidence, reviews unresolved questions and exports a saved assessment. Additional evidence creates a new review. The coordinator manages project work only.

Keep this roadmap offline. Use sanitized fixtures and local demo results. Browsing stays manual. Live adapters, automated target discovery and active testing are outside this plan. The proposed execution stage is limited to recording manual checkpoints and accepting existing local test results.

### Before 10A — Preserve the working baseline

Inventory tracked and untracked files before the first Git commit. Check exclusions for databases, exports, reports, credentials, environments and local dependencies. Record setup and test commands in README.md, contributor guidance in AGENTS.md, milestone results in PROGRESS.md and design choices in DECISIONS.md. Reuse the current dependency setup. Consider Pydantic only if it solves a demonstrated validation gap.

**Test and exit** — Recreate the environment in a clean directory, run pytest and the CLI smoke test, and inspect the proposed commit for sensitive files. Record the actual count and any failures. Keep Windows as the verified environment and record macOS compatibility only after testing there.

### 10A–10F. Finish the dashboard

Follow the [dashboard plan](DASHBOARD_PLAN.md) in order. Use the existing CLI and saved reports as references before extending the data model.

| Step | Deliverable | Acceptance check |
|---|---|---|
| 10A | Project, session and saved-run selectors with read-only overview | Switch between projects with identical session names during a pending load. Reject mismatched IDs, handle empty and damaged archives, match saved JSON and verify unchanged database contents. |
| 10B | Coverage and evidence details | Trace each decision to its source. Verify missing, stale and conflicting evidence stays visible. |
| 10C | Session creation and import preview | Cancel without writes, retry without duplicates and reject out-of-scope records. |
| 10D | Action mapping and local evidence | Reconcile overlapping exports and verify source, version and project isolation. |
| 10E | Reviews and reviewer decisions | Check repeated submissions, explicit confirmation and preservation of earlier decisions. |
| 10F | History, comparison and exports | Replay the first visit after the second and compare both formats with the selected archive. |

**Browser testing decision** — For this roadmap, use manual graphical and keyboard walkthroughs plus automated Python service tests. This replaces the Playwright step proposed in the dashboard plan. Record graphical checks separately from service tests. Complete the dashboard release exercise before extending the workflow.

### 11. Shared observation records

Document which sanitized fields the current importer retains, what it deliberately discards and which values can be unknown. Preserve method, reviewed action, source reference, timestamp and available role, build and environment context. Keep raw secrets out of storage. Document identity and grouping rules before changing them. Use a fixture reader for repeatable local tests.

**Test and exit** — Import overlapping fixtures across two roles and projects. Verify independent records, stable references, visible missing context and unchanged historical reports. Test migration rollback on a temporary copy.

**Module 11 implementation** — Use the existing inventory as the shared record. Within a project, import ID and position identify a capture. The session and file digest identify a repeated import. The reviewer groups distinct positions by mapping them to an action. See README.md for the Settings trace. Reuse the mapped version in document when omitted. Preserve explicit historical versions. No schema migration was needed. The fixture measures repeated inputs. Human review time remains unmeasured.

## Implementation status for Modules 12 through 18

The shared library and published review path are available. The saved matrix now includes evidence requirements. The CLI supports manual checkpoints, reviewer verdicts, source-bound local evidence intake and a persistent queue. See README.md for commands and PROGRESS.md for test results.

The 26 December 2026 release exercise passed the automated checks for Modules 12 through 18. See RELEASE_NOTES.md for the results and manual checks still due. The queue includes rule checks and general gaps. Use --include-passed to review resolved checks. CSRF versions 2 and 3 share the same strict rule contract. A new revision requires a new publication.

The remaining manual checks cover a complete keyboard-only walkthrough, a screen reader, actual browser zoom and responsiveness with 20,000 records. Keep optional AI deferred.

### 12. Reusable control knowledge library

Separate general control documentation from Module 3's project observations. Give each definition an ID, version, citations, purpose, assumptions, required evidence, limitations and review owner. Start with the existing CSRF documentation. Keep draft, approved and retired versions distinguishable.

**Test and exit** — Reject missing references and duplicate versions. Reuse one definition across two isolated projects. Verify that editing a draft cannot change a saved review or disclose project information.

### 13. Playbook review and publication

Extend Module 4 with a human approval record for each published version. Link the declarative review rules to a specific knowledge revision. Document evidence requirements, manual checkpoints and review criteria. Preserve the existing CSRF YAML through a compatibility test. Keep executable code out of definitions.

**Test and exit** — Check invalid references, circular dependencies, unapproved edits and retired versions. Reproduce an archived decision using its original versions after publishing a revision.

### 14. Evidence matrix

Present existing decisions as a table of reviewed actions and documented control properties. Derive columns from the selected approved definitions. Keep recorded presence, documented requirements and verified local behavior separate. Show TRUE, FALSE or UNKNOWN and link each supported value to its source. Show missing evidence as an open question. Applicability alone cannot confirm a finding.

**Test and exit** — Compare the table with saved rule decisions. Check missing, conflicting and stale information, changed roles and skipped actions. Verify that a new definition needs no permanent database column and that earlier snapshots stay fixed.

### 15. Manual checkpoints and local evidence intake

Let a reviewer pause a review, record an outstanding question, attach a sanitized result from an existing local suite, or skip a step with a reason. Validate project scope, reviewer authority and evidence provenance before accepting a change. Label simulated records throughout the workflow.

**Test and exit** — Restart during a checkpoint, submit twice, cancel and try an unrelated project or build. Verify one accepted record, no unintended writes and no outbound requests. Simulated evidence cannot support a real finding.

### 16. Reviewer verdicts and reporting

Keep Module 7's five coverage statuses and Module 5's three truth values unchanged. Add a separate, reviewer-owned assessment field. Preserve legacy reports without inventing missing verdicts.

| Proposed verdict | Meaning |
|---|---|
| CONFIRMED_VULNERABLE | A reviewer documented verified behavior, impact and supporting evidence. |
| POTENTIALLY_VULNERABLE | A reviewer recorded a concern requiring validation. |
| INCONCLUSIVE | Available evidence is insufficient or contradictory. |
| NO_ISSUE_OBSERVED | The completed review found no issue within its documented scope. |
| NOT_APPLICABLE | A reviewer documented why the control does not apply. |
| NOT_TESTED | The relevant check was not performed. |

**Test and exit** — Exercise all six verdicts independently of coverage. Reject confirmation based solely on a marker, status code, simulation or AI suggestion. Compare reviewer, rationale, limitations and evidence references across the dashboard, JSON and Markdown.

### 17. Offline review coordinator

Connect the tested services with a persistent queue of manual review tasks. Track pending, paused, completed and cancelled work per project. Resume at the last saved checkpoint. On new evidence, offer a fresh review and retain prior results. Stop when the reviewer closes the review or no tasks remain. Keep knowledge publication and control-specific decisions outside the coordinator.

**Test and exit** — Interrupt and resume each stage, repeat a submission and switch projects. Verify no duplicate decisions or exports, no updates to old runs and agreement with the same workflow completed directly through the CLI.

### 18. End-to-end validation

Repeat the local release exercise from a clean setup with two projects, two visits, a revised definition, interrupted review and both report formats. Check offline operation, privacy, accessibility, migration and replay. Measure full-run performance before considering incremental evaluation. Compare any optimized result with a full rerun.

**Test and exit** — Record fixture versions, commands, expected and observed outcomes, test counts, manual checks and limitations in the release notes. Verify the complete workflow with AI disabled.

### Optional follow-up — AI assistance

Consider provider-independent drafting of documentation and summaries only after the offline release passes. Require explicit opt-in and human review. Keep AI outside approval, policy, evidence and verdict decisions. Never send project data to a provider by default.

**Test and exit** — Disable or disconnect the provider and verify identical deterministic results. Reject unsupported claims and check that drafts cannot modify approved records.

## Development cycle and decisions still open

For each module, record the objective, inputs, outputs, implementation steps, test cases and acceptance checklist. Review the change and record the tested revision before advancing. Keep the existing schema and validation behavior until a migration is justified. Record decisions on identity rules, library format, approval ownership, compatibility and any optional AI provider before implementing the affected feature.

## Loopback theme exercise

Run python -m bountyboy.theme_lab and open http://127.0.0.1:39182/ in an isolated local browser. Choose Run theme checks once. Stop with Ctrl+C. Use python -m bountyboy.theme_lab --xml FILE with a base64 Burp export containing one GET and POST per route. The capture reader rejects diagnostic responses. It reports visible observations and leaves enforcement, cookie dependency, persistent change and unpredictability unknown for ordinary saves.
