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
