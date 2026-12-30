"""
SQLite storage and secrets.env management for the Camply Web Portal.
"""

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Generator, List, Optional

from web.config import (
    DB_PATH,
    DEFAULT_SETTINGS,
    SECRET_KEYS,
    SECRETS_ENV_PATH,
    ensure_directories,
)

JSON_FIELDS = {
    "campground_ids",
    "rec_area_ids",
    "campsite_ids",
    "days_of_week",
    "notifications",
    "ha_notify_services",
}

BOOL_FIELDS = {
    "weekends_only",
    "continuous",
    "search_forever",
    "notify_first_try",
    "offline_search",
    "debug",
    "enabled",
    "archived",
    "auto_expire",
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", name.strip().lower()).strip("_")
    return slug or "search"


@contextmanager
def get_conn() -> Generator[sqlite3.Connection, None, None]:
    ensure_directories()
    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Create tables if needed and seed default settings."""
    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS searches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                provider TEXT NOT NULL DEFAULT 'RecreationDotGov',
                campground_ids TEXT NOT NULL DEFAULT '[]',
                rec_area_ids TEXT NOT NULL DEFAULT '[]',
                campsite_ids TEXT NOT NULL DEFAULT '[]',
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                nights INTEGER NOT NULL DEFAULT 2,
                weekends_only INTEGER NOT NULL DEFAULT 0,
                days_of_week TEXT NOT NULL DEFAULT '[]',
                equipment_type TEXT NOT NULL DEFAULT 'Trailer',
                equipment_length INTEGER NOT NULL DEFAULT 25,
                continuous INTEGER NOT NULL DEFAULT 1,
                search_forever INTEGER NOT NULL DEFAULT 1,
                polling_interval INTEGER NOT NULL DEFAULT 10,
                notify_first_try INTEGER NOT NULL DEFAULT 1,
                offline_search INTEGER NOT NULL DEFAULT 1,
                notifications TEXT NOT NULL DEFAULT '["homeassistant","email"]',
                ha_notify_services TEXT NOT NULL DEFAULT '[]',
                ha_grouped_alerts INTEGER,
                email_to TEXT NOT NULL DEFAULT '',
                realert_hours INTEGER NOT NULL DEFAULT 0,
                quiet_hours_override TEXT NOT NULL DEFAULT 'default',
                auto_expire INTEGER NOT NULL DEFAULT 1,
                debug INTEGER NOT NULL DEFAULT 0,
                enabled INTEGER NOT NULL DEFAULT 0,
                archived INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                last_alert_reset_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS campground_cache (
                cache_key TEXT PRIMARY KEY,
                payload TEXT NOT NULL,
                fetched_at REAL NOT NULL
            )
            """
        )
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (key, json.dumps(value)),
            )


def _row_to_search(row: sqlite3.Row) -> Dict[str, Any]:
    data = dict(row)
    for field in JSON_FIELDS:
        raw = data.get(field)
        try:
            data[field] = json.loads(raw) if raw else []
        except (TypeError, json.JSONDecodeError):
            data[field] = []
    for field in BOOL_FIELDS:
        data[field] = bool(data.get(field, 0))
    if data.get("ha_grouped_alerts") is not None:
        data["ha_grouped_alerts"] = bool(data["ha_grouped_alerts"])
    return data


def _unique_slug(conn: sqlite3.Connection, base: str, exclude_id: Optional[int] = None) -> str:
    candidate = slugify(base)
    idx = 2
    while True:
        if exclude_id is not None:
            row = conn.execute(
                "SELECT id FROM searches WHERE slug = ? AND id != ?",
                (candidate, exclude_id),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT id FROM searches WHERE slug = ?",
                (candidate,),
            ).fetchone()
        if not row:
            return candidate
        candidate = f"{slugify(base)}_{idx}"
        idx += 1


def list_searches(include_archived: bool = True) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        if include_archived:
            rows = conn.execute(
                "SELECT * FROM searches ORDER BY archived ASC, enabled DESC, name ASC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM searches WHERE archived = 0 ORDER BY enabled DESC, name ASC"
            ).fetchall()
        return [_row_to_search(r) for r in rows]


def get_search(search_id: int) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM searches WHERE id = ?", (search_id,)).fetchone()
        return _row_to_search(row) if row else None


