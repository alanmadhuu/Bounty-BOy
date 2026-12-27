# Progress

## Pre-10A baseline

Modules 1–9 and hardening checks are complete. The existing Git history starts at e095fea. The baseline adds setup instructions, contributor guidance, decisions, test dependencies and exclusions.

A fresh export of the Git index on Windows with Python 3.14.5, PyYAML 6.0.5 and pytest 9.2.0 passed all 194 tests in 11.15 seconds. The CLI created a loopback demo project and its SQLite database. Git ignored sample database, credential, export, report and environment paths.

## Module 10A

The loopback dashboard offers project, session and saved-run selection, coverage filters and a read-only overview. The Python suite passed 198 tests. The Node selection test passed with a delayed response after a project switch. Both release visits matched their JSON coverage counts, review items and findings. Database files were byte-for-byte identical before and after viewing.

The first visit showed partial coverage and two review items. The second showed full coverage and zero review items. Both had zero confirmed findings. Manual graphical and keyboard checks remain open. Module 10B covers evidence details.

## Module 10B

The action table filters by result and links each decision to its explanation, capture positions and attached evidence. The evidence panel shows version, test context, verification and supersession. Missing captures and undecided applicability appear as unresolved checks.

All 205 Python tests and both JavaScript tests passed. The checks covered all five coverage statuses, a fully evaluated FALSE result, empty selection, failed playbooks, missing required cases, stale results, conflicting results, supersession and grouped captures. All eight decisions across the two saved visits matched their JSON references and explanations. Database contents remained unchanged. Manual graphical and keyboard checks remain open.

## Module 10C

Project and session creation, scoped XML preview, route approval, cancel and save are available in the dashboard. Preview references expire after five minutes and are bound to project and session. A scope change invalidates the preview.

The 212 Python tests and three JavaScript tests passed. The demo export yielded 200, 302 and 200. Exact and concurrent retries produced one import with three records. Cancellation and an injected write failure preserved database bytes. Mixed-scope input saved only the authorized record. The service accepted 20,000 records and rejected 20,001, malformed XML and stale references. A delayed response after switching projects was discarded. Manual graphical verification remains open.

## Module 10D

The live session view supports explicit mapping, overlap inspection, version binding, required cases, documentation, verified suite outputs and conflict resolution. Saved reviews remain separate.

All 215 Python tests and four JavaScript tests passed. Import A, retry A and import A+B produced two imports. Grouped A retained both source references and B stayed separate. Invalid origin, method, route, session, version and build checks passed. A second project stayed byte-for-byte unchanged. An unrelated pass, missing output and altered output left the review incomplete. Duplicate suite imports returned the original evidence ID. Conflict resolution retained the reviewer and rationale. The manual browser walkthrough remains open.

## Module 10E

The dashboard previews scope and policy versions, runs selected playbooks, reruns saved snapshots and records notes and explicit confirmations. A confirmation creates a new run with the original snapshot and reviewer rationale. Submission IDs prevent duplicate writes.

All 225 Python tests and five JavaScript tests passed. Four concurrent submissions created one review. Repeated notes and confirmations were stored once. Two linked checks counted as one confirmed finding. A rerun preserved the previous decision and note. Missing, passing, failing, stale and conflicting CSRF evidence produced the expected outcomes. Previewing a new session left its database unchanged. A failed note write rolled back confirmation. Manual graphical verification remains open.

## Module 10F

History, offline replay, comparisons and Markdown and JSON previews and exports are available. All 228 Python tests and six JavaScript tests passed. The first visit replayed after the second, after a live mapping change and after removal of the local suite output. Both report formats matched the first visit fixtures. A changed rule preserved the original review and notes. Tests covered failed playbooks, special characters, cross-project rejection, stale previews, explicit replacement and rollback after a failed second write.

A temporary copy of the release project reproduced both visits. All four exports matched the original files byte-for-byte. The first visit retained two review items and the second had zero. Both had zero confirmed findings. The database remained unchanged. Manual graphical and keyboard checks remain open.

## Dashboard release exercise

The graphical workflow and two-visit report checks passed. See RELEASE_NOTES.md for the recorded keyboard checks, mobile layout fix and remaining accessibility and offline checks.

## 14A - Offline review matrix (26 December 2026)

Added matrix, --open and --json. All 229 Python tests passed with the existing .test-deps directory on PYTHONPATH. The local first visit reduced four displayed checks to two UNKNOWN checks. The second had no open checks. Tests covered cross-project and session rejection, historical stability, failed playbooks and FALSE results. No UI changes. Review time and duplicate entry savings remain unmeasured.

## Module 11 — Settings trace and version reuse

The first fixture required two entries of 2.0 for Settings. The shortened document command requires one entry across mapping and documentation. The source pair remains explicit. Verified both imported GET records, missing initial mapping, rejection of early and cross-session documentation, explicit version on the second visit, and unchanged archived reports. All 229 Python tests passed using .test-deps in 25.33 seconds. This is suite runtime. Human review time remains unmeasured.

## Modules 12 through 18

