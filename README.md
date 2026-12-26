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
