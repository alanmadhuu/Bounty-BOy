# BountyBoy release check · 26 December 2026

The offline review workflow passed with live loopback traffic captured by Burp Suite Community Edition 2026.11.1. All 194 automated tests passed. The navigation was interactive through a text client. Graphical browser navigation remains unverified.

## Test setup

- Local demo fixture `SettingsDemo` from `tests/test_csrf.py`, version 2.0, build `build-2`, role `member`. Settings and Profile used the same form handler. The local regression test checked the response and saved state.
- Burp Proxy HTTP history, Save items with Base64 request and response encoding. Two fresh exports captured only the selected demo rows. Each contained two HTTP 200 responses.
- CSRF playbook v2, engine 1.0, SQLite schema 8. The local review process rejected socket operations using a Python audit hook. The host network stayed connected.
- The project root was `release-check-20261226/live`. Raw demo exports stayed outside project storage. The release directory is excluded from Git.

## Expected and observed outcomes

| Check | Expected | Observed |
|---|---|---|
| First visit | Settings and Profile visited, Billing skipped | Two captured actions and one skipped step |
| Repeat import | One import and two records | Both attempts returned import 1. No duplicates |
| Project isolation | Project B remains empty | Zero sessions, evidence files or reports |
| First review | Partial coverage, zero confirmed findings | One partially evaluated playbook, two review items, zero confirmed findings |
| Offline repeat | Same decisions and evidence | Both runs returned two TRUE and two UNKNOWN decisions with identical references |
| Second visit | Add Profile evidence and compare | One fully evaluated playbook, four TRUE decisions, zero review items and zero confirmed findings |
| Original replay | Preserve first decisions | Matched the original JSON report after the second visit |
| Reports | Markdown and JSON agree | Both visits matched on status counts, skipped actions, rule results, source positions and evidence IDs |
| Data checks | Omit raw traffic and unrelated project records | No demo token, query values, request headers, HTML bodies or unrelated origins in project files. SQLite integrity and foreign-key checks passed |

## Run references

| Run | ID | Reports |
|---|---|---|
| First visit | `d88c094b3b144f96824ec9e15aac6e5b` | [Markdown](release-check-20261226/live/a/reports/first.md) · [JSON](release-check-20261226/live/a/reports/first.json) |
| Offline repeat | `234b4005862d48ba91314b6d650337c1` | Saved in project A |
| Second visit | `b2949b03556248b2a7c6d9e2508956da` | [Markdown](release-check-20261226/live/a/reports/second.md) · [JSON](release-check-20261226/live/a/reports/second.json) |

## Deviations and recovery

The computer-use tools could see the Burp Chromium window but could not attach to it. The in-app browser timed out. The initial sandboxed listener was unreachable from Burp. A new loopback listener allowed the text client to follow one link at a time through Burp. The failed attempt was excluded from both exports. The two temporary demo servers were stopped after verification.

The results cover the local demo and the tested workflow. A graphical click-through remains outstanding if required for release sign-off.

## Dashboard release exercise · 26 December 2026

Tested the dashboard at 5a777e8 and the responsive CSS adjustment in this release. Windows, Python 3.14.5, Burp Suite Community 2026.11.1, CSRF v2, engine 1.0, local SettingsDemo v2.0, build-2, member role. The local browser and Burp capture steps used separate clients. The in-app browser reached Settings with Tab and Enter and Profile by clicking the link. A loopback HTTP client sent the two visits through Burp Proxy. Burp HTTP history showed four HTTP 200 responses. Save items produced two Base64 XML exports outside project storage.

The dashboard created projects A and B and recorded Settings and Profile with Billing skipped. The first XML was previewed and saved twice. Both submissions returned import 1 with two accepted captures and zero exclusions or unreadable records. Project B stayed empty. The local suite generated its sanitized results using the SettingsDemo fixture. The dashboard attached documentation and a passing result to Settings on the first visit and to both actions on the second.

| Check | Expected | Observed |
|---|---|---|
| First visit | Partial, two review items, no findings | Partial, two items, zero findings. Settings TRUE with evidence 1 and 2. Both Profile checks UNKNOWN at 1/2. |
| Repeat | Same decisions | Both first-visit runs had identical playbook results. |
| Second visit | Full coverage, no review items | All four checks TRUE, zero review items and zero findings. |
| Comparison and replay | Separate visits and original first results | Side-by-side comparison displayed both visits. The original first run replayed after the second. |
| Exports | Both formats match each selected archive | All four files matched the archive renderings byte-for-byte. CLI replay agreed on coverage and counts. |
| Privacy and integrity | No planted values or cross-project data | Project files passed the marker scan. SQLite integrity and foreign-key checks passed. B had no sessions, evidence or reports. |

