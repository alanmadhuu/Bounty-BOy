# Project decisions

- Use per-project SQLite storage to isolate sessions, evidence and saved runs. Verify project identity on open.
- Use validated YAML and deterministic three-state decisions. Keep coverage separate from reviewer findings.
- Preserve archived inputs for replay. New evidence belongs in a new review.
- Keep Python runtime dependencies in requirements.txt and test dependencies in requirements-dev.txt. Use Python 3.14 on Windows as the baseline.
- Test dashboard services with Python and exercise the graphical interface manually. Follow DEVELOPMENT_PLAN.md for the current testing approach.

## Module 10A

Use a loopback-only service and a per-launch token stored in the browser tab. Load saved reviews through read-only SQLite connections. Cancel pending requests on selection changes and discard late results even if cancellation fails.

## 14A - Use archived evidence first

Move the read-only part of Module 14 ahead of Module 11. Use one saved project, session and run. Within each playbook, key cells by action and rule. Prefer the saved decision when a gap repeats it. Keep rule-less gaps visible separately. Never reinterpret a missing cell as FALSE. This requires no migration, live lookups or changes to review semantics.

## Module 11 — Documentation version

Resolve an omitted documentation version inside the evidence write transaction using the selected session and source pair. Require a mapped capture. Store the resolved version with the evidence so replay retains the original value. Explicit versions support historical documentation. Keep source selection manual because an action may cover several captures.
