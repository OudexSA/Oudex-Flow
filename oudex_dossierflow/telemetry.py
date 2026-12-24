from __future__ import annotations

import hashlib
import json
import os
import platform
import socket
import threading
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import drive_update
from .constants import APP_TITLE, APP_VERSION

_REMOTE_CONFIG_CACHE: dict[str, Any] = {"loaded_at": 0.0, "config": None}
_PENDING_FLUSH_LOCK = threading.Lock()
_STATE_LOCK = threading.RLock()
_POST_TIMEOUT_SECONDS = 25
_MAX_PENDING_EVENTS = 200


def telemetry_state_path(db_path: str | os.PathLike[str]) -> Path:
    return Path(db_path).resolve().parent / "telemetry_state.json"


def telemetry_settings_path(db_path: str | os.PathLike[str]) -> Path:
    return Path(db_path).resolve().parent / "telemetry_settings.json"


def load_telemetry_state(db_path: str | os.PathLike[str]) -> dict[str, Any]:
    path = telemetry_state_path(db_path)
    with _STATE_LOCK:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault("device_id", "")
    data.setdefault("last_heartbeat_at", 0)
    data.setdefault("last_event_at", 0)
    data.setdefault("last_session_started_at", 0)
    data.setdefault("pending_events", [])
    data.setdefault("last_error", "")
    data.setdefault("last_error_at", 0)
    return data


def save_telemetry_state(db_path: str | os.PathLike[str], state: dict[str, Any]) -> None:
    path = telemetry_state_path(db_path)
    with _STATE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            temp_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)


def device_id(db_path: str | os.PathLike[str]) -> str:
    with _STATE_LOCK:
        state = load_telemetry_state(db_path)
        value = str(state.get("device_id") or "").strip()
        if value:
            return value
        value = uuid.uuid4().hex
        state["device_id"] = value
        save_telemetry_state(db_path, state)
        return value


def load_telemetry_settings(db_path: str | os.PathLike[str]) -> dict[str, Any]:
    try:
        data = json.loads(telemetry_settings_path(db_path).read_text(encoding="utf-8"))
    except Exception:
        data = {}
    return data if isinstance(data, dict) else {}


def set_local_telemetry_enabled(db_path: str | os.PathLike[str], enabled: bool) -> None:
    path = telemetry_settings_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"enabled": bool(enabled)}, ensure_ascii=False, indent=2), encoding="utf-8")
    if not enabled:
        with _STATE_LOCK:
            state = load_telemetry_state(db_path)
            state["pending_events"] = []
            state["last_session_started_at"] = 0
            save_telemetry_state(db_path, state)


def _telemetry_config_from_manifest(manifest: dict[str, Any] | None) -> dict[str, Any]:
    info = dict((manifest or {}).get("telemetry") or {})
    webhook_url = str(info.get("webhook_url") or "").strip()
    token = str(info.get("token") or "").strip()
    try:
        heartbeat_interval_hours = max(1, int(info.get("heartbeat_interval_hours") or 12))
    except Exception:
        heartbeat_interval_hours = 12
    return {
        "enabled": bool(info.get("enabled", True)) and bool(webhook_url),
        "webhook_url": webhook_url,
        "token": token,
        "heartbeat_interval_hours": heartbeat_interval_hours,
    }


