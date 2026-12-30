document_title: Oudex Flow User Guide
running_head: Oudex Flow User Guide
running_foot: Version {version}
contents: Contents
chapter: Chapter
figure: Figure
see: Chapter {number}, “{title}”, page {page}
note: Note
important: Important
caution: Caution
tip: Tip
cover_kind: Product documentation
cover_title: User Guide
cover_subtitle: Technical files, decisions, orders and containers, from the first submission to the delivery on site
cover_product: Product
cover_product_value: Oudex Flow for Windows, version {version}
cover_edition: Edition
cover_edition_value: December 2026, English
cover_reader: Intended for
cover_reader_value: Project, purchasing and logistics staff; the person in charge of the computer
cover_system: System
cover_system_value: Windows 10 version 1809 or later, 64-bit
cover_licence: Licence
cover_licence_value: Free software, GNU General Public License version 3
---
# {#about} About this guide

Oudex Flow follows each article of a project: its technical file, the decision of the reviewer, the order, and the containers until they reach the site. This guide explains how to use it, in the order of the work.

## How an article advances

@flow [[status_non_submitted]] | [[status_in_progress]] | [[status_not_ordered]] | [[status_ordered]] | [[status_in_transit]] | [[status_delivered]]

| Status | What happened | What to do next |
| [[status_non_submitted]] | The article is in the catalog only | Submit its technical file: {ref:files} |
| [[status_in_progress]] | The file was sent, no answer yet | Record the decision when it arrives |
| [[status_rejected]] | The reviewer refused the file | Submit a new revision |
| [[status_not_ordered]] | The file is approved | Record the date of the order |
| [[status_ordered]] | The purchase order was placed | Record the containers: {ref:shipping} |
| [[status_in_transit]] | At least one container is not on site yet | Fill in the arrival dates |
| [[status_delivered]] | Every container reached the site | Nothing |

## Words and signs

| Notation | Meaning |
| [[validate_send]] | A button, a field or a tab, written as on the screen |
| `Backups` | A file, a folder or a value to type |
| Number in an amber circle | A mark on a figure, explained below it |

# {#start} Getting started

## Install the program

1. Run the installer and follow the steps. Windows may ask for the permission of an administrator.
2. Start **Oudex Flow** from the Start menu.
3. Click the button with the globe (`AR`, `FR` or `EN`) and choose Arabic, French or English. The program remembers the choice.

A new version is installed over the old one: the data stay in place.

## The main window

![main] The main window
(1) Save, exports, updates, the data folder, this guide and the language
(2) The documents of the selected file. Click a type to open it
(3) The figures of the project. Click a card to open its list
(4) Submit a file, or add an article to the catalog
(5) What you can do with the selected row
(6) Search in every tab at once
(7) One tab per status, with its number of rows

> tip: Click a remark, a reason or reservations to read the whole text in a window. Its button [[edit]] opens the place where it can be changed.

> tip: The buttons (5) are also in the menu of the right mouse button. A double click on a row opens the most useful window for its status.

## Several projects

The name of the project in use is beside the title Oudex Flow, at the top of the window. Each project has its own articles, files, containers and backups: what you do in one changes nothing in the others.

1. Click this name, then [[project_new]].
2. The first time, name the project that holds your present data, for example NORD.
3. Give the name of the new project, for example SUD. It opens, empty.
4. To go back, click the name and choose the other project.

> important: Look at the name of the project before you restore a backup or empty the database: only that project is replaced.

## Time to answer

In [[tab_in_progress]], [[waiting_days]] turns orange, then red when an answer takes too long. The limit is 30 days. To use that of your contract, open the menu [[settings]], [[answer_days]]. Each project has its own.

## Interface colours

Open the menu [[settings]], [[palette]], and choose. The change is immediate, and what you are typing stays. [[palette_morning]] is the light one. The Excel and Word files keep their own colours.

## Display size

On a small screen, open the menu [[settings]], [[display_size]], and choose a percentage. [[display_automatic]] does it by itself.

# {#catalog} The catalog of articles

Every article must be in the catalog before its file can be submitted.

![catalog] The catalog panel
(1) Import a whole list from Excel
(2) Code and designation of one article
(3) Add this article

### Add one article

1. Click [[ref_catalog_mode]].
2. Type the code and the designation.
3. Click [[add_to_ref]].

