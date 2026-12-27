# Lab playbooks and evidence

## What to capture

Use one normal run. Keep each demo GET and its JSON response, the normal POST and its response, including the X-Lab-Request-ID response header. Preserve both bodies and all headers in the local base64 Burp export. The paired audit file records the checks the server actually used in the POST decision. No extra HTTP request is required.

1. From the repository root create an ignored directory with `New-Item -ItemType Directory -Force captures`.
2. Start `python -m bountyboy.theme_lab --audit captures/run01.jsonl`. Use a fresh filename for every run. Existing files are never overwritten.
3. With the browser using Burp, open http://127.0.0.1:39182/ and select Run theme checks once. Export the ten theme messages as `captures/run01.xml` with base64 enabled. Exclude preflights, unrelated retries and duplicate submissions. Stop the server.
4. Run `python -m bountyboy.theme_lab --xml captures/run01.xml --audit captures/run01.jsonl`. Omit --audit for the original capture-only matrix.

For XML-only review, the reader discovers paths in capture order at http://127.0.0.1:39182. Use plain or base64 Burp messages. The reader evaluates complete, consistent GET and POST pairs. The reader skips the landing page and other origins. The audit mode uses the original five routes. Run `python -m bountyboy.theme_lab --xml captures/run01.xml`. The GET body may be empty or a JSON object. The rule uses the demo cookie exchange, a POST containing only the theme field, absence of the demo token in the GET and header, and the dark theme response. It does not require a location declaration. These rules apply only to the fixed theme exercise.

## Interpret the columns

* With --audit, REVIEW-CANDIDATE uses the matched event. It flags a save when the shared Origin gate ran and neither the token comparison nor the route-level context decision ran. A missing match returns UNKNOWN.
* CAPTURE-CANDIDATE preserves the original token-free form observation in audited output. Without --audit this observation appears as REVIEW-CANDIDATE for compatibility.
* AUDIT-ORIGIN, AUDIT-TOKEN and AUDIT-CONTEXT report use of the shared gate, token comparison and route-level context decision respectively. TRUE means executed. FALSE means a complete matching event recorded no use. UNKNOWN means no matching record. Context headers can be present even when the handler does not use them in the decision.
* CSRF-002 stays UNKNOWN on these ordinary saves. This disposable model returns a theme value without persisting an account change. A recorded comparison does not establish token quality or rejection behavior.

The audit covers handled theme submissions only. It emits no events for preflight or early HTTP errors. Without a complete event, never infer that a control was skipped. The ID links records but does not authenticate them. Keep the capture and audit private and use only same-run files from the local lab.

## Author another defensive lab playbook

Use [theme-audit.yaml](playbooks/csrf/theme-audit.yaml) as a working template. Each lab owns the vocabulary and capture adapter. The shared [audit reader](bountyboy/lab_audit.py) handles the join. No automatic discovery or execution of user code is needed.

1. Define one question per rule about a check the owned application performs. Document the precise execution point and any early exits. Keep server observations distinct from browser markers and reviewer decisions.
2. Give the lab a fixed route allowlist and a complete control-name set. Record only namespaced boolean observations at actual decision branches. Use record(stream, route, checks) once per completed POST and return only the opaque ID in X-Lab-Request-ID. Never record cookies, tokens or bodies in the event.
3. Create a versioned YAML file with a unique id, evidence.controls of type string_list, unique rule IDs and plain review messages. Match positive execution labels with contains. Do not put route names or verdicts in rules. Version the event contract when semantics change.
4. Load the reviewed book explicitly with load_playbook. Use load_events(path, routes, controls) once per run. Pass coverage(book, events, route, response_headers, seen) the raw POST response header lines and one shared set of consumed IDs. Keep rule IDs distinct from other books.
5. Require tests for both branches, missing records, duplicate IDs, changed routes, incomplete events, secret exclusion and unchanged capture-only replay. Exchange equivalent route policies in an isolated test to detect name-based answers. Require human review before recording a finding.

## Design references

[OWASP CSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) distinguishes backend checks from token transmission. [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) describes interaction IDs and sensitive data exclusions. [MDN CORS](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS) explains why a preflight alone cannot show that POST code ran.

## XML review explanations

The XML command includes XML-REVIEW-REASON for the capture decision and XML-LIMITS for unresolved questions. With an audit, read the reason alongside CAPTURE-CANDIDATE. Python callers can request these fields with matrix(path, explain=True).

## Matching HTTP evidence

The explained matrix lists other routes with identical GET and POST messages in XML-MATCHES. XML-MATCH-REASON explains the comparison. It accounts for request targets, corresponding cookie paths and response dates. The remaining headers and bodies must match exactly.

## Grouped theme review

