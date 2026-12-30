"""
Async subprocess supervisor for continuous camply searches.
"""

import asyncio
import datetime
import json
import logging
import os
import re
import signal
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from web.config import CAMPLY_BIN, LOGS_DIR, MAX_LOG_BYTES, STATE_DIR, ensure_directories
from web.db import (
    get_search,
    get_settings,
    list_searches,
    load_secrets,
    set_search_alert_reset_at,
    set_search_enabled,
)

logger = logging.getLogger(__name__)

_TIMESTAMP_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]")
_POLL_MARKERS = (
    "Searching across ",
    "total sites found in month",
    "Reservable Campsites Matching",
)


def state_file_for(slug: str) -> Path:
    return STATE_DIR / f"{slug}_found.json"


def log_file_for(slug: str) -> Path:
    return LOGS_DIR / f"{slug}.log"


def read_found_sites(slug: str) -> List[Dict[str, Any]]:
    path = state_file_for(slug)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            return []
    except (OSError, json.JSONDecodeError):
        return []

    simplified: List[Dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        attrs = item.get("campsite_attributes") or []
        max_len = ""
        driveway_entry = ""
        for attr in attrs:
            if not isinstance(attr, dict):
                continue
            aname = attr.get("attribute_name")
            aval = str(attr.get("attribute_value") or "").strip()
            if aname in ("Max Vehicle Length", "Driveway Length") and aval and not max_len:
                max_len = aval
            elif aname == "Driveway Entry" and aval:
                driveway_entry = aval
        simplified.append(
            {
                "campsite_id": item.get("campsite_id"),
                "site_name": item.get("campsite_site_name"),
                "loop_name": item.get("campsite_loop_name"),
                "facility_name": item.get("facility_name"),
                "recreation_area": item.get("recreation_area"),
                "booking_date": str(item.get("booking_date") or "")[:10],
                "booking_end_date": str(item.get("booking_end_date") or "")[:10],
                "booking_nights": item.get("booking_nights"),
                "campsite_type": item.get("campsite_type"),
                "max_length": max_len,
                "driveway_entry": driveway_entry,
                "booking_url": item.get("booking_url") or "",
            }
        )
    simplified.sort(key=lambda s: (s["booking_date"], str(s["site_name"] or "")))
    return simplified


def is_search_expired(search: Dict[str, Any]) -> bool:
    end_str = str(search.get("end_date") or "").strip()
    if not end_str:
        return False
    try:
        end_dt = datetime.date.fromisoformat(end_str)
        return end_dt < datetime.date.today()
    except ValueError:
        return False


def _rotate_log_if_needed(path: Path) -> None:
    try:
        if path.exists() and path.stat().st_size >= MAX_LOG_BYTES:
            backup = path.with_suffix(".log.1")
            if backup.exists():
                backup.unlink()
            path.replace(backup)
    except OSError as exc:
        logger.warning("Failed to rotate log %s: %s", path, exc)


def build_camply_command(search: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> List[str]:
    cfg = settings if settings is not None else get_settings()
    cmd: List[str] = [CAMPLY_BIN]
    if search.get("debug"):
        cmd.append("--debug")
    cmd.extend(
        [
            "campsites",
            "--provider",
            search["provider"],
            "--start-date",
            search["start_date"],
            "--end-date",
            search["end_date"],
            "--nights",
            str(search["nights"]),
        ]
    )
    for cg_id in search.get("campground_ids") or []:
        cmd.extend(["--campground", str(cg_id)])
    for ra_id in search.get("rec_area_ids") or []:
        cmd.extend(["--rec-area", str(ra_id)])
    for cs_id in search.get("campsite_ids") or []:
        cmd.extend(["--campsite", str(cs_id)])
    if search.get("weekends_only"):
        cmd.append("--weekends")
    for day_name in search.get("days_of_week") or []:
        cmd.extend(["--day", str(day_name)])
    eq_type = str(search.get("equipment_type") or "").strip()
    if eq_type:
        cmd.extend(["--equipment", eq_type, str(search.get("equipment_length") or 0)])
    if search.get("continuous", True) or search.get("search_forever", True):
        polling = max(5, int(search.get("polling_interval") or cfg.get("default_polling_interval") or 10))
        cmd.extend(["--continuous", "--polling-interval", str(polling)])
    if search.get("search_forever", True):
        cmd.append("--search-forever")
    if cfg.get("global_notify_first_try", True):
        cmd.append("--notify-first-try")

    notifs = [str(n).lower() for n in (cfg.get("default_notifications") or []) if str(n).strip()]
    if "silent" not in notifs:
        notifs = ["silent"] + notifs
    for notif in notifs:
        cmd.extend(["--notifications", notif])

    if cfg.get("global_offline_search", True):
        cmd.extend(
            [
                "--offline-search",
                "--offline-search-path",
                str(state_file_for(search["slug"])),
            ]
        )
    return cmd


def build_camply_env(search: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    cfg = settings if settings is not None else get_settings()
    secrets = load_secrets()
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["CAMPLY_LOG_HANDLER"] = "PYTHON"

    # Global Home Assistant settings
    env["HA_URL"] = str(cfg.get("ha_url") or "")
    env["HA_VERIFY_SSL"] = "true" if cfg.get("ha_verify_ssl", True) else "false"
    env["HA_TITLE_PREFIX"] = str(cfg.get("ha_title_prefix") or "CampScout")
    if secrets.get("HA_TOKEN"):
        env["HA_TOKEN"] = secrets["HA_TOKEN"]
    env["HA_NOTIFY_SERVICES"] = str(cfg.get("ha_default_services") or "notify")
    env["HA_GROUPED_ALERTS"] = "true" if cfg.get("ha_grouped_alerts", True) else "false"
    env["HA_MOBILE_PRIORITY"] = str(cfg.get("ha_mobile_priority") or "high")
    env["HA_MOBILE_STICKY"] = "true" if cfg.get("ha_mobile_sticky", True) else "false"
    env["HA_MOBILE_CHANNEL"] = str(cfg.get("ha_mobile_channel") or "CampScout")
    env["HA_ACTION_BUTTONS"] = "true" if cfg.get("ha_action_buttons", True) else "false"
    env["HA_FIRE_EVENT"] = "true" if cfg.get("ha_fire_event", False) else "false"
    env["HA_PORTAL_URL"] = str(cfg.get("portal_base_url") or "http://camp.internal")

    # Global Email SMTP settings
    env["EMAIL_SMTP_SERVER"] = str(cfg.get("email_smtp_server") or "smtp.gmail.com")
    smtp_port = int(cfg.get("email_smtp_port") or 465)
    env["EMAIL_SMTP_PORT"] = str(smtp_port)
    use_starttls = bool(cfg.get("email_use_starttls", False)) or smtp_port == 587
    env["EMAIL_USE_STARTTLS"] = "true" if use_starttls else "false"
    if cfg.get("email_username"):
        env["EMAIL_USERNAME"] = str(cfg["email_username"])
    if cfg.get("email_from_address") or cfg.get("email_username"):
        env["EMAIL_FROM_ADDRESS"] = str(
            cfg.get("email_from_address") or cfg.get("email_username")
        )
    env["EMAIL_SUBJECT_LINE"] = str(cfg.get("email_subject_line") or "CampScout Notification")
    env["EMAIL_TITLE_PREFIX"] = str(cfg.get("email_title_prefix") or "CampScout")
    env["EMAIL_PRIORITY"] = str(cfg.get("email_priority") or "high")
    env["EMAIL_ACTION_BUTTONS"] = "true" if cfg.get("email_action_buttons", True) else "false"
    env["EMAIL_GROUPED_ALERTS"] = "true" if cfg.get("email_grouped_alerts", True) else "false"
    env["EMAIL_HTML"] = "true" if cfg.get("email_html_format", True) else "false"
    email_to = str(cfg.get("email_default_to") or "").strip()
    if email_to:
        env["EMAIL_TO_ADDRESS"] = email_to
    if secrets.get("EMAIL_PASSWORD"):
        env["EMAIL_PASSWORD"] = secrets["EMAIL_PASSWORD"]

    # Optional extra notification backends
    for key in ("PUSHOVER_PUSH_TOKEN", "PUSHOVER_PUSH_USER", "NTFY_TOPIC", "WEBHOOK_URL", "WEBHOOK_HEADERS"):
        if secrets.get(key):
            env[key] = secrets[key]

    # Global quiet hours
    if bool(cfg.get("quiet_hours_enabled", False)):
        env["CAMPLY_QUIET_HOURS_START"] = str(cfg.get("quiet_hours_start") or "22:00")
        env["CAMPLY_QUIET_HOURS_END"] = str(cfg.get("quiet_hours_end") or "07:00")
    else:
        env.pop("CAMPLY_QUIET_HOURS_START", None)
        env.pop("CAMPLY_QUIET_HOURS_END", None)

    return env


@dataclass
class WorkerRuntime:
    search_id: int
    slug: str
    status: str = "stopped"  # running, stopped, error, expired
    pid: Optional[int] = None
    started_at: Optional[str] = None
    last_poll_at: Optional[str] = None
    last_exit_code: Optional[int] = None
    last_error: str = ""
    retries: int = 0
    process: Optional[asyncio.subprocess.Process] = None
    task: Optional[asyncio.Task] = None
    stopping: bool = False
    subscribers: List[asyncio.Queue] = field(default_factory=list)


class ProcessManager:
    def __init__(self) -> None:
        self.workers: Dict[int, WorkerRuntime] = {}
        self._monitor_task: Optional[asyncio.Task] = None
        self._shutting_down = False
        ensure_directories()

    def _get_or_create_worker(self, search: Dict[str, Any]) -> WorkerRuntime:
        sid = int(search["id"])
        worker = self.workers.get(sid)
        if not worker:
            worker = WorkerRuntime(search_id=sid, slug=search["slug"])
            self.workers[sid] = worker
        else:
            worker.slug = search["slug"]
        return worker

    def get_status(self, search: Dict[str, Any]) -> Dict[str, Any]:
        sid = int(search["id"])
        worker = self.workers.get(sid)
        found = read_found_sites(search["slug"])
        log_path = log_file_for(search["slug"])
        process_alive = bool(worker and worker.process and worker.process.returncode is None)
        is_enabled = bool(search.get("enabled", False))
        # "running" means the watch is set up / enabled to search (even between polls or restarting)
        is_running = is_enabled or process_alive

        if is_search_expired(search) and search.get("auto_expire", True):
            status = "expired"
        elif found:
            status = "found"
        elif worker and worker.status == "error" and not process_alive:
            status = "error"
        elif is_running:
            status = "running"
        else:
            status = "stopped"

        latest_found = None
        if found:
            top = found[0]
            latest_found = {
                "site_name": top.get("site_name") or str(top.get("campsite_id") or ""),
                "loop_name": top.get("loop_name") or "",
                "booking_date": top.get("booking_date") or "",
                "booking_end_date": top.get("booking_end_date") or "",
                "booking_nights": top.get("booking_nights"),
                "booking_url": top.get("booking_url") or "",
            }

        return {
            "status": status,
            "enabled": is_enabled,
            "is_running": is_running,
            "process_alive": process_alive,
            "pid": worker.pid if (worker and process_alive) else None,
            "started_at": worker.started_at if worker else None,
            "last_poll_at": worker.last_poll_at if worker else None,
            "last_exit_code": worker.last_exit_code if worker else None,
            "last_error": worker.last_error if worker else "",
            "found_count": len(found),
            "latest_found": latest_found,
            "log_size_bytes": log_path.stat().st_size if log_path.exists() else 0,
        }

    def _broadcast_line(self, worker: WorkerRuntime, line: str) -> None:
        dead: List[asyncio.Queue] = []
        for q in worker.subscribers:
            try:
                q.put_nowait(line)
            except asyncio.QueueFull:
                dead.append(q)
        for q in dead:
            if q in worker.subscribers:
                worker.subscribers.remove(q)

    def subscribe_logs(self, search_id: int) -> asyncio.Queue:
        search = get_search(search_id)
        if not search:
            raise KeyError("Search not found")
        worker = self._get_or_create_worker(search)
        q: asyncio.Queue = asyncio.Queue(maxsize=250)
        worker.subscribers.append(q)
        return q

    def unsubscribe_logs(self, search_id: int, q: asyncio.Queue) -> None:
        worker = self.workers.get(search_id)
        if worker and q in worker.subscribers:
            worker.subscribers.remove(q)

    async def start_search(self, search_id: int, persist_enabled: bool = True) -> bool:
        search = get_search(search_id)
        if not search:
            return False
        if persist_enabled:
            set_search_enabled(search_id, True)
        if search.get("archived"):
            return False
        if search.get("auto_expire", True) and is_search_expired(search):
            worker = self._get_or_create_worker(search)
            worker.status = "expired"
            return False

        worker = self._get_or_create_worker(search)
        if worker.process and worker.process.returncode is None:
            return True

        worker.stopping = False
        worker.last_error = ""
        worker.retries = 0
        worker.task = asyncio.create_task(self._run_worker(search_id))
        return True

    async def _run_worker(self, search_id: int) -> None:
        while not self._shutting_down:
            search = get_search(search_id)
            if not search or search.get("archived") or not search.get("enabled"):
                return
            cfg = get_settings()
            if search.get("auto_expire", True) and is_search_expired(search):
                worker = self._get_or_create_worker(search)
                worker.status = "expired"
                return

            worker = self._get_or_create_worker(search)
            log_path = log_file_for(search["slug"])
            _rotate_log_if_needed(log_path)

            cmd = build_camply_command(search, settings=cfg)
            env = build_camply_env(search, settings=cfg)
            started_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            banner = (
                f"==================================================================\n"
                f"[{started_ts}] [PORTAL] Starting search: {search['name']} ({search['slug']})\n"
                f"[{started_ts}] [PORTAL] Provider: {search['provider']} | Dates: {search['start_date']} -> {search['end_date']} | Nights: {search['nights']}\n"
                f"==================================================================\n"
            )
            with log_path.open("a", encoding="utf-8") as lf:
                lf.write(banner)
            for line in banner.splitlines():
                self._broadcast_line(worker, line)

            try:
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                    env=env,
                    start_new_session=True,
                )
            except Exception as exc:
                worker.status = "error"
                worker.last_error = str(exc)
                err_line = f"[PORTAL] Failed to start camply: {exc}"
                with log_path.open("a", encoding="utf-8") as lf:
                    lf.write(err_line + "\n")
                self._broadcast_line(worker, err_line)
                return

            worker.process = proc
            worker.pid = proc.pid
            worker.status = "running"
            worker.started_at = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")

            assert proc.stdout is not None
            try:
                while True:
                    raw = await proc.stdout.readline()
                    if not raw:
                        break
                    text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                    _rotate_log_if_needed(log_path)
                    with log_path.open("a", encoding="utf-8") as lf:
                        lf.write(text + "\n")
                    self._broadcast_line(worker, text)

                    if any(marker in text for marker in _POLL_MARKERS):
                        ts_match = _TIMESTAMP_RE.match(text)
                        worker.last_poll_at = (
                            ts_match.group(1)
                            if ts_match
                            else datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        )
                    stripped = text.lstrip()
                    if (
                        stripped
                        and stripped[0] not in ("│", "╭", "╰", "─", "❱")
                        and any(
                            tok in text
                            for tok in ("ERROR", "OSError:", "ValueError:", "ConnectionError:", "RuntimeError:", "Exception:")
                        )
                    ):
                        worker.last_error = text[:300]
            except asyncio.CancelledError:
                pass

            rc = await proc.wait()
            worker.last_exit_code = rc
            worker.pid = None
            worker.process = None

            end_ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            exit_msg = f"[{end_ts}] [PORTAL] Process exited with code {rc}"
            with log_path.open("a", encoding="utf-8") as lf:
                lf.write(exit_msg + "\n")
            self._broadcast_line(worker, exit_msg)

            if worker.stopping or self._shutting_down:
                worker.status = "stopped"
                return

            # If search is non-continuous or non-forever and exited cleanly, mark stopped
            if rc == 0 and (not search.get("continuous", True) or not search.get("search_forever", True)):
                worker.status = "stopped"
                set_search_enabled(search_id, False)
                return

            # Unexpected exit: retry up to 3 times with backoff
            worker.retries += 1
            if worker.retries > 3:
                worker.status = "error"
                if not worker.last_error:
                    worker.last_error = f"Exited unexpectedly (code {rc}) after 3 retries."
                if cfg.get("ha_notify_errors", True):
                    try:
                        from web.ha_client import send_ha_system_alert

                        send_ha_system_alert(
                            title=f"{cfg.get('ha_title_prefix') or 'CampScout'}: Watch Error",
                            message=f"Watch '{search['name']}' stopped with an error:\n{worker.last_error}",
                            notification_id=f"campscout_error_{search_id}",
                        )
                    except Exception:
                        pass
                return

            backoff = min(300, 15 * (2 ** (worker.retries - 1)))
            retry_msg = f"[{end_ts}] [PORTAL] Restarting in {backoff}s (attempt {worker.retries}/3)..."
            with log_path.open("a", encoding="utf-8") as lf:
                lf.write(retry_msg + "\n")
            self._broadcast_line(worker, retry_msg)
            await asyncio.sleep(backoff)

    async def stop_search(self, search_id: int, persist_disabled: bool = True) -> bool:
        if persist_disabled:
            set_search_enabled(search_id, False)
        worker = self.workers.get(search_id)
        if not worker:
            return True
        worker.stopping = True
        proc = worker.process
        if proc and proc.returncode is None:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(proc.wait(), timeout=8)
            except asyncio.TimeoutError:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await proc.wait()
        if worker.task and not worker.task.done():
            worker.task.cancel()
            try:
                await worker.task
            except asyncio.CancelledError:
                pass
        worker.process = None
        worker.pid = None
        worker.status = "stopped"
        return True

    async def restart_search(self, search_id: int) -> bool:
        await self.stop_search(search_id, persist_disabled=False)
        return await self.start_search(search_id, persist_enabled=True)

    async def restart_running(self) -> int:
        running_ids: List[int] = []
        for s in list_searches(include_archived=False):
            if s.get("auto_expire", True) and is_search_expired(s):
                continue
            sid = int(s["id"])
            worker = self.workers.get(sid)
            process_alive = bool(worker and worker.process and worker.process.returncode is None)
            if process_alive or s.get("enabled"):
                running_ids.append(sid)

        # Stop all currently running searches first so they exit cleanly
        for sid in running_ids:
            await self.stop_search(sid, persist_disabled=False)

        # Restart them so each picks up the newly saved global settings
        restarted = 0
        for sid in running_ids:
            if await self.start_search(sid, persist_enabled=True):
                restarted += 1
        return restarted

    async def start_all(self) -> int:
        count = 0
        for s in list_searches(include_archived=False):
            if s.get("auto_expire", True) and is_search_expired(s):
                continue
            ok = await self.start_search(int(s["id"]), persist_enabled=True)
            if ok:
                count += 1
        return count

    async def stop_all(self) -> None:
        for s in list_searches(include_archived=True):
            await self.stop_search(int(s["id"]), persist_disabled=True)

    async def startup(self) -> None:
        self._shutting_down = False
        for s in list_searches(include_archived=False):
            if s.get("enabled"):
                await self.start_search(int(s["id"]), persist_enabled=False)
        self._monitor_task = asyncio.create_task(self._monitor_loop())

    async def shutdown(self) -> None:
        self._shutting_down = True
        if self._monitor_task and not self._monitor_task.done():
            self._monitor_task.cancel()
            try:
                await self._monitor_task
            except asyncio.CancelledError:
                pass
        # Stop subprocesses WITHOUT clearing `enabled` in DB so they resume on restart!
        for sid in list(self.workers.keys()):
            await self.stop_search(sid, persist_disabled=False)

    async def _monitor_loop(self) -> None:
        """Periodically enforce auto-expire and re-alert cooldown policies."""
        while not self._shutting_down:
            await asyncio.sleep(60)
            now = datetime.datetime.now(datetime.timezone.utc)
            cfg = get_settings()
            realert_hours = int(cfg.get("global_realert_hours") or 0)

            for search in list_searches(include_archived=False):
                sid = int(search["id"])
                worker = self.workers.get(sid)
                is_running = bool(worker and worker.process and worker.process.returncode is None)

                # Auto-expire past end_date (per search)
                if is_running and search.get("auto_expire", True) and is_search_expired(search):
                    logger.info("Search %s expired (end_date=%s); stopping.", search["slug"], search["end_date"])
                    await self.stop_search(sid, persist_disabled=False)
                    if worker:
                        worker.status = "expired"
                    continue

                # Re-alert cooldown: reset seen state after N hours if configured globally
                if is_running and realert_hours > 0 and cfg.get("global_offline_search", True):
                    found_path = state_file_for(search["slug"])
                    if not found_path.exists():
                        continue
                    reset_iso = search.get("last_alert_reset_at") or search.get("updated_at")
                    try:
                        last_dt = datetime.datetime.fromisoformat(str(reset_iso).replace("Z", "+00:00"))
                        if last_dt.tzinfo is None:
                            last_dt = last_dt.replace(tzinfo=datetime.timezone.utc)
                    except ValueError:
                        continue
                    if (now - last_dt).total_seconds() >= realert_hours * 3600:
                        logger.info(
                            "Re-alert interval (%sh) elapsed for %s; clearing seen state & restarting.",
                            realert_hours,
                            search["slug"],
                        )
                        found_path.unlink(missing_ok=True)
                        set_search_alert_reset_at(sid, now.isoformat(timespec="seconds"))
                        await self.restart_search(sid)
