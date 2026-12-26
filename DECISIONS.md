# Project decisions

- Use per-project SQLite storage to isolate sessions, evidence and saved runs. Verify project identity on open.
- Use validated YAML and deterministic three-state decisions. Keep coverage separate from reviewer findings.
- Preserve archived inputs for replay. New evidence belongs in a new review.
- Keep Python runtime dependencies in requirements.txt and test dependencies in requirements-dev.txt. Use Python 3.14 on Windows as the baseline.
- Test dashboard services with Python and exercise the graphical interface manually. Follow DEVELOPMENT_PLAN.md for the current testing approach.