Implemented the library, publication, evidence requirements in the matrix, manual checkpoints, verdicts and a persistent queue. The two-project fixture reused csrf-control v1 with csrf v2. Alpha had documentation and Beta did not. Both archives replayed after retirement. Tested revised knowledge with a separate playbook ID because the existing CSRF validator requires version 2. Tested all six verdicts, repeated pause requests, resume, reviewer mismatch, source mismatch and both export formats.

237 Python tests and six JavaScript tests passed. Module 18 remains open for the clean release exercise and manual checks listed in DEVELOPMENT_PLAN.md.

## Clean release verification | 26 December 2026

A fresh Windows virtual environment and a clean copy of tracked sources passed 247 Python tests and six JavaScript tests. The separate-process exercise covered two projects, two Alpha visits, publication changes, a rejected wrong-build result, duplicate submissions, cancellation, replay and both exports. The second visit returned TRUE for both Settings checks. The first visit repeated byte for byte. The release test took 19.27 seconds. See RELEASE_NOTES.md for browser results and manual checks still due.

## Archived evidence in the matrix

Reviewed the import and CSRF rules against Modules 11, 14 and 15. Added source and origin labels to text and JSON matrices. The local Settings example distinguishes a manual attestation from a simulated pass. All 247 Python tests passed in 58.82 seconds. Header and cookie observations remain unavailable.

## Bundled CSRF lab

The csrf-lab command grouped fixture items 1 and 3 under Settings and item 2 under Redirect. Both routes returned UNKNOWN for both checks. The separate synthetic form returned FALSE and TRUE with approval disabled and enabled. All 249 Python tests passed in 44.45 seconds.

## Lab cookie and token observations

253 Python tests passed in 43.97 seconds. The fixed GET capture showed a Settings response token and unknown enforcement. The protected toy form passed. The unprotected and ignored-token forms both accepted unauthorized state changes. CLI output omitted fixture values.

## CSRF lab v2

All 256 Python tests passed in 38.94 seconds. Only the unprotected and ignored-token toy forms allowed unexpected changes. The fixed Burp GETs remain inconclusive.

## Loopback theme exercise

Chromium via Burp Community recorded 11 local exchanges. The exported lab diagnostics reproduced all 70 checks across five routes. Changing one protected receipt in a temporary copy changed only its CSRF-002 result. The unprotected and ignored models failed their internal checks. 258 Python tests passed. Browser submissions were same-origin. XML and JSON remain outside Git.

## Capture-only browser run

Burp items 12 through 22 contained the landing page and five GET/POST pairs. Each POST returned only the dark theme. All five CSRF-002 results were UNKNOWN. The local capture test requires the gitignored XML export.

## Theme capture review

12 focused theme and CSRF tests passed. Replaying the original theme-baseline-20261227-085721 server-recording.xml flagged unprotected and context for review. All 70 prior marker results matched comparison.json, including five UNKNOWN enforcement results. The replay used no simulated diagnostics.

## Lab control coverage

Base bb40c1c plus working tree. All 262 Python tests passed in 35.00 s. A direct HTTP client sent five normal GET/POST pairs through Burp to the lab. All ten returned 200. The client recorded the XML locally. All five used the shared Origin gate. Protected and header compared tokens, context used its context check, ignored and unprotected used neither additional check. The earlier browser XML replay was unchanged and produced UNKNOWN audit coverage with the new audit. A browser export with the new ID has not been tested.

## Audited theme review

Chromium through Burp completed five normal saves with auditing enabled. The server recorded ten HTTP exchanges, all HTTP 200. All five POST IDs matched. The audited review flagged ignored and unprotected. The old browser XML with the new audit returned UNKNOWN for every review. 15 focused tests passed, including policy swaps. The XML came from the lab server recorder.

## Theme XML review v2

17 focused tests passed. Replayed the five recorded browser pairs and tested copies of the local Burp export with empty JSON GET bodies in plain and base64 formats. The review flagged unprotected and context in all cases. CSRF-002 was UNKNOWN for all five.

## Browser export without form declarations

17 focused tests passed. Chromium through Burp returned dark on all five saves. The original ten-item Burp export had no location declaration or audit IDs. The XML hash matched before and after replay. Unprotected and context matched the review rule. All five enforcement results were UNKNOWN.

## XML review explanations

17 focused tests passed. The CLI replay of theme-browser-092337.xml matched the explained matrix. The XML hash and all previous marker values matched before and after replay. Unprotected and context were flagged. All five enforcement results were UNKNOWN.

## Matching HTTP evidence

18 focused tests passed. The unchanged browser export matched protected with ignored and unprotected with context. Header had no match. Adding a header to a temporary copy broke the first match without changing the review flag.

## Grouped theme review

The grouped CLI replay of theme-browser-092337.xml produced three groups. The shortlist contained unprotected and context together. The XML hash matched before and after. All 18 focused tests passed.

## Manual review checklists

19 focused tests passed. Replayed theme-browser-092337.xml with --grouped and no audit. All three groups received checklists. The XML hash and existing decisions matched. A temporary copy with neutral route names and no policy metadata produced equivalent results.

## XML route discovery