The article appears in [[tab_not_submitted]]. The same code cannot be used twice, even with other capitals.

### Import a list from Excel

1. Prepare a workbook. Only its first sheet is read, with one article per row, in the columns below.
2. Click [[ref_catalog_mode]], then [[import_excel]], and choose the workbook.

| Column | Content | Required |
| A | Article code | Yes |
| B | Designation | Yes |
| C | FN code. When given, a technical file is created, sent today | No |

Articles already in the catalog are kept as they are. If the workbook cannot be read, nothing is added.

# {#files} Technical files

## Submit a file

![submit] The panel of a new file
(1) The article, among those that can be submitted
(2) FN code, designation and revision
(3) Date and reference of the dispatch
(4) Record the file

1. Click [[new_fiche_mode]] and choose the article.
2. Check the FN code, the revision and the date, and type the dispatch reference.
3. Click [[validate_send]].

The file appears in [[tab_in_progress]], where [[waiting_days]] counts the days since it was sent.

## Record the decision

![decision] The decision on a file
(1) The revision that was reviewed
(2) The decision
(3) Date and reference of the answer
(4) Date of the order, or [[not_yet]]

1. Select the file and click [[process]].
2. Choose the decision. The fields that it needs appear.
3. Fill them in and click OK.

| Decision | Effect |
| [[decision_approved_a]] | The file goes to [[tab_not_ordered]], or to [[tab_ordered]] when a date of order is given |
| [[decision_approved_b]] | The same, and the file stays in [[tab_reservations]] until its reservations are lifted |
| [[decision_rejected_c]] | The file goes to [[tab_rejected]]. The reason is required |

> note: A file that already has containers cannot be rejected. Delete its containers first.

## Follow the reservations

For [[decision_approved_b]], write what the reviewer asks in [[reservations]]. The file then appears in [[tab_reservations]], even when it is ordered or delivered. When the reviewer accepts your answer, double-click the file there, fill in [[reservations_lifted]] and click OK.

## Submit a rejected file again

1. In [[tab_rejected]], select the file and click [[process]]. The next revision is already chosen.
2. Keep the decision [[decision_in_progress]], then fill in the new date and reference.
3. Click OK.

A new file is created for the new revision. The rejected one stays in [[tab_submitted]], and no longer counts as rejected.

## Record the order

1. In [[tab_not_ordered]], select the file and click [[order_action]].
2. Clear [[not_yet]], choose the date and click OK.

The file goes to [[tab_ordered]]. To cancel an order recorded by mistake, tick [[not_yet]] again.

## Attach the documents

![attachments] The documents of a file
(1) Type of the document to add
(2) Choose the files. You can also drop them in the window
(3) The documents of the file, and those of the other revisions of the article
(4) Open, copy, correct the type or delete

1. Select the file and click [[attachments]].
2. Choose the type: [[attachment_kind_sheet]], [[attachment_kind_sent_note]], [[attachment_kind_answer]], [[attachment_kind_return_note]] or [[attachment_kind_other]].
3. Click [[attachment_add]].

When a file is selected, the toolbar names the types of documents it has. A click on a type opens the document, or this window when there are several.

> tip: Attach a dispatch note only once: it is shown with every file that has the same number.

> note: Documents open read-only. To replace one, add the new one and delete the old one. Programs (`.exe`) are refused, and a document cannot be larger than 200 MB.

## Correct or delete

[[edit]] opens everything that was typed about the article and its file: codes, designations, remarks, revision, dates, dispatch references, decision, reason, reservations and order. In [[tab_all_articles]], it is the last submission. A change of the article code applies to the catalog and to all its files.

- A line of the history: select the file, click [[process]], choose the line, then [[edit_history_entry]].
- A container: click [[logistics]], choose it, correct it, then [[update_shipment]].

> note: These corrections add no line to the history. For a real answer or a new revision, use [[process]].

[[delete]] removes the selected rows, after a confirmation. An article is deleted with its files, their history and their containers. A backup is made first: {ref:data}.

# {#shipping} Containers

## Record a container

![containers] The containers of a file
(1) The containers already recorded
(2) Number of the container and carrier
(3) The four dates. Tick [[na]] while a date is unknown
(4) Prepare a new entry, delete, or change the selected one
(5) Add the container

1. Select an ordered file and click [[logistics]].
2. Type the number, choose the carrier and give the dates that you know.
3. Click [[save_shipment]].