The offline verification process rejected socket operations with a Python audit hook. The dashboard used loopback with the host network still connected. Both temporary servers were stopped. The 20,000-record service preview took 0.796 seconds. A separate traced run peaked at 14.14 MiB of Python allocations across the client and service. Browser responsiveness at that volume remains unmeasured.

### Graphical and keyboard checks

The in-app browser walkthrough covered project and session creation, import, mapping, evidence, review, comparison, replay and export. Tab and Enter opened project and review controls, submitted a repeat review, toggled a coverage filter and exported reports. The Profile source link moved focus to capture 1/2. The first launch required a reload after fragment navigation. A second review preview needed a retry using the visible button.

Screenshots inspected in the chat showed the first review at 1024 pixels, side-by-side comparison at 1440 pixels and the coverage filter at 390 pixels. The mobile table split headings mid-word. The CSS adjustment fixed the headings and kept horizontal scrolling inside the action table. The viewport was restored. Screenshots were inspected in the chat and were not saved as standalone files.

All 228 Python tests and six JavaScript tests passed after the CSS change. The workflow passed. A full keyboard-only walkthrough, dedicated screen reader, actual 200% browser zoom and network isolation for the entire browser session remain pending. The half-width viewport check covered reflow only.

### Dashboard run references

- First visit a45efb73c4134365968f758af9f73e81 · [Markdown](release-check-20261226/dashboard/live/a/reports/first.md) · [JSON](release-check-20261226/dashboard/live/a/reports/first.json)
- Repeat a5a47e604781426b944365e630e1503e
- Second visit 624043fd302a485fbb75739536ae1c13 · [Markdown](release-check-20261226/dashboard/live/a/reports/second.md) · [JSON](release-check-20261226/dashboard/live/a/reports/second.json)

## Offline library and review tasks

The automated exercise used tests/burp-demo.xml, playbooks/csrf/knowledge.yaml and playbooks/csrf/setup.yaml. The shared publication produced TRUE for documented Settings in Alpha and UNKNOWN in Beta. The fixture paused and resumed a review and exported its verdict in Markdown and JSON. Replay passed after retirement.

Run python -m pytest -q with .test-deps on PYTHONPATH and node --test tests/dashboard-*.test.js. The existing Windows environment passed 237 Python tests in 18.35 seconds and six JavaScript tests. The clean setup, manual browser checks and end-to-end timing remain pending.

## Module 18 clean release exercise | 26 December 2026

Created a new Python 3.14.5 virtual environment and installed requirements-dev.txt with pytest 9.2.0 and PyYAML 6.0.5. pip check passed. Exported staged sources into a fresh directory with git checkout-index. Ran python -m pytest -q --tb=short --durations=1 and node --test tests/dashboard-*.test.js. All 247 Python tests passed in 41.68 seconds. All six JavaScript tests passed. The session used the offline engine with no AI provider.

The separate-process test in tests/test_release.py took 19.27 seconds. This includes process startup, fixture setup and assertions. It measures the automated exercise. The input was tests/burp-demo.xml with csrf-control v1 and csrf v2, then knowledge v2 and csrf v3.

| Check | Observed result |
|---|---|
| Two projects and two Alpha visits | Alpha documentation stayed private. Beta lacked the document. Alpha's second visit returned TRUE for both Settings rules. |
| Publication and citations | Invalid file, heading and traversal references were rejected. A revised publication used the same CSRF ID. Archived runs replayed after retirement. |
| Checkpoints and scope | A duplicate pause produced one event. Resume and cancellation survived process restarts. Wrong project, account, request reuse and reopening a cancelled task were rejected. |
| Evidence intake | Wrong build rejected. Retrying the correct result added one record. Synthetic, demo and unverified evidence could not confirm a finding. |
| Reports and replay | The dashboard, Markdown and JSON agreed on reviewer, reason, limitations, verdict and evidence. Both first-visit exports matched repeated exports byte for byte. Fixture secrets were absent. |
| Migration and rollback | Existing migration tests for versions 3, 4 and 6 passed. Transaction rollback and report replacement tests passed. |

Playwright 1.66.1 with Chromium Headless Shell 161 displayed the saved verdict and cancelled checkpoint. No external requests or page errors were observed during this walkthrough. The document fit 1280, 640 and 320 pixel widths and a 200% CSS zoom check. The accessibility tree named the project, session and saved run selectors. A 45-Tab sample reached selectors, summaries and buttons. No visible unnamed controls were detected by the sampled check.

Manual checks still due include a complete keyboard-only workflow, screen reader use, actual browser zoom and dashboard responsiveness at 20,000 records. Human review time remains unmeasured.
