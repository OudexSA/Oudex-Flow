# AGENTS.md

Read [PROJECT_MAP.md](./PROJECT_MAP.md) first: it says where things are and which business rules must hold. Then open only the files that the task needs.

- Entry point: `OudexFlow.py`. Windows: `oudex_dossierflow/ui.py`. Data and rules: `oudex_dossierflow/database.py`.
- Keep the business logic unless the task changes it. Prefer targeted edits.
- After a change: `python -m unittest discover -s tests` and `ruff check .`
- Update `PROJECT_MAP.md` when a rule or the structure changes, `README.md` when the public behaviour changes, `docs/guide/` (three languages) when a window changes, and `CHANGELOG.md` for everything that a user can notice.
- This repository is public. Real addresses, tokens and data stay in files that `.gitignore` leaves out (`*.private.*`, databases, `/Archives/`, `/Documents/`); `tests/test_release.py` checks it.