def get_search_by_slug(slug: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM searches WHERE slug = ?", (slug,)).fetchone()
        return _row_to_search(row) if row else None


def _normalize_search_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    int_lists = {}
    for field in ("campground_ids", "rec_area_ids", "campsite_ids"):
        raw = payload.get(field, [])
        if isinstance(raw, str):
            raw = [x.strip() for x in re.split(r"[,\s]+", raw) if x.strip()]
        int_lists[field] = [int(x) for x in raw if str(x).strip().isdigit()]

    days = payload.get("days_of_week", [])
    if isinstance(days, str):
        days = [d.strip() for d in days.split(",") if d.strip()]

    notifs = payload.get("notifications", ["homeassistant"])
    if isinstance(notifs, str):
        notifs = [n.strip().lower() for n in notifs.split(",") if n.strip()]
    notifs = [n.strip().lower() for n in notifs if n.strip()] or ["silent"]

    ha_services = payload.get("ha_notify_services", [])
    if isinstance(ha_services, str):
        ha_services = [s.strip() for s in ha_services.split(",") if s.strip()]

    ha_grouped = payload.get("ha_grouped_alerts")
    if ha_grouped is None or ha_grouped == "":
        ha_grouped_val: Optional[int] = None
    else:
        ha_grouped_val = 1 if bool(ha_grouped) else 0

    polling = max(5, int(payload.get("polling_interval") or 10))
    nights = max(1, int(payload.get("nights") or 2))
    eq_len = max(0, int(payload.get("equipment_length") or 0))
    realert = max(0, int(payload.get("realert_hours") or 0))

    return {
        "name": str(payload.get("name", "")).strip(),
        "provider": str(payload.get("provider", "RecreationDotGov")).strip(),
        "campground_ids": json.dumps(int_lists["campground_ids"]),
        "rec_area_ids": json.dumps(int_lists["rec_area_ids"]),
        "campsite_ids": json.dumps(int_lists["campsite_ids"]),
        "start_date": str(payload.get("start_date", "")).strip(),
        "end_date": str(payload.get("end_date", "")).strip(),
        "nights": nights,
        "weekends_only": 1 if payload.get("weekends_only") else 0,
        "days_of_week": json.dumps(days),
        "equipment_type": str(payload.get("equipment_type", "")).strip(),
        "equipment_length": eq_len,
        "continuous": 1 if payload.get("continuous", True) else 0,
        "search_forever": 1 if payload.get("search_forever", True) else 0,
        "polling_interval": polling,
        "notify_first_try": 1 if payload.get("notify_first_try", True) else 0,
        "offline_search": 1 if payload.get("offline_search", True) else 0,
        "notifications": json.dumps(notifs),
        "ha_notify_services": json.dumps(ha_services),
        "ha_grouped_alerts": ha_grouped_val,
        "email_to": str(payload.get("email_to", "")).strip(),
        "realert_hours": realert,
        "quiet_hours_override": str(payload.get("quiet_hours_override", "default")).strip() or "default",
        "auto_expire": 1 if payload.get("auto_expire", True) else 0,
        "debug": 1 if payload.get("debug", False) else 0,
        "enabled": 1 if payload.get("enabled", False) else 0,
        "archived": 1 if payload.get("archived", False) else 0,
        "notes": str(payload.get("notes", "")).strip(),
    }


def create_search(payload: Dict[str, Any], preferred_slug: Optional[str] = None) -> Dict[str, Any]:
    norm = _normalize_search_payload(payload)
    if not norm["name"]:
        raise ValueError("Search name is required.")
    if not norm["start_date"] or not norm["end_date"]:
        raise ValueError("Start date and end date are required.")
    now = utc_now_iso()
    with get_conn() as conn:
        slug = _unique_slug(conn, preferred_slug or norm["name"])
        cur = conn.execute(
            """
            INSERT INTO searches (
                slug, name, provider, campground_ids, rec_area_ids, campsite_ids,
                start_date, end_date, nights, weekends_only, days_of_week,
                equipment_type, equipment_length, continuous, search_forever,
                polling_interval, notify_first_try, offline_search, notifications,
                ha_notify_services, ha_grouped_alerts, email_to, realert_hours,
                quiet_hours_override, auto_expire, debug, enabled, archived,
                notes, last_alert_reset_at, created_at, updated_at
            ) VALUES (
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?
            )
            """,
            (
                slug,
                norm["name"],
                norm["provider"],
                norm["campground_ids"],
                norm["rec_area_ids"],
                norm["campsite_ids"],
                norm["start_date"],
                norm["end_date"],
                norm["nights"],
                norm["weekends_only"],
                norm["days_of_week"],
                norm["equipment_type"],
                norm["equipment_length"],
                norm["continuous"],
                norm["search_forever"],
                norm["polling_interval"],
                norm["notify_first_try"],
                norm["offline_search"],
                norm["notifications"],
                norm["ha_notify_services"],
                norm["ha_grouped_alerts"],
                norm["email_to"],
                norm["realert_hours"],
                norm["quiet_hours_override"],
                norm["auto_expire"],
                norm["debug"],
                norm["enabled"],
                norm["archived"],
                norm["notes"],
                now,
                now,
                now,
            ),
        )
        row = conn.execute("SELECT * FROM searches WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_search(row)


def update_search(search_id: int, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    existing = get_search(search_id)
    if not existing:
        return None
    merged = {**existing, **payload}
    norm = _normalize_search_payload(merged)
    if not norm["name"]:
        raise ValueError("Search name is required.")
    now = utc_now_iso()
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE searches SET
                name=?, provider=?, campground_ids=?, rec_area_ids=?, campsite_ids=?,
                start_date=?, end_date=?, nights=?, weekends_only=?, days_of_week=?,
                equipment_type=?, equipment_length=?, continuous=?, search_forever=?,
                polling_interval=?, notify_first_try=?, offline_search=?, notifications=?,
                ha_notify_services=?, ha_grouped_alerts=?, email_to=?, realert_hours=?,
                quiet_hours_override=?, auto_expire=?, debug=?, enabled=?, archived=?,
                notes=?, updated_at=?
            WHERE id=?
            """,
            (
                norm["name"],
                norm["provider"],
                norm["campground_ids"],
                norm["rec_area_ids"],
                norm["campsite_ids"],
                norm["start_date"],
                norm["end_date"],
                norm["nights"],
                norm["weekends_only"],
                norm["days_of_week"],
                norm["equipment_type"],
                norm["equipment_length"],
                norm["continuous"],
                norm["search_forever"],
                norm["polling_interval"],
                norm["notify_first_try"],
                norm["offline_search"],
                norm["notifications"],
                norm["ha_notify_services"],
                norm["ha_grouped_alerts"],
                norm["email_to"],
                norm["realert_hours"],
                norm["quiet_hours_override"],
                norm["auto_expire"],
                norm["debug"],
                norm["enabled"],
                norm["archived"],
                norm["notes"],
                now,
                search_id,
            ),
        )
        row = conn.execute("SELECT * FROM searches WHERE id = ?", (search_id,)).fetchone()
        return _row_to_search(row)


def set_search_enabled(search_id: int, enabled: bool) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE searches SET enabled=?, updated_at=? WHERE id=?",
            (1 if enabled else 0, utc_now_iso(), search_id),
        )


def set_search_alert_reset_at(search_id: int, ts: Optional[str] = None) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE searches SET last_alert_reset_at=?, updated_at=? WHERE id=?",
            (ts or utc_now_iso(), utc_now_iso(), search_id),
        )


def delete_search(search_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM searches WHERE id = ?", (search_id,))
        return cur.rowcount > 0


def get_settings() -> Dict[str, Any]:
    result = dict(DEFAULT_SETTINGS)
    with get_conn() as conn:
        for row in conn.execute("SELECT key, value FROM settings"):
            try:
                result[row["key"]] = json.loads(row["value"])
            except (TypeError, json.JSONDecodeError):
                result[row["key"]] = row["value"]
    return result


def update_settings(updates: Dict[str, Any]) -> Dict[str, Any]:
    with get_conn() as conn:
        for key, value in updates.items():
            if key not in DEFAULT_SETTINGS:
                continue
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)),
            )
    return get_settings()


def load_secrets() -> Dict[str, str]:
    """Read key=value secrets from secrets.env (plus env fallback)."""
    secrets: Dict[str, str] = {}
    if SECRETS_ENV_PATH.exists():
        for raw_line in SECRETS_ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                secrets[key] = val
    for key in SECRET_KEYS:
        if not secrets.get(key) and os.getenv(key):
            secrets[key] = os.getenv(key, "")
    return secrets


def save_secrets(updates: Dict[str, str]) -> None:
    """Merge updates into secrets.env with 0600 permissions (blank keeps existing unless explicit)."""
    ensure_directories()
    current = load_secrets()
    for key, val in updates.items():
        if key not in SECRET_KEYS:
            continue
        if val is None:
            continue
        cleaned = str(val).strip()
        if cleaned == "__CLEAR__":
            current.pop(key, None)
        elif cleaned != "":
            current[key] = cleaned

    lines = [
        "# Camply Web Portal secrets (do not commit to git)",
    ]
    for key in sorted(current.keys()):
        val = current[key].replace("\n", "")
        escaped = val.replace("\\", "\\\\").replace('"', '\\"')
        lines.append(f'{key}="{escaped}"')
    tmp_path = SECRETS_ENV_PATH.with_suffix(".env.tmp")
    tmp_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(tmp_path, 0o600)
    os.replace(tmp_path, SECRETS_ENV_PATH)


def get_public_secrets_status() -> Dict[str, bool]:
    secrets = load_secrets()
    return {f"has_{key.lower()}": bool(secrets.get(key)) for key in SECRET_KEYS}


def get_cached_campground(cache_key: str, max_age_seconds: int = 7 * 86400) -> Optional[Dict[str, Any]]:
    import time

    with get_conn() as conn:
        row = conn.execute(
            "SELECT payload, fetched_at FROM campground_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
    if not row:
        return None
    if (time.time() - float(row["fetched_at"])) > max_age_seconds:
        return None
    try:
        return json.loads(row["payload"])
    except (TypeError, json.JSONDecodeError):
        return None


def set_cached_campground(cache_key: str, payload: Dict[str, Any]) -> None:
    import time

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO campground_cache (cache_key, payload, fetched_at) VALUES (?, ?, ?) "
            "ON CONFLICT(cache_key) DO UPDATE SET payload=excluded.payload, fetched_at=excluded.fetched_at",
            (cache_key, json.dumps(payload), time.time()),
        )