To complete a date later, click the container in the list, change the form, then click [[update_shipment]].

> important: [[save_shipment]] always adds a container. To change one, use [[update_shipment]].

When the same container carries several files, record it in each one. The column [[shared_with]] names the others.

## Follow the arrivals

![transit] A container is late
(1) The number of files on their way
(2) [[eta]] and [[days_late]] are red when a container is late. [[arrived_count]] says how many containers of the file have arrived, 1/2 for example
(3) What needs attention, always visible

A container is late when its [[eta]] is past and it has neither a date of arrival at the port nor on site. The file goes to [[tab_delivered]] when **all** its containers have a date of arrival on site.

Double-click a container in its list to copy its number and open the tracking page of the carrier, then paste the number there.

# {#find} Find and export

## Search and sort

- Type in the search box (`Ctrl+F`). Several words can be given in any order, and accents do not matter. The search looks for codes, designations and container numbers.
- Click the title of a column to sort. A second click reverses the order, and a third one restores the original order.

## Excel and Word reports

Click [[export_docs]], choose [[export_excel]] or [[export_word]], and choose where to save. The report has one part for each status, in the language of the interface, and contains all the data: the search does not limit it.

> note: If the report is open in Excel or Word, close it before you write it again under the same name.

# {#data} Data, backups and updates

## Where the data are

All the data are on this computer, in `%APPDATA%\OudexDossierFlow`: one database for the project, and another one, `Oudex_Flow_Attachments.db`, for its attachments. [[open_data_short]] opens this folder. Each entry is saved at once: [[save]] is only an extra precaution.

## Backups

| Backup | When | Kept |
| Daily | At the first start of the day | The last 30 |
| Safety | Before a deletion, a restore or a reset | The last 50 of each kind |
| Before an update of the database | Before the new database replaces yours | All |
| Yours | Menu [[settings]], [[backup_db]] | Where you choose |

The automatic ones are in the folder `Backups`, inside the data folder.

> important: These backups are on the same disk as the data. From time to time, keep a copy on another disk.

> caution: These backups do not hold the attachments. To keep a copy of them, open the menu [[settings]] and click [[attachments_export]]. [[attachments_import]] puts them back, without removing those already there.

### Restore a backup

1. Open the menu [[settings]] and click [[restore_db]].
2. Choose the file and confirm.

The present data are saved first. A file that is not an Oudex Flow database is refused, and nothing changes.

> caution: [[reset_data]] empties the whole database. A backup is made just before.

## Updates

![update] The update window
(1) Look for updates now
(2) Install the new program
(3) Replace the database by the published one
(4) Add the published attachments

The program looks for updates when it starts, and shows this window when it finds one.

1. Click [[drive_apply_program_update]]. The installer is downloaded and checked, then the program closes.
2. Follow the installer, then start Oudex Flow again.

> caution: [[drive_apply_database_update]] replaces **all** your data by the database that your organisation published. What you entered since is then only in the backup made just before.

[[drive_apply_files_update]] adds the published attachments, which are a file of their own. Those you added on this computer stay.

## Device tracking

In the version prepared for an organisation, the program can send the name of the computer, the Windows user name, the versions of the system, of the program and of the database, and when it is opened, closed or updated. It never sends your articles or files. An entry of the menu [[settings]] turns this on or off. The public version sends nothing.

# {#trouble} Shortcuts and problems

## Keyboard

| Keys | Action |
| `F1` | Open this guide |
| `Ctrl+F` | Search |
| `Ctrl+E` | [[export_excel]] |
| `F5` | Read the data again |
| `Enter` | Open the window of the selected row |
| `Delete` | Delete the selected rows |

## When something is wrong

| What you see | What to do |
| An article is missing from the list of a new file | It already has a file. Look for it with the search |
| The FN code already exists | It belongs to another article. Use another code |
| The container is already recorded | Select it in the list and use [[update_shipment]] |
| A report cannot be written | Close it in Excel or Word, then export again |
| The update failed | Check the connection, then click [[drive_check_updates]] |
| Data disappeared after a mistake | Restore the last safety backup: {ref:data} |
| The window is too large for the screen | Menu [[settings]], [[display_size]]: choose a smaller percentage |
| An unexpected error | Menu [[help_menu]], [[open_log]]: the file `oudex_flow.log` tells what happened |