Run `python -m bountyboy.theme_lab --xml captures/run01.xml --grouped` for one entry per set of matching exchanges. The shortlist contains groups matching the capture rule. Other groups retain their reasons and uncertainty. The grouped report uses XML alone.

## Manual review checklists

The grouped report includes checklist questions for every group. Use the questions for each handler individually. The theme-checklist.yaml rules depend on captured cookie and token markers. A question is a prompt for manual review.

## Mixed lab captures

The XML-only grouped report accepts identical repeated exchanges. The repeated_exchanges field lists their one-based XML positions. A standalone GET without the demo cookie is skipped. Conflicting repeats retain their original positions in the evidence index. Audited replay still requires one GET and POST per route.

## Phase 1 evidence handling

Use `python -m bountyboy.theme_lab --grouped --xml captures/a.xml --xml captures/b.xml` to replay independent sessions. For one file, supply --xml once. The CLI includes an evidence index. Keep each original XML with its report. Match the SHA-256 and use the one-based position to locate both request and response. The index omits raw headers and bodies. Check unresolved for routes with no assessable submissions. An absent marker in a complete message has a FALSE observation. Missing or unreadable messages leave the affected observation UNKNOWN. Invalid XML documents and files exceeding the size limit still fail validation.

## Phase 2 profile and replay

Use playbooks/csrf/theme-profile.json as the worked example. Record name, category, version, references, evidence requirements, expected controls and limitations. List observation and checklist IDs from the YAML books and pin their versions in books. Include regression test references. Append a history entry starting with the profile version and a space when changing the profile. The grouped CLI validates the profile and embeds it in each report. The JSON describes the lab and supplies no executable rules.

Read post_assessments in XML order. Join post and get to evidence.items by one-based position. Each submission uses the latest preceding GET on its route, even when that GET failed. Separate files never share evidence. Check unknown_posts for individual gaps. A mixed matrix row uses POST-ASSESSMENTS instead of a route verdict. A single route can appear in multiple groups. Count distinct endpoint names separately from POST positions.

## Second demo

Run `python -m bountyboy.studio_lab` with the original theme server stopped. In the local browser through Burp open http://127.0.0.1:39182/ and choose Run theme checks. Export the four Studio GET and POST pairs as XML with Base64 enabled. Replay with `python -m bountyboy.theme_lab --grouped --xml captures/studio.xml`. The demo has no audit option. Compare profile and checklist fields against the first report. The Studio handler echoes a colour without storing it. Its successful response demonstrates why persistence remains unknown in the XML report.

## Phase 3 compatibility check

Run `python -m bountyboy.theme_release --pair first.xml first.json --pair second.xml second.json` from the repository root. Each JSON must be the existing grouped CLI report for its corresponding XML. The command compares complete JSON values, writes a combined report to stdout and fails on any mismatch. It accepts no audit input. Preserve the original filenames because they are part of the evidence.

By default rule_approval is null. Add `--library PATH` to require the library's active publication of csrf-theme v3 with the exact theme-review v1 knowledge and rule content. Approval covers that rule and knowledge only. The digest also covers the observation rules, checklist and profile. Keep generated reports private.

## Phase 4 matrix

Run `python -m bountyboy.theme_release --pair first.xml first.json --pair second.xml second.json --matrix markdown` for a table or use `--matrix json` to include matrix data alongside the checked reports. Pair each XML with its own grouped CLI archive. Use the optional Phase 3 library check for rule publication verification.

Read RESPONSE-SESSION and RESPONSE-TOKEN against the paired GET response. REQUEST-SESSION, REQUEST-TOKEN, TOKEN-FIELD and TOKEN-HEADER describe the POST request. The review decision also uses the POST response and field set. If a pair was ineligible for evaluation, the matrix leaves its observations UNKNOWN. Documented refers to an action-specific requirement. Enforcement needs separate behavior evidence.

## Phase 5 checkpoint CLI

Preview both sessions with `python -m bountyboy.theme_checkpoint --pair first.xml first.json --pair second.xml second.json`. Each JSON is the original grouped report for the XML beside it. A preview starts with pending rows and reads no journal. Keep captures, journals and outputs private.

For a persistent review use one pair at a time. This PowerShell example uses placeholder project, build, role, environment and reviewer labels in that order. Use the real context when known.

```powershell
$labArgs = @('--pair','first.xml','first.json','--journal','review.db','--context','demo','v1','user','lab','reviewer')
python -m bountyboy.theme_checkpoint @labArgs --start
python -m bountyboy.theme_checkpoint @labArgs --post 5 --state paused --reason "Which build was used?" --request q1
python -m bountyboy.theme_checkpoint @labArgs
```

