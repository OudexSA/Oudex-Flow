from __future__ import annotations

import hashlib
import html as html_lib
import http.cookiejar
import json
import os
import re
import shutil
import socket
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Collection
from urllib.parse import urlencode, urljoin

from . import attachments, projects
from .constants import APP_TITLE, APP_VERSION
from .utils import resource_path


MANIFEST_TIMEOUT_SEC = 12
# The private one (addresses of one organisation) is only in internal installers.
LOCAL_MANIFESTS = ("manifest.private.json", "manifest.json")
ProgressCallback = Callable[[int | None, str], None]


def app_base_dir() -> Path:
    import sys

    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def _extract_drive_file_id(value: str | None) -> str | None:
    text = str(value or "")
    match = re.search(r"id=([A-Za-z0-9_-]{10,})", text)
    if match:
        return match.group(1)
    match = re.search(r"/d/([A-Za-z0-9_-]{10,})", text)
    if match:
        return match.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{10,}", text.strip()):
        return text.strip()
    return None


def _looks_placeholder(value: str | None) -> bool:
    text = str(value or "").strip().upper()
    return not text or (text.startswith("PUT_") and text.endswith("_HERE")) or text.startswith("REDACTED")


def drive_direct_url(file_id: str) -> str:
    return f"https://drive.google.com/uc?export=download&id={file_id}"


