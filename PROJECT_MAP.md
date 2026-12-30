# Oudex Flow Project Map

This file is a fast orientation map for AI coding assistants and developers.
Read this before scanning the full codebase.

## 0. Collaboration Rule

Before code changes:

1. Read this file first.
2. Identify the exact module concerned.
3. Open only the relevant files.
4. Avoid assumptions from old context alone.

After completed changes:

1. Update this file if architecture, business logic, workflow, or important file ownership changed.
2. Keep notes concise, practical, and factual.

## 1. Product Summary

Oudex Flow is a PySide6 desktop app for tracking technical dossiers/articles, submissions, decisions, orders, shipments, containers, and exported follow-up lists.

Current visible product name:

- `Oudex Flow`

The app starts maximized/full screen from the main window and stores the active database in the user data folder through `get_db_path()`.

## 2. Entry Points

- Main launcher: `OudexFlow.py`
- Package launcher: `oudex_dossierflow/ui.py`, function `run()`
- App constants/version: `oudex_dossierflow/constants.py`
- Database path utilities: `oudex_dossierflow/utils.py`
- Installer script: `OudexDossierFlow.iss`
- Build script: `build_installer.ps1`
- Windows icon: `OudexDossierFlow.ico`, made from `assets/panda.png`

Important:

- Keep `DB_FILENAME = "Oudex_DossierFlow.db"` to preserve existing user data.
- The visible installer filename is `Oudex Flow Setup.exe`; the internal app version is still used for update comparison.
- `APP_VERSION` in `constants.py` is the local version compared against the Drive manifest.
- If an installer is replaced on Drive but the manifest keeps the same `oudex_flow.app.version`, installed clients will not see it as an update.

## 3. Main Runtime Files

- UI shell, dialogs, tables, startup update check:
  - `oudex_dossierflow/ui.py`
- SQLite schema, migrations, dashboard rows, shipment/container logic:
  - `oudex_dossierflow/database.py`
- Shared constants, tabs, status colors, stylesheet:
  - `oudex_dossierflow/constants.py`
- Translations:
  - `oudex_dossierflow/i18n.py`
- Excel/Word exports:
  - `oudex_dossierflow/exporters.py`
  - Default export filenames are generated in `oudex_dossierflow/utils.py` through `clean_oudex_filename()`.
- Drive update service:
  - `oudex_dossierflow/drive_update.py`
- Device telemetry service:
  - `oudex_dossierflow/telemetry.py`
- Tests:
  - `tests/test_resubmission.py`

## 4. Dashboard and Tabs

Tab definitions live in `constants.py` as `TAB_DEFINITIONS`.

Current important rule:

- Every operational fiche tab must include `code_ref` / `Code article` as the first column, not only `Tous les articles`.
- `EditDialog` must display and allow editing `Code article` for both reference rows and fiche rows.
- `EditDialog` corrects everything that was typed, without a line in the history; `StatusDialog` records a real step. Rules are in `update_fiche_details()`: only what changed is checked (codes such as `N/A` exist twice), a decision cannot change after a newer submission, nor leave the approval when there are containers.
- A click on a column of `NOTE_COLUMNS` opens `NoteDialog` with the whole text.
- A fiche inherits its article code from the linked `ref` row; editing it from a fiche updates that linked reference instead of storing a conflicting duplicate value on the fiche.
- Article codes are unique case-insensitively. Repository methods must reject duplicates before saving.
- The Modify dialog for a fiche edits the complete workflow metadata: sent date, dispatch bordereau, response date, response bordereau, and order confirmation/date when the fiche is at stage 3.
- Clearing order confirmation keeps the approved fiche at stage 3, clears only `date_commande`, and moves it from `ordered` to `not_ordered`.
- `ref_bordereau_retour` is added to legacy databases automatically and stores the response bordereau number.

Data rows are built in `DossierFlowRepository.get_dashboard_snapshot()` in `database.py`.

Relevant tabs:

- `all_articles`
- `submitted`
- `not_submitted`
- `in_progress`
- `rejected` (not once the article was sent again: `LAST_SUBMISSION` in `database.py`, also used by the exports)
- `reservations` (approved B, `motif` holds the reservations, until `fiches.date_levee` is filled; at any stage)
- `not_ordered`
- `ordered`
- `shipped`
- `in_transit`
- `delivered`

The six statistic cards are clickable. Each card opens its matching detail tab; transit and delivered items have dedicated tabs derived from stage-4 delivery state.