Both Burp XML exports replayed without audit or path lists. All nine routes retained their flags, groups and checklist text. Only palette ordering changed. Both XML hashes matched. 22 focused tests passed.

## Mixed lab captures

24 focused tests passed. The 14-item Burp export replayed without audit or XML edits. Two identical repeat POSTs produced one review per route. The landing page and unrelated About GET were excluded. The shortlist contained unprotected and context.

## Phase 1 evidence handling

273 tests passed in 38.37 seconds. Fresh Burp export theme-phase1-125244.xml included 15 browser exchanges. Items 5 and 14 differed in request headers and body. Items 9 and 15 had HTTP 200 and 400. Item 12 repeated 11. Items 1 and 13 were skipped. Context matched the capture rule. Protected and ignored grouped together. The original digest matched after replay. Replaying this file and the palette capture together yielded separate reports.

## Phase 2 theme replay

279 tests passed in 36.03 seconds. The grouped CLI replayed theme-phase1-125244.xml without audit. SHA-256 before and after was 6c197f79532fc4934ae3fabd0cf8b5112dbd7f63eb5cfa2acc51a77695d5b601. The local report theme-phase2-125244.json groups 5, 11 and 12 together. Items 3, 7, 9 and 14 did not match. Only 15 was unknown. Items 1 and 13 were skipped. Added tests for POST order, failed GETs, recovery and profile drift. Second-demo profile reuse remains open.

## Phase 2 complete

Fresh Studio browser run through Burp at 14:04:11. The unedited eight-item studio-140411.xml SHA-256 was 07d3bb7a2591cf6dd638541f6cabdbca9ffbc2b5fc61c12874a1a4ccffc55db2 before and after replay. The local studio-140411.json report groups POSTs 4 and 8. POSTs 2 and 6 carried tokens. The archived theme profile and Studio profile matched. All 280 Python tests passed in 47.91 seconds including test_studio_profile_reuse. That test skips when private exports are absent. Stopped the temporary Studio server.

## Phase 3 lab release verification

284 Python tests passed in 39.36 seconds on rerun. The initial run exposed a numeric JSON key mismatch for unresolved submissions, now fixed, and a dashboard connection failure that did not recur. Both original XML hashes matched Phase 2. The local phase3-replay.json reproduced both archived reports without audit. Bundle SHA-256 89ffc969efe16fd589d7129e41c6320b3bd62deaed30fba71e0a0e07b27512b2. Publication tests used temporary databases only.

## Phase 4 local evidence matrix

286 Python tests passed in 36.87 seconds. Both audit-free XML replays matched their archived grouped reports. The command without the matrix option reproduced phase3-replay.json. The private phase4-matrix.md and phase4-matrix.json reports contain eight Theme rows and four Studio rows. Five matched, six fell outside the rule and one remained unknown. Private capture tests skip when the original files are unavailable.

## Phase 5 offline lab execution

289 Python tests passed in 37.76 seconds. Both original digests matched and all twelve audit-free Phase 5 rows matched phase4-matrix.json after excluding checkpoint fields. The private phase5-preview.json contains five matches, six non-matches and one unknown. Separate CLI processes exercised pause, duplicate retry, resume, cancellation and reopening on both exports using temporary databases. Attachment validation used test fixtures only. No real journals or reviewer decisions were created.

## Phase 6 lab reports

300 Python tests passed in 42.57 seconds. The private phase6-report.md and phase6-report.json replayed both original exports without audit. All 12 rows matched phase5-preview.json. Five matched across four routes, six fell outside the rule and one was unknown. Separate CLI runs compared both formats against earlier snapshots using temporary journals. The delivered reports contain zero reviewer verdicts. No dashboard integration was exercised.

## Phase 7 queue

304 Python tests passed in 42.11 seconds. Both original Burp exports were read without audit. The private phase7-queue.json matched the 12 Phase 6 assessments and the previous JSON report reproduced exactly. Separate CLI processes tested both exports with temporary journals, repeated pause IDs, resume, project mismatch rejection and closure. Journal bytes stayed unchanged after closure. Fixture tests covered attached evidence, fresh journals and exhausted queues. No existing review was modified.

## Phase 8 offline Burp CLI

308 Python tests passed in 44.25 seconds. Created and verified release-check-20261226/dashboard/phase8-import from both original XML exports without audit. The grouped reports matched the archived JSON, queue.json matched Phase 7 and the report reproduced the Phase 6 sessions and summary. The optional comparison field was omitted since this was a new import. Tested duplicate bytes, same filenames, malformed batches, out-of-scope input, missing outputs, offline operation and retry without overwriting modified files.

## Phase 9 optional drafting

317 Python tests passed in 44.37 seconds and 6 JavaScript tests passed. Verified both original XML files without audit against phase8-import. Prepared a count-only brief and accepted an assistant-selected response using the offline JSON exchange. Generated phase9-draft.md for human review. All six Phase 8 files remained byte-identical. No external model endpoint was used. The archived queue and 12 decisions were unchanged. Tests cover disabled networking, explicit opt-in, mismatched briefs, unsupported wording, modified reports and existing output protection.
