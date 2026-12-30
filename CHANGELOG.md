# Changelog

## 1.5.1 — 2026-12-30

- Attachments: the technical sheet, the dispatch notes, the answer and any other document can be attached to each file, from the new button *Attachments*, and opened from there. A dispatch note is attached once and shown with every file that has its number. When a file is selected, the toolbar names the kinds of documents it has; a click opens the document.
- The attachments have a database of their own beside the one of the project. *Settings* exports it and imports it.
- An organisation can publish the attachments of each project apart from its database. The update window adds them to those of the computer, and never removes what was added there.
- A shorter toolbar: one button for the Excel and Word exports, the language in two letters, and device tracking in the menu *Settings*.

## 1.4.0 — 2026-12-30

- A click on a remark, a reason or reservations opens a window with the whole text, and a button to change it.
- *Edit* now opens everything that was typed about an article and its file, also from *All articles*: remarks, revision, dates, dispatch references, decision, reason, reservations and order. The date of an order can also be corrected after the departure of the containers.
- A line of the history can be corrected, not only deleted.
- Check boxes have a visible frame.
- Corrected: an article whose code is there twice, such as *N/A*, could not be changed at all.
- Corrected: after a change of colours, the form took the width of the longest article name and pushed the rest out of the window.
- Corrected: the icon of the tracking button could not be seen while tracking is on.

## 1.3.0 — 2026-12-30

- The colours of the interface can be chosen in the menu *Settings*, *Interface colours*: *Panda night* (the colours of 1.2, still the default), *Watermelon rind*, *Morning* (light) and *Classic* (the blue of the first versions). The change is immediate and is kept. The Excel and Word files do not change.

## 1.2.0 — 2026-12-27

- New icon: a panda, without a square behind it.
- The windows, the Excel and Word files and the guide take the colours of the icon: charcoal, cream and bronze. The colours of the states do not change.

## 1.1.0 — 2026-12-26

- Corrected: a rejected file that was sent again still counted as rejected, even after its approval. It now stays in *Submitted* only. Excel, Word and the figures follow the same rule.
- Corrected: a container could take the number of another container of the same file when it was changed.
- Corrected: deleting a container, or a line of the history, now makes a backup first, as the other deletions do.
- Time to answer: files without an answer turn orange, then red, and their number is shown at the bottom of the window. The limit is 30 days; menu *Settings*, *Response time*, changes it for each project.
- Open reservations: a new tab follows the files approved with reservations (B), with the text of the reservations, until the date when they are lifted.
- Partial deliveries: in *In transit*, the column *On site* shows how many containers have arrived, for example 3/5.

## 1.0.2 — 2026-12-25

- Excel and Word files have the colours and the logo of the program. Each state has its colour on the tab of its sheet, and the logo, the project and the date are at the top of the printed pages.
- They no longer give the name and the address of the developer.
- In Excel, the columns follow the length of their text and each row is one line. In Word too: the letters of a table become smaller when its texts are long.

## 1.0.1 — 2026-12-25

- An organisation that publishes the databases of several projects can give each one an access word. The program shows these projects, asks the word of a project the first time it is opened on a computer, and never again. A computer only receives the databases of the projects it has opened.

## 1.0.0 — 2026-12-25

- The version numbers start again from 1.0.0. This version comes after 4.5.2, whose program offers it by itself, as 4.5.3.
- The project is now written beside the title *Oudex Flow*, instead of a button in the middle of the window. Click its name to change project.

## 4.5.2 — 2026-12-25

- Several projects: the button *Project*, at the top of the window, creates, renames and opens them. Each project has its own database, backups and updates, so their data never mix. The present data stay where they are, as the main project.
- The name of the project is in the title of the window, in the reports and in the names of the files.
- Display size in percent, from 60 to 125 %: menu *Settings*, *Display size*. *Automatic* makes the interface smaller by itself on a small screen.
- The update window no longer shows the technical notes of a version.

## 4.5.1 — 2026-12-25

- Corrected: the update of the database, or the restoration of a backup, failed when another window or program had the database open. The program then lost its database until it was started again, and showed `AssertionError`.
- When the database stays locked, a clear message says so, the data is kept, and it is possible to try again.
- Corrected: in Arabic, the containers window could lose the selected container after it was saved.

## 4.5.0 — 2026-12-24

### Interface

- New icon, and a toolbar with icons. The actions of the selected row (create, process, order, logistics, edit, delete) are now buttons, and no longer only in the menu of the right mouse button.
- Illustrated user guide in Arabic, French and English: button *Guide*, or `F1`.
- Click a column title to sort. Search with several words, in any order, with or without accents.
- Late containers are shown in red, with the days of delay, and files without an answer show how long they have been waiting.
- The tabs show their number of rows, and the program can be used on a screen of 1366 pixels.
- Shortcuts: `Ctrl+F`, `Ctrl+E`, `F5`, `Enter`, `Delete`.
- Corrected: dates were shown in reverse order in the Arabic windows.

### Safety of the data

- A backup every day, and one before each deletion, restore or reset. Nothing is deleted when the backup cannot be written.
- A file that is not an Oudex Flow database is refused before it replaces the data.
- An import from Excel that fails adds nothing.
- Errors are written in `oudex_flow.log`, which the menu *Help* opens.

### Updates

- The program also finds new versions in the releases of GitHub. An installer from there is used only when its SHA-256 is the one given by GitHub.
- The installer keeps the previous program and puts it back when the installation fails.
- The public edition holds no private address, and sends nothing.

### Sources

- First public version, under the GNU GPL version 3.