Answers: `settings.answer_days` in the database (30 by default, 0 for none) gives the limit for `in_progress`; it travels with the database of the project.

Sorting:

- Article/reference display is sorted with natural article-code ordering where applicable.

## 5. Rejected Dossier Resubmission

Rejected dossiers must keep history.

Business rule:

- Right-click treatment/resubmission on a rejected fiche creates a new fiche version with a new revision/date/bordereau.
- The old rejected fiche remains in history and must not be deleted to allow reuse of the same article.

Relevant file:

- `oudex_dossierflow/database.py`, method `resubmit_rejected_fiche()`

Tests:

- `RejectedResubmissionTests` in `tests/test_resubmission.py`

## 6. Shipments and Containers

Container tracking is handled through `LogisticsDialog` in `ui.py` and `shipments` table logic in `database.py`.

Current important rule:

- Opening a shipment that already has containers starts in add mode.
- Saving a new container inserts a new row.
- Updating an existing selected container is intentionally separate.
- Do not reintroduce behavior where editing a selected container silently replaces it when the user expects a new row.

Legacy repair:

- `database.py` includes repair logic for old broken foreign keys pointing to `fiches_unique_old`.
- Keep this repair because old user databases can still contain that broken schema.

Tests:

- `LogisticsDialogTests` in `tests/test_resubmission.py`

## 7. Updates

Code: `oudex_dossierflow/drive_update.py`, and `DriveDatabaseUpdateDialog` in `ui.py`.

Two sources, the newest program wins:

- Numbers: after 4.5.2 came 1.0.0. `is_newer_version` puts 4.0 to 4.5 before everything else. Programs 4.x cannot know that: `release.yml` also puts each new installer in the release `v4.5.3` (`BRIDGE_VERSION`), which stays the "latest" of GitHub, and the shared manifest gives that number too. Never use 4.0 to 4.5 again.
- The releases of `github_repository` (`manifest.json`): tag `v<version>`, installer `Oudex_Flow_Setup_<version>.exe`. The SHA-256 given by GitHub is required.
- The manifest at `update_manifest_url`, only in the internal edition (`manifest.private.json`, never published). It may be shared with Oudex.

Rules of a shared manifest:

- The top-level `app`, `data` and `data_db_only` belong to Oudex. Oudex Flow never reads or changes them.
- Oudex Flow reads `dossierflow`, `oudex_dossierflow` and `oudex_flow`. The program is `oudex_flow.app` (`version`, `drive_file_id`, `filename`, `sha256`, `notes`), the database `oudex_dossierflow.data_db_only`.
- `tools/make_release.py` starts from the live manifest and changes `oudex_flow.app` only.

Versions 4.4.5 and older read the same manifest and download by `drive_file_id`: keep this shape, the file name `Oudex Flow Setup.exe` and the AppId of the installer.

Before a new database replaces the old one, a backup is made. `_cleanup_bridge_update_notice()` removes the row `000-MAJ-OUDEX-FLOW` that old packs carried.

## 10. Device Telemetry

Telemetry code lives in:

- `oudex_dossierflow/telemetry.py`
- `oudex_dossierflow/ui.py`, startup/close/update hooks

Configuration source:

- Top-level `telemetry` block in the shared manifest.
- The same Apps Script `webhook_url` and `token` used by Oudex can be reused.

Local state:

- Stored beside the active database in `%APPDATA%\OudexDossierFlow`.
- `telemetry_state.json` stores the stable `device_id`, last heartbeat, session start, and pending events.
- `telemetry_settings.json` can disable telemetry locally with `{"enabled": false}`.

Events currently sent:

- `app_opened`
- `heartbeat`
- `app_closed`
- `update_available`
- `program_update_started`
- `database_update_applied`

UI behavior:

- An entry of the menu Settings turns it on or off. Without `update_manifest_url` there is no address, and nothing is sent.
- The language button is a globe with the two letters of the present language; its menu names each language in that language.
- `MainWindow._refresh_documents()` names in the toolbar the kinds of documents of the selected file.

Clean sheet-oriented telemetry columns are included in each outgoing payload:

- `Appareil`
- `Date`
- `Heure`
- `Action`
- `Version`
- `Fichier DB Complet`
- `Fichier DB - only`
- `Fichier DB - 7 jours`
- `Duree session`

Important:

