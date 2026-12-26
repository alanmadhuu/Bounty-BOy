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
