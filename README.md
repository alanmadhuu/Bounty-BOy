# BountyBoy

BountyBoy reviews sanitized evidence from manual visits offline. Each project has its own SQLite database. The CSRF playbook evaluates recorded controls and local regression results. A reviewer confirms findings.

## Windows setup

Run these PowerShell commands from the repository root with Python 3.14.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m bountyboy --help
.\.venv\Scripts\python.exe -m bountyboy create demo http://127.0.0.1:39078
```

Choose a fresh project name for each creation. For CLI use alone install requirements.txt. Use a separate project root for each assessment. Keep private captures outside the repository.

See [workflow and roadmap](DEVELOPMENT_PLAN.md), [dashboard milestones](DASHBOARD_PLAN.md), [release checks](RELEASE_NOTES.md) and [progress](PROGRESS.md).

## What the Burp import saves

The local tests/burp-demo.xml fixture uses the route mapping /settings=settings. In project alpha, session first, the two Settings records have these values.

| Import | Position | Origin | Method | Route | Status |
|---|---|---|---|---|---|
| 1 | 1 | http://127.0.0.1:39078 | GET | settings | 200 |
| 1 | 3 | http://127.0.0.1:39078 | GET | settings | 200 |

The import stores the session reference, file digest and diagnostic counts separately. Status can be absent. The importer discards raw requests, responses, headers, cookies, query values and bodies. The session records the supplied role and start time. The inventory timestamp marks snapshot creation. Individual Burp request times are unavailable.

The action ID and application version start unset. Mapping both references to action 1 supplies version 2.0. The build and environment come from context. Use one mapped source for documentation and the same source for the required case.

```powershell
python -m bountyboy map alpha first 1 --source 1/1 --source 1/3 --version 2.0
python -m bountyboy cases alpha first 1/1 settings-form
python -m bountyboy document alpha first 1/1 spec "Session-bound protection"
```

Omitting the version uses the selected source's mapping in this session. To record documentation for another version, insert the version before spec. The source reference still identifies which capture owns the evidence. Review and matrix use the saved evidence.

## Review a saved run from the CLI

Use the project and session that own the run. Replace alpha, first and RUN_ID with your saved identifiers.

```powershell
.\.venv\Scripts\python.exe -m bountyboy history alpha first
.\.venv\Scripts\python.exe -m bountyboy matrix alpha first RUN_ID
.\.venv\Scripts\python.exe -m bountyboy matrix alpha first RUN_ID --open
.\.venv\Scripts\python.exe -m bountyboy matrix alpha first RUN_ID --open --json
```

Each table groups archived checks by manual action and playbook. TRUE means the recorded condition held. FALSE means it did not. UNKNOWN means the evidence was insufficient. A dash means no cell is displayed for that rule. The open filter hides TRUE checks and empty rows while retaining skips, errors and general gaps. It filters rule outcomes independently of reviewer notes and finding dispositions. JSON includes source pairs and evidence IDs.

In the first local example, Settings has two TRUE checks. Redirect has two UNKNOWN checks because documentation and a local test result are missing. Neither is a confirmed finding. A new review is required to reflect new evidence.

## Dashboard

Run the following from the project root. Replace projects with the directory containing your project folders. Open the printed launch link in a browser. Keep the link private and press Ctrl+C to stop the server.

```powershell
.\.venv\Scripts\python.exe -m bountyboy.dashboard --root projects
```

The first available project, session and most recent run load automatically. Select a coverage status to filter the playbook list. Select it again to clear the filter.

Run the dashboard JavaScript tests with Node.js using `node --test tests/dashboard-archive.test.js tests/dashboard-reviews.test.js tests/dashboard-mapping.test.js tests/dashboard-import.test.js tests/dashboard-selection.test.js`.

In Actions and decisions, choose UNKNOWN to inspect unresolved checks. Select the result to jump to its explanation. Select an import position or evidence number to inspect the archived record. The result and coverage filters operate independently.

### Create a session and preview an import

Use New project to enter an ID and one authorized origin per line. Select the project and use New session to record the role, visited actions and skipped steps. Use Import Burp XML to select the local file and enter route labels such as /settings=settings. Review the accepted, excluded and unreadable rows. Approve labels and save within five minutes, or cancel to discard the preview. Switching projects or sessions clears the preview. If scope changes, preview again.

The dashboard writes projects, sessions and approved imports. Saved reviews remain read-only.

### Map actions and attach local evidence

Open Live session. Select a visited action, its capture sources, applicability and application version. Confirm grouping when adding a second source. Possible overlaps are suggestions. A missing capture stays visible until a source is linked.

Set the session build and environment. Choose a mapped source, add required case IDs and attach documentation for the mapped version. Select a matching local suite output by its filename stem. The dashboard checks the project, session, capture, role, build, environment and version before attaching it. For conflicting results, select the evidence to supersede and the replacement, then enter the reviewer and rationale.

### Run a review and record decisions

Open Run a review. Preview the live session or the selected saved snapshot. Check the scope and playbook versions, then select the playbooks and save. If the inputs change, preview again.

Use Reviewer decisions to add a note to the selected run. To confirm a finding, select the checks, enter the finding ID, reviewer and rationale, and explicitly confirm the impact. Confirmation creates a new review on the same snapshot. Reruns preserve earlier reviews and require a new confirmation.

### History, comparison and reports

Select a saved run and open History, comparison and reports. Replay checks the archived inputs and decisions offline. Compare with another run in the same session to see rule and decision changes. Different sessions appear side by side with their own action labels and references.

Enter a report name, select a format and preview the reports. Export writes into the selected project's reports directory. Existing filenames require explicit replacement approval. Preview again if the review or target files change.
