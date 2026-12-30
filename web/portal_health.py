"""
Live read-only health checks for all integrated campground portals.
"""

import concurrent.futures
import datetime
import logging
import time
from typing import Any, Dict, List

from web.db import get_cached_campground, set_cached_campground
from web.lookup import search_campgrounds

logger = logging.getLogger(__name__)

PORTAL_HEALTH_CACHE_KEY = "__portal_health_latest__"
PORTAL_HEALTH_INTERVAL_SECONDS = 86400  # 24 hours

PORTAL_CHECKS: List[Dict[str, Any]] = [
    {
        "id": "recdotgov",
        "label": "Federal (Recreation.gov)",
        "provider": "RecreationDotGov",
        "query": "Moraine",
        "state": "CO",
    },
    {
        "id": "co_state",
        "label": "Colorado State Parks (CPW)",
        "provider": "ColoradoStateParks",
        "query": "Mueller",
    },
    {
        "id": "larimer",
        "label": "Larimer County Parks",
        "provider": "LarimerCounty",
        "query": "Horsetooth",
    },
    {
        "id": "ut_state",
        "label": "Utah State Parks",
        "provider": "UtahStateParks",
        "query": "Antelope",
    },
    {
        "id": "mt_state",
        "label": "Montana State Parks",
        "provider": "MontanaStateParks",
        "query": "Flathead",
    },
    {
        "id": "or_state",
        "label": "Oregon State Parks",
        "provider": "OregonStateParks",
        "query": "Nehalem",
    },
    {
        "id": "ca_state",
        "label": "California State Parks",
        "provider": "ReserveCalifornia",
        "query": "Half Moon",
    },
    {
        "id": "nv_state",
        "label": "Nevada State Parks",
        "provider": "ReserveNevada",
        "query": "Valley of Fire",
    },
    {
        "id": "wy_state",
        "label": "Wyoming State Parks",
        "provider": "WyomingStateParks",
        "query": "Curt",
    },
    {
        "id": "wa_state",
        "label": "Washington State Parks",
        "provider": "GoingToCamp",
        "rec_area_id": 3,
        "query": "Deception",
    },
    {
        "id": "bc_parks",
        "label": "BC Parks (Canada)",
        "provider": "GoingToCamp",
        "rec_area_id": 12,
        "query": "Golden Ears",
    },
    {
        "id": "parks_canada",
        "label": "Parks Canada (AB / BC)",
        "provider": "GoingToCamp",
        "rec_area_id": 14,
        "query": "Tunnel",
    },
    {
        "id": "az_state",
        "label": "Arizona State Parks",
        "provider": "ArizonaStateParks",
        "query": "Lost Dutchman",
    },
    {
        "id": "nm_state",
        "label": "New Mexico State Parks",
        "provider": "NewMexicoStateParks",
        "query": "Bluewater",
    },
]


def _check_one(spec: Dict[str, Any]) -> Dict[str, Any]:
    t0 = time.monotonic()
    try:
        items = search_campgrounds(
            provider=spec["provider"],
            query=spec["query"],
            state=spec.get("state"),
            rec_area_id=spec.get("rec_area_id"),
            label_override=spec["label"],
            limit=3,
        )
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        ok = len(items) > 0
        return {
            "id": spec["id"],
            "label": spec["label"],
            "provider": spec["provider"],
            "query": spec["query"],
            "ok": ok,
            "status": "ok" if ok else "empty",
            "count": len(items),
            "sample": items[0]["name"] if items else "",
            "elapsed_ms": elapsed_ms,
            "error": "" if ok else "No results returned",
        }
    except Exception as exc:
        elapsed_ms = int((time.monotonic() - t0) * 1000)
        logger.warning("Portal health check failed for %s: %s", spec["label"], exc)
        return {
            "id": spec["id"],
            "label": spec["label"],
            "provider": spec["provider"],
            "query": spec["query"],
            "ok": False,
            "status": "error",
            "count": 0,
            "sample": "",
            "elapsed_ms": elapsed_ms,
            "error": str(exc)[:240],
        }


def run_portal_health_checks() -> Dict[str, Any]:
    """Run live read-only lookups against all integrated portals in parallel."""
    results_by_id: Dict[str, Dict[str, Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        future_map = {pool.submit(_check_one, spec): spec["id"] for spec in PORTAL_CHECKS}
        for future in concurrent.futures.as_completed(future_map, timeout=60):
            cid = future_map[future]
            try:
                results_by_id[cid] = future.result()
            except Exception as exc:
                results_by_id[cid] = {
                    "id": cid,
                    "label": cid,
                    "provider": "",
                    "query": "",
                    "ok": False,
                    "status": "error",
                    "count": 0,
                    "sample": "",
                    "elapsed_ms": 0,
                    "error": str(exc)[:240],
                }

    ordered = [results_by_id[spec["id"]] for spec in PORTAL_CHECKS if spec["id"] in results_by_id]
    passed = sum(1 for r in ordered if r["ok"])
    payload = {
        "checked_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "passed": passed,
        "total": len(ordered),
        "results": ordered,
    }
    try:
        set_cached_campground(PORTAL_HEALTH_CACHE_KEY, payload)
    except Exception as exc:
        logger.warning("Failed to cache portal health results: %s", exc)
    failed = [r for r in ordered if not r["ok"]]
    if failed:
        try:
            from web.db import get_settings
            from web.ha_client import send_ha_system_alert

            cfg = get_settings()
            if cfg.get("ha_notify_health", True):
                names = ", ".join(r["label"] for r in failed[:6])
                send_ha_system_alert(
                    title=f"{cfg.get('ha_title_prefix') or 'CampScout'}: Portal Check Warning",
                    message=f"{len(failed)}/{len(ordered)} campground portal(s) failed the health check: {names}",
                    notification_id="campscout_portal_health",
                )
        except Exception:
            pass
    return payload


def get_latest_portal_health_checks() -> Dict[str, Any]:
    """Return the most recent saved portal check results, or placeholder rows for all 12 portals."""
    cached = get_cached_campground(PORTAL_HEALTH_CACHE_KEY, max_age_seconds=365 * 86400)
    if cached and isinstance(cached.get("results"), list):
        return cached
    return {
        "checked_at": "",
        "passed": 0,
        "total": len(PORTAL_CHECKS),
        "results": [
            {
                "id": spec["id"],
                "label": spec["label"],
                "provider": spec["provider"],
                "query": spec["query"],
                "ok": None,
                "status": "pending",
                "count": 0,
                "sample": "",
                "elapsed_ms": 0,
                "error": "",
            }
            for spec in PORTAL_CHECKS
        ],
    }


def is_portal_health_stale() -> bool:
    """Return True if the last portal check is missing or older than 24 hours."""
    return get_cached_campground(PORTAL_HEALTH_CACHE_KEY, max_age_seconds=PORTAL_HEALTH_INTERVAL_SECONDS) is None