Use a new request ID for each change and reuse it for a retry. Resume a paused POST with pending. Skipped and cancelled are terminal. The attached state requires --result FILE. Every change requires a reason. A journal is separate from the main project database.

The local suite JSON must be at most 64 KiB with exactly project, capture (XML SHA-256), post (integer XML position) and result. Result uses the RegressionRun string fields run_id, case_id, origin (local_suite), build, environment, role, executed_at (ISO timestamp with timezone), output_ref, app_version, outcome (pass or fail) and summary. Each run and case can be attached once per POST. A digest identifies the supplied bytes. The tool cannot authenticate the producer or infer a build from XML. Attachments leave the matrix unchanged.

## Phase 6 reporting

Use `python -m bountyboy.theme_checkpoint --pair first.xml first.json --pair second.xml second.json --report markdown` for an XML-only summary. Substitute `--report json` for a machine-readable snapshot. Save stdout as UTF-8 outside Git. Use a new filename for each snapshot. Add `--compare earlier.json` to compare a Phase 5 preview or Phase 6 JSON snapshot with the same scope and evidence. The comparison checks checkpoint progression, not changes between unrelated captures.

For one journal, reuse the Phase 5 arguments and run `python -m bountyboy.theme_checkpoint @labArgs --report markdown`. Reports never submit changes. To finish a checkpoint separately, use --state completed with --post, --request, --reason, --limitations and an explicit --verdict. Choices are POTENTIALLY_VULNERABLE, INCONCLUSIVE, NO_ISSUE_OBSERVED, NOT_APPLICABLE and NOT_TESTED. Completed checkpoints are terminal. Confirmed findings require the existing verified project workflow.

Matched routes count once per capture. Repeats count separately as POSTs. A dash in the verdict column means no recorded decision. Without a journal all review states are pending.

## Phase 7 queue

Use `python -m bountyboy.theme_checkpoint --pair first.xml first.json --pair second.xml second.json --queue` for independent previews. Without a journal every POST begins pending. Use the Phase 5 arguments with one pair and an existing journal for persistent work.

```powershell
python -m bountyboy.theme_checkpoint @labArgs --queue
```

Read next_post for the most recently updated pending or attached task, falling back to the first untouched POST in XML order. This order is independent of flags. The paused_posts list retains tasks awaiting manual resumption. A paused queue has only paused work left. Finished means no outstanding tasks remain. Closed means the reviewer stopped the review and outstanding counts are preserved.

To close a journal explicitly use `--state closed --reason "Review ended" --request close1` without --post. This is terminal. Reports and queue views remain readable. For a new review choose a different journal filename with --start and the applicable verified capture pair. Old attachments and verdicts do not transfer automatically. Use --queue separately from edits and --report.

## Phase 8 offline Burp import

Use manual exports from the loopback theme labs. No server or audit file is needed. Use one --xml per capture and retain the original order when verifying.

```powershell
python -m bountyboy.theme_import --xml first.xml --xml second.xml --out exports/lab-review
python -m bountyboy.theme_import --xml first.xml --xml second.xml --out exports/lab-review --verify
```

Create the ignored exports folder first if needed and choose a new private output folder inside it. The command stages the whole batch before publishing. Duplicate capture bytes within a batch are rejected. Distinct captures with identical filenames are kept separate. Reusing an existing directory compares expected files without overwriting them. Unrelated files are ignored. A mismatch requires a separate output folder if you want a new snapshot.

Read report.md or report.json for decisions and queue.json for the unassigned preview. The manifest maps each original XML filename and SHA-256 to a capture archive. For journal operations pass the original XML and that archive as the --pair described in Phase 5. Keep the original XML privately. The importer does not copy raw XML, launch Burp or issue requests.

## Phase 9 optional drafting

The default import and reporting commands work without a provider. To prepare a brief, use the same XML order and output folder as Phase 8. Choose new filenames in a private directory.

```powershell
$draftArgs = @('--opt-in','--xml','first.xml','--xml','second.xml','--import-dir','exports/lab-review')
python -m bountyboy.theme_draft @draftArgs --save exports/brief.json
```

Review the brief before sharing anything. It contains count-based sentence options and an identifier derived from those options. An editor or model can choose one sentence per fact and arrange the summary. Save the answer as UTF-8 JSON with the original brief identifier in brief and the ordered strings in sentences. Keep remaining after matches. The CLI rejects free-form text, missing facts and extra keys.

```powershell
python -m bountyboy.theme_draft @draftArgs --response exports/answer.json --save exports/draft.md
```

Check each reference against report.json. Capture numbers follow the original import order. The local report digest distinguishes reports even when their aggregate briefs match. No approval or journal write occurs. The tool has no hosted model integration.
