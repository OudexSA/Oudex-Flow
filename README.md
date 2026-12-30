<div align="center">

<img src="docs/banner.svg" alt="Oudex Flow — From the technical file to the site" width="100%">

[![Release](https://img.shields.io/github/v/release/OudexSA/Oudex-Flow?filter=!v4.*&color=1f1d1b&label=release)](https://github.com/OudexSA/Oudex-Flow/releases)
[![Tests](https://github.com/OudexSA/Oudex-Flow/actions/workflows/tests.yml/badge.svg)](https://github.com/OudexSA/Oudex-Flow/actions/workflows/tests.yml)
[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-8c6d46.svg)](LICENSE.txt)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%2B-8c6d46.svg)](https://github.com/OudexSA/Oudex-Flow/releases)
[![Python](https://img.shields.io/badge/python-3.12%20%7C%203.14-8c6d46.svg)](requirements.txt)

**[⬇ Download Oudex Flow for Windows](https://github.com/OudexSA/Oudex-Flow/releases)** ·
[User guide EN](docs/Oudex_Flow_User_Guide_EN.pdf) ·
[Guide FR](docs/Oudex_Flow_User_Guide_FR.pdf) ·
[الدليل بالعربية](docs/Oudex_Flow_User_Guide_AR.pdf) ·
[Changelog](CHANGELOG.md)

</div>

---

**Oudex Flow follows every article of a construction or equipment project**, from its technical file to its delivery on site. It answers the questions of every meeting: which files wait for an answer, what is approved but not ordered, and which container is late.

- **Free and open source**, without account, subscription or cloud: the data stay on your computer, in one SQLite file.
- **Three languages**: Arabic, French and English, with a real right-to-left interface.
- **Nothing is lost**: every revision is kept, and a backup is made each day and before each deletion.

![The articles of a project](docs/screenshots/overview.png)

## What it does

**not submitted → in progress → approved or rejected → ordered → in transit → delivered**

- **Technical files**: submission, revision, dispatch references, days without an answer, decision A, B or C. A rejected file is submitted again as a new revision, and the old one stays in the history.
- **Attachments**: technical sheets, dispatch notes and answers with each file, in a database of their own. A dispatch note is attached once for all its files.
- **Orders**: what is approved and still not ordered.
- **Containers**: several for each file, one shared by several files, departure, ETA, port and site dates, delays in red, and the tracking page of ten carriers.
- **Import** of the list of articles from Excel, and **reports** in Excel and Word, in the language of the interface.
- **Warnings**: answers that take longer than your contract allows, reservations not yet lifted (approval B), and containers arrived, for example 3/5.
- **Backups**, restore, and updates over the internet.

| The containers of a file | Arabic interface |
| --- | --- |
| ![Containers](docs/screenshots/containers.png) | ![Arabic interface](docs/screenshots/arabic-interface.png) |

![The documents of a file](docs/screenshots/attachments.png)

Four sets of colours, in the menu *Settings*:

![Panda night, Watermelon rind, Morning and Classic](docs/screenshots/colours.png)

All the data in the pictures are invented. The guide describes every window: [English](docs/Oudex_Flow_User_Guide_EN.pdf), [French](docs/Oudex_Flow_User_Guide_FR.pdf), [Arabic](docs/Oudex_Flow_User_Guide_AR.pdf).

## Install

Download `Oudex_Flow_Setup_<version>.exe` from the [releases page](https://github.com/OudexSA/Oudex-Flow/releases) and run it. Windows 10 (1809) or later, 64-bit. The data are in `%APPDATA%\OudexDossierFlow`.

## Run from the sources

Python 3.12 or later:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python OudexFlow.py
```

To try it with invented data, without touching your own (`ar`, `fr` or `en`):

```powershell
python tools/make_demo_database.py C:\oudex_flow_demo en
$env:OUDEX_FLOW_DATA = 'C:\oudex_flow_demo'
python OudexFlow.py
```

## Tests and installer

```powershell
pip install -r requirements-dev.txt
python -m unittest discover -s tests
powershell -ExecutionPolicy Bypass -NoProfile -File .\build_installer.ps1
```

The installer needs [Inno Setup 6](https://jrsoftware.org/isinfo.php) and is written to `installer_out`. The version is `APP_VERSION` in `oudex_dossierflow/constants.py`.

`python tools/make_release.py` prepares a whole release in `release/<version>` and stops if a file to publish holds a private value. On GitHub, a tag `v<version>` does the same and publishes it ([release.yml](.github/workflows/release.yml)).

## Updates and device tracking

The program looks for a new version in the releases of the repository named by `github_repository` in `manifest.json`. It sends nothing about you or your data; GitHub sees your IP address, as for any page. Empty the value to turn this off in your own copy.

An organisation can use its own update server. Create `manifest.private.json` beside `manifest.json`: Git ignores it, and the installer built with it must not be published.

```json
{
  "update_manifest_url": "https://…/manifest.json",
  "contact": { "page": "https://…", "email": "…" }
}
```

The manifest at that address can hold a program (`oudex_flow.app`), a database (`oudex_dossierflow.data_db_only`) and a `telemetry` block. Device tracking then sends the name of the computer, the Windows user name, the versions, and the open, close and update events, never the articles or files. The user can turn it off in the toolbar. Tell the people concerned before you turn it on.

## Contribute

Reports, translations and ideas are welcome: see [CONTRIBUTING](.github/CONTRIBUTING.md). Oudex Flow is the companion of [Oudex](https://github.com/OudexSA/Oudex), which manages exports and trading.

## Licence

[GNU General Public License version 3](LICENSE.txt). The libraries are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
