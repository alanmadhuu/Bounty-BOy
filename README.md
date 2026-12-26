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

## Read-only dashboard

Run the following from the project root. Replace projects with the directory containing your project folders. Open the printed launch link in a browser. Keep the link private and press Ctrl+C to stop the server.

```powershell
.\.venv\Scripts\python.exe -m bountyboy.dashboard --root projects
```

The first available project, session and most recent run load automatically. Select a coverage status to filter the playbook list. Select it again to clear the filter.

Run the delayed-response regression test with Node.js using `node --test tests/dashboard-selection.test.js`.

In Actions and decisions, choose UNKNOWN to inspect unresolved checks. Select the result to jump to its explanation. Select an import position or evidence number to inspect the archived record. The result and coverage filters operate independently.
