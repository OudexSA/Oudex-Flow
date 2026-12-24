# Contributing to Oudex Flow

Every kind of help counts: a bug report, a better translation, a test, a feature.

## Start in five minutes

```powershell
git clone https://github.com/OudexSA/Oudex-Flow.git
cd Oudex-Flow
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python tools/make_demo_database.py C:\oudex_flow_demo en
$env:OUDEX_FLOW_DATA = 'C:\oudex_flow_demo'
python OudexFlow.py
```

The program opens on invented articles. Your own data are never touched.

## Before a pull request

1. Read the part of [PROJECT_MAP.md](../PROJECT_MAP.md) about what you change: it explains the business rules.
2. Run the tests: `python -m unittest discover -s tests`. Add one that fails without your change.
3. Run `ruff check .`
4. Give every new text in the three languages, in `oudex_dossierflow/i18n.py`. If you do not speak one of them, say so in the pull request and someone will help.
5. When a window changes, print the guides again: `python tools/make_user_guides.py`.

Never put real data in an issue or a pull request.