def load_local_update_config(base_dir: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    folders = [Path(base_dir)] if base_dir else [app_base_dir(), Path(resource_path("."))]
    for name in LOCAL_MANIFESTS:
        for folder in folders:
            try:
                data = json.loads((folder / name).read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            if isinstance(data, dict):
                return data
    return {}


def github_repository(base_dir: str | os.PathLike[str] | None = None) -> str:
    """``owner/name``, or nothing when this copy does not look for updates on GitHub."""
    value = str(load_local_update_config(base_dir).get("github_repository") or "").strip()
    return value if re.fullmatch(r"[\w.-]+/[\w.-]+", value) else ""


def contact_details(base_dir: str | os.PathLike[str] | None = None) -> dict[str, str]:
    """``page`` and ``email`` shown in the header. Without a page of its own, the GitHub project."""
    contact = load_local_update_config(base_dir).get("contact") or {}
    details = {key: str(contact.get(key) or "").strip() for key in ("page", "email")}
    repository = github_repository(base_dir)
    if repository and not details["page"]:
        details["page"] = f"https://github.com/{repository}"
    return details


def update_manifest_url(base_dir: str | os.PathLike[str] | None = None) -> str:
    env_url = str(os.getenv("OUDEX_DOSSIERFLOW_UPDATE_MANIFEST_URL") or "").strip()
    if env_url:
        return env_url
    config = load_local_update_config(base_dir)
    direct_url = str(config.get("update_manifest_url") or "").strip()
    if direct_url:
        return direct_url
    file_id = _extract_drive_file_id(str(config.get("update_manifest_drive_file_id") or ""))
    return drive_direct_url(file_id) if file_id else ""


def fetch_json(url: str, timeout: int = MANIFEST_TIMEOUT_SEC) -> dict[str, Any]:
    file_id = _extract_drive_file_id(url)
    headers = {
        "User-Agent": "Oudex-DossierFlow-Updater/1.0",
        "Accept": "application/json, text/plain, */*",
    }
    urls = [url]
    if file_id:
        urls.insert(0, f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t")
    last_error: Exception | None = None
    for current_url in urls:
        try:
            req = urllib.request.Request(current_url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as response:
                text = response.read().decode("utf-8-sig", errors="replace").strip()
            if not text or text.startswith("<") or "<html" in text[:300].lower():
                continue
            data = json.loads(text)
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, UnicodeDecodeError, OSError, socket.timeout, urllib.error.URLError) as exc:
            last_error = exc
            continue
    if isinstance(last_error, (socket.timeout, urllib.error.URLError, OSError)):
        raise TimeoutError(f"Update manifest is unreachable: {last_error}") from last_error
    raise ValueError("Update manifest is unavailable or is not valid JSON.")


def _version_parts(value: str | None) -> tuple[int, ...]:
    text = str(value or "").strip()
    if not text:
        return ()
    numbers = [int(part) for part in re.findall(r"\d+", text)]
    while len(numbers) > 1 and numbers[-1] == 0:
        numbers.pop()  # 4.5 and 4.5.0 are the same version
    return tuple(numbers)


def _version_order(value: str | None) -> tuple[bool, tuple[int, ...]]:
    """4.0 to 4.5 come before 1.0.0: see BRIDGE_VERSION."""
    parts = _version_parts(value)
    return bool(parts) and not (4,) <= parts < (4, 6), parts


def is_newer_version(remote: str | None, local: str | None) -> bool:
    if not _version_parts(remote):
        return False
    return _version_order(remote) > _version_order(local)


def update_state_path(db_path: str | os.PathLike[str]) -> Path:
    return Path(db_path).resolve().parent / "update_state.json"


def load_update_state(db_path: str | os.PathLike[str]) -> dict[str, Any]:
    path = update_state_path(db_path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("data_version_applied", "")
    data.setdefault("data_filename_applied", "")
    data.setdefault("attachments_version_applied", "")
    data.setdefault("app_version_installed", "")
    data.setdefault("app_filename_installed", "")
    data.setdefault("last_check", 0)
    return data


def save_update_state(db_path: str | os.PathLike[str], state: dict[str, Any]) -> None:
    path = update_state_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    partial.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(partial, path)


def manifest_product_section(manifest: dict[str, Any] | None) -> dict[str, Any]:
    manifest = manifest or {}
    merged: dict[str, Any] = {}
    for key in ("dossierflow", "oudex_dossierflow", "oudex_flow"):
        section = manifest.get(key)
        if isinstance(section, dict):
            merged.update(section)
    return merged


def _same_name(first: str, second: str) -> bool:
    return first.strip().casefold() == second.strip().casefold()


def published_projects(manifest: dict[str, Any] | None) -> dict[str, str]:
    """The projects of the organisation, the main one first, each with its word as words are kept (see projects.py).

    Empty while the manifest has a single project. The words keep a project out of the way of those it does not
    concern. They protect nothing: whoever reads the manifest also has the links of the databases.
    """
    section = manifest_product_section(manifest)
    main, others = str(section.get("main_project") or "").strip(), section.get("projects")
    if not main or not isinstance(others, dict) or not others:
        return {}
    found = {main: section.get("main_password")}
    found.update({name.strip(): info.get("password") for name, info in others.items() if isinstance(info, dict)})
    return {name: projects.word_mark(str(word or "")) for name, word in found.items()}


def _project_section(manifest: dict[str, Any] | None, project: str, main: bool) -> dict[str, Any]:
    """What is published for a project (see projects.py), by its name; without a name, for the main one.

    The others are in ``projects``: {"NAME": {"data_db_only": {...}, "attachments": {...}}}, and ``main_project`` names
    the main one. ``main`` is for the main project of this computer: with a name that is not published, it stays the
    main one. Any other project with such a name receives nothing.
    """
    section = manifest_product_section(manifest)
    others = section.get("projects")
    others = others if isinstance(others, dict) else {}
    own = next((info for name, info in others.items() if project and _same_name(name, project)), None)
    if own is not None:
        return own if isinstance(own, dict) else {}
    if project and not main and not _same_name(str(section.get("main_project") or ""), project):
        return {}
    return section


def manifest_database_info(manifest: dict[str, Any] | None, project: str = "", *, main: bool = False) -> dict[str, Any]:
    section = _project_section(manifest, project, main)
    for key in ("data_db_only", "database", "data"):
        info = section.get(key)
        if isinstance(info, dict) and info:
            return dict(info)
    return {}


def manifest_attachments_info(manifest: dict[str, Any] | None, project: str = "", *, main: bool = False) -> dict[str, Any]:
    """The published documents of a project (see attachments.py): a file of their own, with a version of its own."""
    info = _project_section(manifest, project, main).get("attachments")
    return dict(info) if isinstance(info, dict) else {}


def manifest_app_info(manifest: dict[str, Any] | None) -> dict[str, Any]:
    section = manifest_product_section(manifest)
    for key in ("app", "program", "application"):
        info = section.get(key)
        if isinstance(info, dict) and info:
            return dict(info)
    return {}


def github_app_info(repository: str) -> dict[str, Any]:
    """The newest program of the releases, or nothing. GitHub must give its SHA-256.

    Not the release that GitHub calls the latest: that one is for programs 4.x (see BRIDGE_VERSION).
    """
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repository}/releases?per_page=30",
        headers={"User-Agent": "Oudex-Flow-Updater", "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=MANIFEST_TIMEOUT_SEC) as response:
            releases = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:   # no such repository
            return {}
        raise
    newest: dict[str, Any] = {}
    for release in releases if isinstance(releases, list) else []:
        info = {} if release.get("draft") or release.get("prerelease") else _release_app_info(release, repository)
        if is_newer_version(info.get("version"), newest.get("version")):
            newest = info
    return newest


def _release_app_info(release: dict[str, Any], repository: str) -> dict[str, Any]:
    version = str(release.get("tag_name") or "").removeprefix("v")
    filename = f"Oudex_Flow_Setup_{version}.exe"
    for asset in release.get("assets") or []:
        digest = str(asset.get("digest") or "")
        url = str(asset.get("browser_download_url") or "")
        if asset.get("name") == filename and digest.startswith("sha256:") and url.startswith(f"https://github.com/{repository}/"):
            return {
                "version": version,
                "url": url,
                "filename": filename,
                "sha256": digest.removeprefix("sha256:"),
            }
    return {}


def _has_downloadable_file(info: dict[str, Any]) -> bool:
    if info.get("url") and info.get("sha256"):
        return True
    file_id = str(info.get("drive_file_id") or info.get("file_id") or "").strip()
    return bool(file_id) and not _looks_placeholder(file_id)


def check_updates(
    db_path: str,
    *,
    local_app_version: str = APP_VERSION,
    base_dir: str | os.PathLike[str] | None = None,
    project: str = "",
    main: bool = False,
    opened: Collection[str] = (),
) -> dict[str, Any]:
    url = update_manifest_url(base_dir)
    state = load_update_state(db_path)
    repository = github_repository(base_dir)
    if not url and not repository:
        return {
            "status": "not_configured",
            "local_app_version": local_app_version,
            "local_data_version": state.get("data_version_applied", ""),
        }

    manifest: dict[str, Any] = {}
    released: dict[str, Any] = {}
    failures: list[Exception] = []
    if url:
        try:
            manifest = fetch_json(url)
        except (OSError, ValueError) as exc:
            failures.append(exc)
    if repository:
        try:
            released = github_app_info(repository)
        except (OSError, ValueError) as exc:
            failures.append(exc)
    app_info = manifest_app_info(manifest)
    if is_newer_version(released.get("version"), app_info.get("version")):
        app_info = released
    published = published_projects(manifest)
    locked = projects.is_locked(published, opened, project, main=main)
    data_info = {} if locked else manifest_database_info(manifest, project, main=main)
    files_info = {} if locked else manifest_attachments_info(manifest, project, main=main)
    app_configured = _has_downloadable_file(app_info)
    data_configured = _has_downloadable_file(data_info)
    files_configured = _has_downloadable_file(files_info)

    local_data_version = str(state.get("data_version_applied") or "")
    remote_app_version = str(app_info.get("version") or "")
    remote_data_version = str(data_info.get("version") or "")
    app_update = app_configured and is_newer_version(remote_app_version, local_app_version)
    data_update = data_configured and is_newer_version(remote_data_version, local_data_version)
    local_files_version = str(state.get("attachments_version_applied") or "")
    remote_files_version = str(files_info.get("version") or "")
    files_update = files_configured and is_newer_version(remote_files_version, local_files_version)

    notes = []
    if app_info.get("notes"):
        notes.append(str(app_info.get("notes")))
    if data_info.get("notes"):
        notes.append(str(data_info.get("notes")))

    if failures and not (app_update or data_update or files_update):
        raise failures[0]   # "up to date" would be a guess
    if app_update or data_update or files_update:
        status = "available"
    elif app_configured or data_configured or files_configured or repository:
        status = "up_to_date"
    else:
        status = "not_configured"

    return {
        "status": status,
        "manifest": manifest,
        "app_info": app_info,
        "data_info": data_info,
        "app_configured": app_configured,
        "data_configured": data_configured,
        "app_update": app_update,
        "data_update": data_update,
        "files_info": files_info,
        "files_configured": files_configured,
        "files_update": files_update,
        "remote_files_version": remote_files_version,
        "local_app_version": local_app_version,
        "local_data_version": local_data_version,
        "remote_app_version": remote_app_version,
        "remote_data_version": remote_data_version,
        "latest_app_version": remote_app_version,
        "latest_data_version": remote_data_version,
        "notes": "\n".join(notes),
        "published_projects": published if manifest else None,   # None: unknown, the manifest was not read
        "locked": locked,
    }


def check_database_update(db_path: str, base_dir: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    result = check_updates(db_path, base_dir=base_dir)
    info = dict(result.get("data_info") or {})
    if not result.get("data_configured"):
        return {
            "status": "not_configured",
            "manifest": result.get("manifest") or {},
            "local_version": result.get("local_data_version") or "",
            "notes": "Manifest must contain oudex_flow.data_db_only.drive_file_id.",
        }
    status = "available" if result.get("data_update") else "up_to_date"
    return {
        "status": status,
        "manifest": result.get("manifest") or {},
        "data_info": info,
        "local_version": result.get("local_data_version") or "",
        "remote_version": result.get("remote_data_version") or "",
        "notes": str(info.get("notes") or ""),
    }


def sha256_file(path: str | os.PathLike[str]) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().lower()


def _emit(progress: ProgressCallback | None, percent: int | None, message: str) -> None:
    if progress:
        progress(percent, message)


def _extract_download_url(html_text: str, file_id: str) -> str | None:
    form = re.search(r'(<form[^>]*id="download-form"[^>]*>.*?</form>)', html_text, flags=re.S | re.I)
    if form:
        block = form.group(1)
        action_match = re.search(r'action="([^"]+)"', block, flags=re.I)
        action = html_lib.unescape(action_match.group(1)) if action_match else None
        if action:
            params = {}
            for name, value in re.findall(r'name="([^"]+)"\s+value="([^"]*)"', block, flags=re.I):
                params[html_lib.unescape(name)] = html_lib.unescape(value)
            if params.get("id") and params.get("export"):
                separator = "&" if "?" in action else "?"
                return action + separator + urlencode(params)
    match = re.search(r'https://drive\.usercontent\.google\.com/download\?[^"\']+', html_text)
    if match:
        return html_lib.unescape(match.group(0)).replace("&amp;", "&")
    match = re.search(r'href="(/uc\?export=download[^"]+)"', html_text)
    if match:
        return urljoin("https://drive.google.com", html_lib.unescape(match.group(1)).replace("&amp;", "&"))
    match = re.search(r"confirm=([0-9A-Za-z_-]+)", html_text)
    if match:
        return f"https://drive.google.com/uc?export=download&confirm={match.group(1)}&id={file_id}"
    return None


def download_drive_file(
    file_id: str,
    dest_path: str,
    *,
    progress: ProgressCallback | None = None,
    message: str = "",
) -> str:
    if _looks_placeholder(file_id):
        raise ValueError("drive_file_id is missing.")
    base_url = drive_direct_url(file_id)
    cookie_jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookie_jar))
    url = base_url
    headers = {"User-Agent": "Oudex-DossierFlow-Updater/1.0", "Referer": base_url}
    for _attempt in range(4):
        _emit(progress, None, message)
        request = urllib.request.Request(url, headers=headers)
        with opener.open(request, timeout=120) as response:
            content_type = (response.headers.get("Content-Type") or "").lower()
            total = int(response.headers.get("Content-Length") or 0)
            prefix = response.read(256 * 1024)
            is_html = "text/html" in content_type or b"<html" in prefix.lower() or b"<!doctype html" in prefix.lower()
            if is_html:
                html = (prefix + (response.read() or b"")).decode("utf-8", errors="ignore")
                next_url = _extract_download_url(html, file_id)
                if next_url and next_url != url:
                    url = next_url
                    continue
                token = None
                for cookie in cookie_jar:
                    if (cookie.name or "").startswith("download_warning") and cookie.value:
                        token = cookie.value
                        break
                if token and "confirm=" not in url:
                    url = f"https://drive.google.com/uc?export=download&confirm={token}&id={file_id}"
                    continue
                raise ValueError("Google Drive returned an HTML page instead of the database file.")

            Path(dest_path).parent.mkdir(parents=True, exist_ok=True)
            downloaded = 0
            last_emit = 0.0
            with open(dest_path, "wb") as output:
                if prefix:
                    output.write(prefix)
                    downloaded += len(prefix)
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    output.write(chunk)
                    downloaded += len(chunk)
                    if total > 0:
                        now = time.monotonic()
                        if now - last_emit > 0.12 or downloaded >= total:
                            last_emit = now
                            _emit(progress, min(90, int(downloaded * 90 / max(total, 1))), message)
            if total and downloaded < total:
                raise ValueError("The download was interrupted. Please try again.")
            _emit(progress, 90, message)
            return dest_path
    raise ValueError("Google Drive download failed after multiple attempts.")


def download_file(url: str, dest_path: str, *, progress: ProgressCallback | None = None, message: str = "") -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "Oudex-Flow-Updater"})
    with urllib.request.urlopen(request, timeout=120) as response, open(dest_path, "wb") as output:
        total = int(response.headers.get("Content-Length") or 0)
        downloaded = 0
        while chunk := response.read(1024 * 1024):
            output.write(chunk)
            downloaded += len(chunk)
            _emit(progress, min(90, int(downloaded * 90 / total)) if total else None, message)
    if total and downloaded < total:
        raise ValueError("The download was interrupted. Please try again.")
    return dest_path


def _sqlite_file_is_valid(path: str | os.PathLike[str]) -> bool:
    try:
        with open(path, "rb") as handle:
            return handle.read(16) == b"SQLite format 3\0"
    except Exception:
        return False


def _extract_db_from_package(path: str | os.PathLike[str]) -> str:
    source = Path(path)
    if _sqlite_file_is_valid(source):
        return str(source)
    if not zipfile.is_zipfile(source):
        raise ValueError("Downloaded file is not a SQLite database or ZIP package.")
    temp_dir = Path(tempfile.mkdtemp(prefix="oudex_dossierflow_db_"))
    with zipfile.ZipFile(source, "r") as archive:
        candidates = [info for info in archive.infolist() if not info.is_dir() and info.filename.lower().endswith(".db")]
        if not candidates:
            raise ValueError("ZIP package does not contain a .db file.")
        candidates.sort(key=lambda item: int(item.file_size or 0), reverse=True)
        selected = candidates[0]
        extracted = temp_dir / Path(selected.filename).name
        with archive.open(selected, "r") as src, open(extracted, "wb") as dst:
            shutil.copyfileobj(src, dst)
    if not _sqlite_file_is_valid(extracted):
        raise ValueError("Extracted database is not a valid SQLite file.")
    return str(extracted)


def _download_path(filename: str) -> str:
    """Private temp path; directory parts in a manifest filename are ignored."""
    name = Path(filename.replace("\\", "/")).name or "download.bin"
    return str(Path(tempfile.mkdtemp(prefix="oudex_flow_update_")) / name)


def download_database_update(
    data_info: dict[str, Any],
    *,
    progress: ProgressCallback | None = None,
) -> str:
    file_id = str(data_info.get("drive_file_id") or "").strip()
    filename = str(data_info.get("filename") or "Oudex_DossierFlow.db").strip() or "Oudex_DossierFlow.db"
    temp_path = _download_path(filename)
    downloaded = download_drive_file(file_id, temp_path, progress=progress, message="Downloading database update...")
    expected_sha = str(data_info.get("sha256") or "").strip().lower()
    if expected_sha and sha256_file(downloaded) != expected_sha:
        raise ValueError("Downloaded database checksum does not match manifest sha256.")
    _emit(progress, 95, "Preparing database...")
    return _extract_db_from_package(downloaded)


def update_attachments(
    db_path: str | os.PathLike[str],
    files_info: dict[str, Any],
    *,
    progress: ProgressCallback | None = None,
) -> int:
    """Download the published documents, add them to those of this computer, and return how many are new."""
    downloaded = _download_path(str(files_info.get("filename") or attachments.FILENAME))
    try:
        download_drive_file(str(files_info.get("drive_file_id") or "").strip(), downloaded, progress=progress)
        expected_sha = str(files_info.get("sha256") or "").strip().lower()
        if expected_sha and sha256_file(downloaded) != expected_sha:
            raise ValueError("The downloaded documents do not match the sha256 of the manifest.")
        _emit(progress, 95, "")
        added = attachments.AttachmentStore(db_path).merge(downloaded, published=True)
    finally:
        shutil.rmtree(Path(downloaded).parent, ignore_errors=True)   # it can be large
    state = load_update_state(db_path)
    state["attachments_version_applied"] = str(files_info.get("version") or "").strip()
    save_update_state(db_path, state)
    return added


def download_program_update(
    app_info: dict[str, Any],
    *,
    progress: ProgressCallback | None = None,
) -> str:
    file_id = str(app_info.get("drive_file_id") or app_info.get("file_id") or "").strip()
    filename = str(app_info.get("filename") or f"{APP_TITLE} Setup.exe").strip() or f"{APP_TITLE} Setup.exe"
    temp_path = _download_path(filename)
    message = "Downloading program update..."
    if app_info.get("url"):
        if not app_info.get("sha256"):
            raise ValueError("The installer has no sha256 to check it with.")
        downloaded = download_file(str(app_info["url"]), temp_path, progress=progress, message=message)
    else:
        downloaded = download_drive_file(file_id, temp_path, progress=progress, message=message)
    expected_sha = str(app_info.get("sha256") or "").strip().lower()
    if expected_sha and sha256_file(downloaded) != expected_sha:
        raise ValueError("Downloaded installer checksum does not match manifest sha256.")
    with open(downloaded, "rb") as handle:
        if handle.read(2) != b"MZ":
            raise ValueError("Downloaded file is not a Windows installer.")
    _emit(progress, 100, "Program update ready.")
    return downloaded


def mark_app_version_installed(db_path: str | os.PathLike[str], app_info: dict[str, Any]) -> None:
    state = load_update_state(db_path)
    state["app_version_installed"] = str(app_info.get("version") or "").strip()
    state["app_filename_installed"] = str(app_info.get("filename") or "").strip()
    state["last_check"] = int(time.time())
    save_update_state(db_path, state)


def apply_downloaded_database(repo: Any, downloaded_db_path: str, data_info: dict[str, Any]) -> str:
    db_path = Path(repo.db_path)
    backup_dir = db_path.parent / "Backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    backup_path = backup_dir / f"Oudex_Flow_Backup_Before_Update_{stamp}.db"
    repo.backup_database(str(backup_path))
    repo.restore_database(downloaded_db_path)
    state = load_update_state(repo.db_path)
    state["data_version_applied"] = str(data_info.get("version") or "").strip()
    state["data_filename_applied"] = str(data_info.get("filename") or os.path.basename(downloaded_db_path)).strip()
    state["last_check"] = int(time.time())
    save_update_state(repo.db_path, state)
    return str(backup_path)