- Failed events are queued locally and retried later; disabling telemetry during an active send/flush cannot recreate the cleared queue.
- Pending events have deterministic event IDs, are deduplicated locally, and are written through an atomic locked state file so a live send cannot overwrite a concurrent retry flush.
- The queue retains up to 200 distinct events and validates the Apps Script JSON acknowledgement before considering an event delivered.
- Telemetry POSTs use a 25-second timeout because a completed Apps Script write must not be treated as failed merely because the response took longer than the former 8-second limit.
- Shutdown is queued instead of blocking the app on a network call.
- Oudex Flow is routed only to the dedicated `Oudex Flow` sheet; the shared receiver keeps its technical event-id column hidden.
- Do not scatter webhook/token hardcodes in UI; keep logic in `telemetry.py`.

## 11. Build and Release

- `build_installer.ps1`: installer in `installer_out`. With `manifest.private.json` it is internal (`Oudex Flow Setup.exe`), without it public (`Oudex_Flow_Setup_<version>.exe`).
- `tools/make_release.py`: both editions, each from its own clean copy, sources, SHA-256 sums and the updated shared manifest, in `release/<version>`. `PUBLISHED` lists what goes to GitHub; a private value in it stops the release.
- `tools/make_user_guides.py` prints the guides of `docs/guide/<language>.md`; `tools/guide_pictures.py` takes their pictures on the invented data of `tools/make_demo_database.py`. Do it after each change of version or window.
- `tools/make_icon.py` makes the icon files, the banner and the social preview from `assets/panda.png`; `tools/make_notices.py` the licences of the libraries.
- The installer sets the previous `_internal` folder aside and restores it on failure.

## 12. File Naming Rules

Default user-exported filenames must be clean, readable, and dated:

- Database backup: `Base de données Oudex Flow DD.MM.YYYY.db`
- Excel export: `État équipement DD.MM.YYYY.xlsx`
- Word export: `État équipement DD.MM.YYYY.docx`
- Backup before Drive update: `Oudex_Flow_Backup_Before_Update_YYYY-MM-DD_HH-MM-SS.db`

Do not reintroduce old names such as `Backup_yyyyMMdd.db` or `Oudex_DossierFlow_export_yyyy-MM-dd.xlsx`.

## 13. Data Safety

- `projects.py`: one database per project. The main one stays beside `oudex_flow.log`; the others are in `Projects/<folder>`, each with its `Backups` and its `update_state.json`. The manifest may publish theirs in `oudex_dossierflow.projects.<NAME>.data_db_only`; without that, a project receives nothing, and never the database of the main one. `oudex_flow.main_project` names the main one. `oudex_flow.main_password` and `projects.<NAME>.password` are the access words: `ProjectDialog` asks them once, `projects.json` remembers the opened projects and the hash of the words, and `check_updates` offers nothing for a project that is not open. This separates projects, it protects nothing: whoever has the manifest or the link of a file can read it. Device tracking always uses the folder of the main project.
- `attachments.py`: the documents of the files, in `Oudex_Flow_Attachments.db` beside each project database; `AttachmentStore` opens it for each operation. A document holds to `fiches.uid`, which is random for a new submission (trigger `fiches_uid`) and `f<id>` for those from before 1.5. `sent_note` and `return_note` are shown with every file of the same `ref_bordereau` or `ref_bordereau_retour`, ignoring punctuation. Deleting a file leaves its documents, for a later restore; `publish()` leaves them out. Published in `oudex_flow.attachments`, or `oudex_flow.projects.<NAME>.attachments`: `version`, `drive_file_id`, `filename`, `sha256`, `size`. `merge()` never removes what was added on the computer. The backups do not hold the documents.
- `palettes.py`: the four sets of colours of the interface. In a style sheet, `@muted@` is a colour of the set and `@veil:0.10@` the same seen through; `palettes.paint(widget, style)` gives a widget a style that follows the choice. The first set is the default. Exports do not follow it.
- `display.py`: the size of the interface in percent, automatic on small screens. It is given to Qt before `QApplication` exists, so a change starts the program again.
- `backups.py`: a daily backup at startup (30 kept) and a safety backup before each deletion, restore or reset (50 kept for each reason), in `Backups` beside the database. When the safety backup fails, the action does not take place.
- A database is checked (integrity, expected tables) before it replaces the active one.
- `android/` (not published, see its `README.md`): the read-only phone program. A change of `get_dashboard_snapshot()` or of the exports must be made there too.
- `diagnostics.py`: unexpected errors go to `oudex_flow.log` in the data folder.
- `OUDEX_FLOW_DATA` names another data folder; tests and pictures use it. Never let them open the real one.
