"""
FastAPI Web Portal for CampScout.
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from web.config import (
    COLORADO_PRESETS,
    EQUIPMENT_TYPES,
    SUPPORTED_PROVIDERS,
    ensure_directories,
)
from web.db import (
    create_search,
    delete_search,
    get_public_secrets_status,
    get_search,
    get_settings,
    init_db,
    list_searches,
    save_secrets,
    set_search_alert_reset_at,
    update_search,
    update_settings,
)
from web.ha_client import (
    check_ha_status_and_services,
    send_test_email,
    send_test_home_assistant,
)
from web.availability import check_availability
from web.campground_info import get_campground_details, get_campground_svg_map
from web.climate import get_monthly_climate, summarize_climate
from web.geo import geocode_address
from web.lookup import list_region_parks, search_all_providers, search_campgrounds, search_region
from web.portal_health import (
    PORTAL_HEALTH_INTERVAL_SECONDS,
    get_latest_portal_health_checks,
    is_portal_health_stale,
    run_portal_health_checks,
)
from web.regions import list_park_categories, list_regions
from web.manager import ProcessManager, log_file_for, read_found_sites, state_file_for

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("camply.web")

BASE_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
manager = ProcessManager()


async def _daily_portal_health_loop():
    """Run campground portal integration checks once per day (and on boot if stale)."""
    await asyncio.sleep(5)
    while True:
        try:
            if is_portal_health_stale():
                logger.info("Running scheduled daily campground portal health check...")
                await asyncio.to_thread(run_portal_health_checks)
        except Exception as exc:
            logger.warning("Scheduled portal health check failed: %s", exc)
        await asyncio.sleep(PORTAL_HEALTH_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_directories()
    init_db()
    await manager.startup()
    health_task = asyncio.create_task(_daily_portal_health_loop())
    try:
        yield
    finally:
        health_task.cancel()
        try:
            await health_task
        except asyncio.CancelledError:
            pass
        await manager.shutdown()


app = FastAPI(title="CampScout", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


def _enrich_search(search: Dict[str, Any]) -> Dict[str, Any]:
    return {**search, **manager.get_status(search)}


class TestNotificationPayload(BaseModel):
    target: str = ""
    message: str = ""


class SettingsPayload(BaseModel):
    settings: Dict[str, Any] = {}
    secrets: Dict[str, str] = {}
    restart_running: bool = True


class AvailabilityCheckPayload(BaseModel):
    provider: str = "RecreationDotGov"
    campground_ids: List[int] = []
    rec_area_ids: List[int] = []
    start_date: str
    end_date: str
    nights: int = 1
    equipment_type: str = ""
    equipment_length: int = 0
    weekends_only: bool = False
    days_of_week: List[str] = []
    force_refresh: bool = False


def _asset_version() -> str:
    static_dir = BASE_DIR / "static"
    mtimes = [
        int(p.stat().st_mtime)
        for name in ("style.css", "app.js", "discover.js")
        if (p := static_dir / name).exists()
    ]
    return str(max(mtimes) if mtimes else 1)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(
        "index.html",
        {"request": request, "asset_v": _asset_version()},
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


@app.get("/api/health")
async def health():
    searches = list_searches(include_archived=False)
    running = sum(1 for s in searches if manager.get_status(s)["is_running"])
    return {
        "ok": True,
        "total_searches": len(searches),
        "running_searches": running,
    }


@app.get("/api/health/portals")
async def api_get_health_portals():
    return await asyncio.to_thread(get_latest_portal_health_checks)


@app.post("/api/health/portals")
async def api_health_portals():
    return await asyncio.to_thread(run_portal_health_checks)


@app.get("/api/meta")
async def get_meta():
    return {
        "providers": SUPPORTED_PROVIDERS,
        "regions": list_regions(),
        "park_categories": list_park_categories(),
        "equipment_types": EQUIPMENT_TYPES,
        "presets": COLORADO_PRESETS,
        "notification_methods": [
            {"id": "homeassistant", "label": "Home Assistant"},
            {"id": "email", "label": "Email (SMTP)"},
            {"id": "ntfy", "label": "ntfy"},
            {"id": "pushover", "label": "Pushover"},
            {"id": "webhook", "label": "Webhook"},
            {"id": "silent", "label": "Silent (Log only)"},
        ],
    }


@app.get("/api/searches")
async def api_list_searches(include_archived: bool = Query(True)):
    items = list_searches(include_archived=include_archived)
    return [_enrich_search(s) for s in items]


@app.get("/api/searches/{search_id}")
async def api_get_search(search_id: int):
    search = get_search(search_id)
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    return _enrich_search(search)


@app.post("/api/searches")
async def api_create_search(payload: Dict[str, Any]):
    start_now = bool(payload.pop("start_now", False))
    try:
        created = create_search(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if start_now:
        await manager.start_search(int(created["id"]), persist_enabled=True)
        created = get_search(int(created["id"])) or created
    return _enrich_search(created)


@app.put("/api/searches/{search_id}")
async def api_update_search(search_id: int, payload: Dict[str, Any]):
    restart_if_running = bool(payload.pop("restart_if_running", True))
    existing = get_search(search_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Search not found")
    was_running = manager.get_status(existing)["is_running"]
    # Lock campground location after watch creation
    payload["provider"] = existing["provider"]
    payload["campground_ids"] = existing["campground_ids"]
    payload["rec_area_ids"] = existing["rec_area_ids"]
    try:
        updated = update_search(search_id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Search not found")
    if restart_if_running and was_running and not updated.get("archived"):
        await manager.restart_search(search_id)
    elif updated.get("archived") and was_running:
        await manager.stop_search(search_id, persist_disabled=True)
    return _enrich_search(get_search(search_id) or updated)


@app.delete("/api/searches/{search_id}")
async def api_delete_search(search_id: int, delete_files: bool = Query(False)):
    search = get_search(search_id)
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    await manager.stop_search(search_id, persist_disabled=True)
    if delete_files:
        state_file_for(search["slug"]).unlink(missing_ok=True)
        log_file_for(search["slug"]).unlink(missing_ok=True)
    delete_search(search_id)
    return {"ok": True}


@app.post("/api/searches/{search_id}/start")
async def api_start_search(search_id: int):
    search = get_search(search_id)
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    if search.get("archived"):
        update_search(search_id, {"archived": False})
    await manager.start_search(search_id, persist_enabled=True)
    return _enrich_search(get_search(search_id) or search)


@app.post("/api/searches/{search_id}/stop")
async def api_stop_search(search_id: int):
    search = get_search(search_id)
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    await manager.stop_search(search_id, persist_disabled=True)
    return _enrich_search(get_search(search_id) or search)


@app.post("/api/searches/{search_id}/restart")
async def api_restart_search(search_id: int):
    search = get_search(search_id)
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    await manager.restart_search(search_id)
    return _enrich_search(get_search(search_id) or search)


@app.post("/api/searches/{search_id}/clone")
async def api_clone_search(search_id: int):
    search = get_search(search_id)
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    clone_payload = dict(search)
    for k in ("id", "slug", "created_at", "updated_at", "last_alert_reset_at"):
        clone_payload.pop(k, None)
    clone_payload["name"] = f"{search['name']} (Copy)"
    clone_payload["enabled"] = False
    clone_payload["archived"] = False
    created = create_search(clone_payload)
    return _enrich_search(created)


@app.post("/api/searches/{search_id}/archive")
async def api_archive_search(search_id: int, archived: bool = Query(True)):
    search = get_search(search_id)
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    if archived:
        await manager.stop_search(search_id, persist_disabled=True)
    updated = update_search(search_id, {"archived": archived, "enabled": False if archived else search["enabled"]})
    return _enrich_search(updated or search)


@app.post("/api/searches/start-all")
async def api_start_all():
    count = await manager.start_all()
    return {"ok": True, "started": count}


@app.post("/api/searches/stop-all")
async def api_stop_all():
    await manager.stop_all()
    return {"ok": True}


@app.get("/api/searches/{search_id}/sites")
async def api_get_sites(search_id: int):
    search = get_search(search_id)
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    return {
        "search_id": search_id,
        "slug": search["slug"],
        "sites": read_found_sites(search["slug"]),
    }


@app.post("/api/searches/{search_id}/sites/reset")
async def api_reset_sites(search_id: int, restart: bool = Query(True)):
    search = get_search(search_id)
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    state_file_for(search["slug"]).unlink(missing_ok=True)
    set_search_alert_reset_at(search_id)
    if restart and manager.get_status(search)["is_running"]:
        await manager.restart_search(search_id)
    return {"ok": True}


@app.get("/api/searches/{search_id}/logs")
async def api_get_logs(search_id: int, lines: int = Query(300, ge=1, le=5000)):
    search = get_search(search_id)
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    path = log_file_for(search["slug"])
    if not path.exists():
        return {"lines": [], "size_bytes": 0}
    raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return {"lines": raw_lines[-lines:], "size_bytes": path.stat().st_size}


@app.delete("/api/searches/{search_id}/logs")
async def api_clear_logs(search_id: int):
    search = get_search(search_id)
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    path = log_file_for(search["slug"])
    if path.exists():
        path.write_text("", encoding="utf-8")
    return {"ok": True}


@app.get("/api/searches/{search_id}/logs/download", response_class=PlainTextResponse)
async def api_download_logs(search_id: int):
    search = get_search(search_id)
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")
    path = log_file_for(search["slug"])
    content = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
    return PlainTextResponse(
        content=content,
        headers={"Content-Disposition": f'attachment; filename="{search["slug"]}.log"'},
    )


@app.get("/api/searches/{search_id}/logs/stream")
async def api_stream_logs(search_id: int, request: Request):
    search = get_search(search_id)
    if not search:
        raise HTTPException(status_code=404, detail="Search not found")

    async def event_gen():
        queue = manager.subscribe_logs(search_id)
        try:
            # Send recent tail first
            path = log_file_for(search["slug"])
            if path.exists():
                tail = path.read_text(encoding="utf-8", errors="replace").splitlines()[-150:]
                for line in tail:
                    yield f"data: {line}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    line = await asyncio.wait_for(queue.get(), timeout=15)
                    yield f"data: {line}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            manager.unsubscribe_logs(search_id, queue)

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@app.post("/api/availability/check")
async def api_check_availability(payload: AvailabilityCheckPayload):
    try:
        return await asyncio.to_thread(
            check_availability,
            payload.provider,
            payload.campground_ids,
            payload.rec_area_ids,
            payload.start_date,
            payload.end_date,
            payload.nights,
            payload.equipment_type,
            payload.equipment_length,
            payload.weekends_only,
            payload.days_of_week or None,
            payload.force_refresh,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("Availability check failed: %s", exc)
        raise HTTPException(status_code=502, detail=f"Availability check failed: {exc}") from exc


@app.get("/api/lookup")
async def api_lookup(
    provider: str = Query("RecreationDotGov"),
    q: str = Query(""),
    state: Optional[str] = Query(None),
):
    try:
        results = await asyncio.to_thread(search_campgrounds, provider, q, state)
        return {"results": results}
    except Exception as exc:
        logger.warning("Campground lookup failed: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/lookup/all")
async def api_lookup_all(
    q: str = Query(""),
    all_states: bool = Query(False),
):
    try:
        return await asyncio.to_thread(search_all_providers, q, all_states)
    except Exception as exc:
        logger.warning("Unified campground lookup failed: %s", exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/region/parks")
async def api_region_parks(
    region: str = Query("CO"),
    category: str = Query("national"),
    refresh: bool = Query(False),
):
    try:
        return await asyncio.to_thread(list_region_parks, region, category, refresh)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("Region park list failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/lookup/region")
async def api_lookup_region(
    region: str = Query("CO"),
    q: str = Query(""),
    all_states: bool = Query(False),
):
    try:
        return await asyncio.to_thread(search_region, region, q, all_states)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("Region campground lookup failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/geocode")
async def api_geocode(q: str = Query(..., min_length=2)):
    """Resolve a home address or city/state to latitude/longitude via OpenStreetMap Nominatim."""
    try:
        hit = await asyncio.to_thread(geocode_address, q, 5)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("Geocode lookup failed: %s", exc)
        raise HTTPException(status_code=502, detail=f"Geocoding failed: {exc}") from exc
    if not hit:
        raise HTTPException(status_code=404, detail="Location not found — try a city & state or enter coordinates manually.")
    return hit


@app.get("/api/climate")
async def api_climate(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
    start_date: str = Query(""),
    end_date: str = Query(""),
):
    """Return typical monthly high/low temperatures (°F) from cached Open-Meteo normals."""
    raw = await asyncio.to_thread(get_monthly_climate, lat, lon)
    summary = summarize_climate(raw, start_date or None, end_date or None)
    if not summary:
        return {"available": False}
    return {"available": True, **summary}


@app.get("/api/campgrounds/{provider}/{facility_id}/map.svg")
async def api_campground_svg_map(provider: str, facility_id: int):
    """Serve sanitized ReserveAmerica vector SVG campground map for Leaflet CRS.Simple overlay."""
    svg = await asyncio.to_thread(get_campground_svg_map, provider, facility_id)
    if not svg:
        raise HTTPException(status_code=404, detail="SVG map unavailable for this campground.")
    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={
            "Cache-Control": "public, max-age=86400",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'",
        },
    )


@app.get("/api/campgrounds/{provider}/{facility_id}/details")
async def api_campground_details(
    provider: str,
    facility_id: int,
    refresh: bool = Query(False),
):
    try:
        return await asyncio.to_thread(get_campground_details, provider, facility_id, refresh)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("Campground details fetch failed for %s:%s: %s", provider, facility_id, exc)
        raise HTTPException(status_code=502, detail=f"Failed to load campground details: {exc}") from exc


@app.get("/api/ha/services")
async def api_ha_services():
    return await asyncio.to_thread(check_ha_status_and_services)


@app.get("/api/settings")
async def api_get_settings():
    return {
        "settings": get_settings(),
        "secrets_status": get_public_secrets_status(),
    }


@app.put("/api/settings")
async def api_update_settings(payload: SettingsPayload):
    updated = update_settings(payload.settings)
    if payload.secrets:
        save_secrets(payload.secrets)
    restarted = 0
    if payload.restart_running:
        restarted = await manager.restart_running()
    return {
        "settings": updated,
        "secrets_status": get_public_secrets_status(),
        "restarted_searches": restarted,
    }


@app.post("/api/test/homeassistant")
async def api_test_ha(payload: TestNotificationPayload):
    try:
        return await asyncio.to_thread(send_test_home_assistant, payload.target, payload.message)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/test/email")
async def api_test_email(payload: TestNotificationPayload):
    try:
        return await asyncio.to_thread(send_test_email, payload.target, payload.message)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