def _remote_telemetry_config(base_dir: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    now = time.time()
    cached_at = float(_REMOTE_CONFIG_CACHE.get("loaded_at") or 0.0)
    cached = _REMOTE_CONFIG_CACHE.get("config")
    if isinstance(cached, dict) and now - cached_at < 900:
        return dict(cached)
    try:
        address = drive_update.update_manifest_url(base_dir)
        config = _telemetry_config_from_manifest(drive_update.fetch_json(address, timeout=6)) if address else {}
    except Exception:
        config = {}
    _REMOTE_CONFIG_CACHE["loaded_at"] = now
    _REMOTE_CONFIG_CACHE["config"] = dict(config)
    return dict(config)


def telemetry_config(
    db_path: str | os.PathLike[str],
    *,
    base_dir: str | os.PathLike[str] | None = None,
    allow_remote: bool = True,
) -> dict[str, Any]:
    settings = load_telemetry_settings(db_path)
    user_choice = settings.get("enabled")
    if user_choice is False:
        return {"enabled": False, "disabled_by_user": True, "source": "user"}

    local_config = _telemetry_config_from_manifest(drive_update.load_local_update_config(base_dir))
    if local_config.get("enabled"):
        local_config["source"] = "local"
        return local_config

    if allow_remote:
        remote_config = _remote_telemetry_config(base_dir)
        if remote_config.get("enabled"):
            remote_config["source"] = "remote"
            return remote_config

    return local_config


def telemetry_status(db_path: str | os.PathLike[str], *, allow_remote: bool = True) -> dict[str, Any]:
    config = telemetry_config(db_path, allow_remote=allow_remote)
    return {
        "enabled": bool(config.get("enabled")),
        "source": str(config.get("source") or ""),
        "device_id": device_id(db_path),
        "disabled_by_user": bool(config.get("disabled_by_user")),
    }


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _display_date_time(value: str) -> tuple[str, str]:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except Exception:
        parsed = datetime.now(timezone.utc)
    return parsed.strftime("%d/%m/%Y"), parsed.strftime("%H:%M:%S")


def _action_label(event: str) -> str:
    labels = {
        "app_opened": "Ouverture",
        "heartbeat": "Heartbeat",
        "app_closed": "Fermeture",
        "update_available": "Mise a jour disponible",
        "program_update_started": "Mise a jour programme lancee",
        "database_update_applied": "Mise a jour base appliquee",
    }
    return labels.get(str(event or "").strip(), str(event or "Action").strip() or "Action")


def _event_id(payload: dict[str, Any]) -> str:
    existing = str(payload.get("event_id") or "").strip()
    if existing:
        return existing
    identity = {
        "product": payload.get("product"),
        "device_id": payload.get("device_id"),
        "event_time_utc": payload.get("event_time_utc"),
        "event": payload.get("event"),
        "update_scope": payload.get("update_scope"),
        "target_version": payload.get("target_version"),
        "session_duration_sec": payload.get("session_duration_sec"),
        "app_version": payload.get("app_version"),
    }
    digest = hashlib.sha256(
        json.dumps(identity, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    return f"oudex-flow-{digest[:32]}"


def _with_display_columns(payload: dict[str, Any]) -> dict[str, Any]:
    body = dict(payload)
    body["event_id"] = _event_id(body)
    date_text, hour_text = _display_date_time(str(body.get("event_time_utc") or ""))
    event = str(body.get("event") or "")
    body.update(
        {
            "Appareil": str(body.get("machine_name") or body.get("device_id") or ""),
            "Date": date_text,
            "Heure": hour_text,
            "Action": _action_label(event),
            "Version": str(body.get("app_version") or ""),
            "Fichier DB Complet": str(body.get("data_full_filename") or ""),
            "Fichier DB - only": str(body.get("data_db_only_filename") or ""),
            "Fichier DB - 7 jours": str(body.get("data_recent_filename") or ""),
            "Duree session": str(body.get("session_duration_text") or ""),
        }
    )
    return body


def _dedupe_pending(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        body = _with_display_columns(dict(item or {}))
        key = str(body.get("event_id") or "")
        if key in seen:
            continue
        seen.add(key)
        result.append(body)
    return result


def _record_send_failure(db_path: str | os.PathLike[str], context: str, exc: BaseException | str) -> None:
    with _STATE_LOCK:
        state = load_telemetry_state(db_path)
        state["last_error"] = f"{context}: {str(exc or 'unknown telemetry failure')}"[:1000]
        state["last_error_at"] = int(time.time())
        save_telemetry_state(db_path, state)


def _mark_send_success(db_path: str | os.PathLike[str], *, heartbeat: bool = False) -> None:
    with _STATE_LOCK:
        state = load_telemetry_state(db_path)
        state["last_event_at"] = int(time.time())
        state["last_error"] = ""
        state["last_error_at"] = 0
        if heartbeat:
            state["last_heartbeat_at"] = int(time.time())
        save_telemetry_state(db_path, state)


def _base_payload(db_path: str | os.PathLike[str]) -> dict[str, Any]:
    state = drive_update.load_update_state(db_path)
    return {
        "product": APP_TITLE,
        "event_time_utc": _utc_now(),
        "device_id": device_id(db_path),
        "app_version": APP_VERSION,
        "data_version_full": "",
        "data_version_db_only": str(state.get("data_version_applied") or ""),
        "data_version_recent": "",
        "data_full_filename": "",
        "data_db_only_filename": str(state.get("data_filename_applied") or ""),
        "data_recent_filename": "",
        "app_version_installed": str(state.get("app_version_installed") or ""),
        "app_filename_installed": str(state.get("app_filename_installed") or ""),
        "db_file_name": Path(db_path).name,
        "machine_name": socket.gethostname(),
        "windows_user": os.getenv("USERNAME") or os.getenv("USER") or "",
        "os_name": platform.platform(),
        "python_frozen": bool(getattr(__import__("sys"), "frozen", False)),
    }


def _post_payload(db_path: str | os.PathLike[str], payload: dict[str, Any]) -> bool:
    config = telemetry_config(db_path, allow_remote=True)
    if not config.get("enabled"):
        return False

    body = _with_display_columns(payload)
    token = str(config.get("token") or "").strip()
    if token:
        body["token"] = token
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        str(config.get("webhook_url") or ""),
        data=data,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "Oudex-Flow-Telemetry/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=_POST_TIMEOUT_SECONDS) as response:
        raw = response.read()
    response_text = raw.decode("utf-8", errors="replace").strip() if raw else ""
    if not response_text:
        raise RuntimeError("Telemetry webhook returned an empty response.")
    if response_text.lstrip().lower().startswith(("<html", "<!doctype html")):
        raise RuntimeError("Telemetry webhook returned HTML instead of JSON.")
    try:
        result = json.loads(response_text)
    except Exception as exc:
        raise RuntimeError("Telemetry webhook returned invalid JSON.") from exc
    if not isinstance(result, dict) or result.get("ok") is not True:
        error = result.get("error") if isinstance(result, dict) else "invalid response"
        raise RuntimeError(str(error or "Telemetry webhook refused the event."))
    return True


def _enqueue_pending_event(db_path: str | os.PathLike[str], payload: dict[str, Any]) -> None:
    with _STATE_LOCK:
        state = load_telemetry_state(db_path)
        pending = state.get("pending_events")
        if not isinstance(pending, list):
            pending = []
        pending.append(_with_display_columns(payload))
        state["pending_events"] = _dedupe_pending(pending)[-_MAX_PENDING_EVENTS:]
        save_telemetry_state(db_path, state)


def _send_async(
    db_path: str | os.PathLike[str],
    payload: dict[str, Any],
    *,
    heartbeat: bool = False,
) -> None:
    db_path_text = str(db_path)

    def _runner() -> None:
        try:
            ok = _post_payload(db_path_text, payload)
        except Exception as exc:
            _record_send_failure(db_path_text, "async_send", exc)
            ok = False
        if not ok:
            if load_telemetry_settings(db_path_text).get("enabled") is not False:
                _enqueue_pending_event(db_path_text, payload)
            return
        _mark_send_success(db_path_text, heartbeat=heartbeat)

    threading.Thread(target=_runner, name="oudex-flow-telemetry", daemon=True).start()


def flush_pending_events_async(db_path: str | os.PathLike[str]) -> None:
    db_path_text = str(db_path)

    def _runner() -> None:
        if not _PENDING_FLUSH_LOCK.acquire(blocking=False):
            return
        try:
            with _STATE_LOCK:
                state = load_telemetry_state(db_path_text)
                pending = state.get("pending_events")
            if not isinstance(pending, list) or not pending:
                return
            snapshot = _dedupe_pending(pending)
            successful_ids: set[str] = set()
            failed: list[dict[str, Any]] = []
            for item in snapshot:
                try:
                    ok = _post_payload(db_path_text, dict(item or {}))
                except Exception as exc:
                    _record_send_failure(db_path_text, "pending_flush", exc)
                    ok = False
                event_key = str(item.get("event_id") or _event_id(item))
                if ok:
                    successful_ids.add(event_key)
                else:
                    failed.append(dict(item or {}))
            with _STATE_LOCK:
                state = load_telemetry_state(db_path_text)
                if load_telemetry_settings(db_path_text).get("enabled") is False:
                    state["pending_events"] = []
                    save_telemetry_state(db_path_text, state)
                    return
                current = state.get("pending_events")
                if not isinstance(current, list):
                    current = []
                current = [
                    item for item in _dedupe_pending(current)
                    if str(item.get("event_id") or _event_id(item)) not in successful_ids
                ]
                state["pending_events"] = _dedupe_pending(failed + current)[-_MAX_PENDING_EVENTS:]
                if successful_ids:
                    state["last_event_at"] = int(time.time())
                if not state["pending_events"]:
                    state["last_error"] = ""
                    state["last_error_at"] = 0
                save_telemetry_state(db_path_text, state)
        finally:
            _PENDING_FLUSH_LOCK.release()

    threading.Thread(target=_runner, name="oudex-flow-telemetry-pending", daemon=True).start()


def queue_startup_heartbeat(db_path: str | os.PathLike[str]) -> bool:
    if not telemetry_config(db_path, allow_remote=True).get("enabled"):
        return False
    with _STATE_LOCK:
        state = load_telemetry_state(db_path)
        state["last_session_started_at"] = int(time.time())
        save_telemetry_state(db_path, state)
    flush_pending_events_async(db_path)
    payload = _base_payload(db_path)
    payload["event"] = "app_opened"
    payload["session_started_at_utc"] = _utc_now()
    _send_async(db_path, payload, heartbeat=True)
    return True


def queue_heartbeat_if_due(db_path: str | os.PathLike[str]) -> bool:
    config = telemetry_config(db_path, allow_remote=True)
    if not config.get("enabled"):
        return False
    interval_sec = int(config.get("heartbeat_interval_hours") or 12) * 3600
    state = load_telemetry_state(db_path)
    last_heartbeat_at = int(state.get("last_heartbeat_at") or 0)
    if last_heartbeat_at and int(time.time()) - last_heartbeat_at < interval_sec:
        return False
    payload = _base_payload(db_path)
    payload["event"] = "heartbeat"
    _send_async(db_path, payload, heartbeat=True)
    return True


def queue_update_event(db_path: str | os.PathLike[str], event: str, **extra: Any) -> bool:
    if not telemetry_config(db_path, allow_remote=True).get("enabled"):
        return False
    flush_pending_events_async(db_path)
    payload = _base_payload(db_path)
    payload["event"] = str(event or "update_event").strip() or "update_event"
    payload.update(extra)
    _send_async(db_path, payload)
    return True


def send_event_sync(db_path: str | os.PathLike[str], event: str, **extra: Any) -> tuple[bool, str]:
    if not telemetry_config(db_path, allow_remote=True).get("enabled"):
        return False, "Telemetry is not configured."
    payload = _base_payload(db_path)
    payload["event"] = str(event or "manual_event").strip() or "manual_event"
    payload.update(extra)
    try:
        ok = _post_payload(db_path, payload)
    except Exception as exc:
        _record_send_failure(db_path, "sync_send", exc)
        _enqueue_pending_event(db_path, payload)
        return False, f"{type(exc).__name__}: {exc}"
    if ok:
        _mark_send_success(db_path)
        return True, ""
    _enqueue_pending_event(db_path, payload)
    return False, "Telemetry webhook refused the event."


def _format_session_duration(seconds: int) -> str:
    total = max(0, int(seconds or 0))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    parts: list[str] = []
    if hours:
        parts.append(f"{hours}h")
    if minutes or hours:
        parts.append(f"{minutes:02d}m" if hours else f"{minutes}m")
    parts.append(f"{secs:02d}s" if hours or minutes else f"{secs}s")
    return " ".join(parts)


def send_shutdown_event(db_path: str | os.PathLike[str]) -> bool:
    config = telemetry_config(db_path, allow_remote=False)
    cached = _REMOTE_CONFIG_CACHE.get("config")
    cached_enabled = isinstance(cached, dict) and bool(cached.get("enabled"))
    if config.get("disabled_by_user") or (not config.get("enabled") and not cached_enabled):
        return False
    with _STATE_LOCK:
        state = load_telemetry_state(db_path)
        started_at = int(state.get("last_session_started_at") or 0)
    duration_sec = max(0, int(time.time()) - started_at) if started_at else 0
    payload = _base_payload(db_path)
    payload["event"] = "app_closed"
    payload["session_duration_sec"] = duration_sec
    payload["session_duration_text"] = _format_session_duration(duration_sec)
    with _STATE_LOCK:
        state = load_telemetry_state(db_path)
        pending = state.get("pending_events")
        if not isinstance(pending, list):
            pending = []
        pending.append(_with_display_columns(payload))
        state["pending_events"] = _dedupe_pending(pending)[-_MAX_PENDING_EVENTS:]
        state["last_session_started_at"] = 0
        save_telemetry_state(db_path, state)
    return True
