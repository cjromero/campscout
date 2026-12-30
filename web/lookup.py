"""
Live campground & recreation area lookup with region-scoped parallel search and TTL caching.
"""

import concurrent.futures
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from camply.search import CAMPSITE_SEARCH_PROVIDER
from web.db import get_cached_campground, set_cached_campground
from web.regions import PROVIDER_BADGE_LABELS, get_region

logger = logging.getLogger(__name__)

_CACHE_TTL_SECONDS = 900  # 15 min
_PARK_LIST_CACHE_TTL_SECONDS = 86400  # 24 hours
_USEDIRECT_SPACE_LIST_PROVIDERS = {
    "ReserveCalifornia",
    "ReserveNevada",
    "WyomingStateParks",
    "ArizonaStateParks",
}
_cache: Dict[Tuple[str, str, str, str], Tuple[float, List[Dict[str, Any]]]] = {}

PRIMARY_PROVIDERS: List[Tuple[str, str]] = [
    ("RecreationDotGov", "Federal"),
    ("ColoradoStateParks", "CO State Park"),
    ("LarimerCounty", "Larimer County"),
]


def search_campgrounds(
    provider: str,
    query: str,
    state: Optional[str] = None,
    rec_area_id: Optional[int] = None,
    label_override: Optional[str] = None,
    limit: int = 25,
) -> List[Dict[str, Any]]:
    """Query a single camply provider for matching campgrounds and return structured dicts."""
    provider_name = provider.strip()
    search_str = query.strip()
    state_str = (state or "").strip().upper()
    ra_key = str(rec_area_id) if rec_area_id is not None else ""

    if provider_name not in CAMPSITE_SEARCH_PROVIDER:
        raise ValueError(f"Unsupported provider: {provider_name}")
    if not search_str and not state_str and rec_area_id is None:
        return []

    cache_key = (provider_name, search_str.lower(), state_str, ra_key)
    cached = _cache.get(cache_key)
    if cached and (time.monotonic() - cached[0]) < _CACHE_TTL_SECONDS:
        return cached[1]

    search_cls = CAMPSITE_SEARCH_PROVIDER[provider_name]
    provider_obj = search_cls.provider_class()
    kwargs: Dict[str, Any] = {}
    if state_str and provider_name in ("RecreationDotGov", "ReserveAmerica"):
        kwargs["state"] = state_str
    if rec_area_id is not None and provider_name == "GoingToCamp":
        kwargs["rec_area_id"] = [int(rec_area_id)]

    try:
        raw_results = (
            provider_obj.find_campgrounds(
                search_string=search_str or None,
                verbose=False,
                log=False,
                **kwargs,
            )
            or []
        )
    except SystemExit as exc:
        raise ValueError(f"{provider_name} lookup exited ({exc}).") from exc

    badge = label_override or PROVIDER_BADGE_LABELS.get(provider_name, provider_name)
    items: List[Dict[str, Any]] = []
    for facility in raw_results[:limit]:
        fac_ra_id = getattr(facility, "recreation_area_id", None)
        if fac_ra_id is None and rec_area_id is not None:
            fac_ra_id = int(rec_area_id)
        items.append(
            {
                "id": int(facility.facility_id),
                "name": str(facility.facility_name),
                "recreation_area": str(getattr(facility, "recreation_area", "") or ""),
                "recreation_area_id": int(fac_ra_id) if fac_ra_id is not None else None,
                "state": str(getattr(facility, "state", "") or state_str),
                "provider": provider_name,
                "provider_label": badge,
            }
        )

    _cache[cache_key] = (time.monotonic(), items)
    return items


def _sort_results(results: List[Dict[str, Any]], query: str) -> List[Dict[str, Any]]:
    q_low = query.strip().lower()
    results.sort(
        key=lambda r: (
            0 if r["name"].lower().startswith(q_low) else 1,
            0 if q_low in r["name"].lower() else 1,
            len(r["name"]),
        )
    )
    return results


def search_region(
    region_id: str,
    query: str,
    all_states: bool = False,
    limit_per_provider: int = 8,
) -> Dict[str, Any]:
    """Search all providers registered for a region in parallel."""
    search_str = query.strip()
    if not search_str:
        return {"results": [], "errors": [], "region": region_id}

    if all_states:
        return search_all_providers(search_str, all_states=True, limit_per_provider=limit_per_provider)

    region = get_region(region_id)
    if not region:
        raise ValueError(f"Unsupported region: {region_id}")

    entries = region.get("providers") or []
    results: List[Dict[str, Any]] = []
    errors: List[str] = []

    def _run(entry: Dict[str, Any]) -> List[Dict[str, Any]]:
        return search_campgrounds(
            provider=entry["provider"],
            query=search_str,
            state=entry.get("state"),
            rec_area_id=entry.get("rec_area_id"),
            label_override=entry.get("label"),
            limit=limit_per_provider,
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(entries))) as pool:
        future_map = {pool.submit(_run, e): e.get("label", e["provider"]) for e in entries}
        for future in concurrent.futures.as_completed(future_map, timeout=25):
            label = future_map[future]
            try:
                results.extend(future.result())
            except Exception as exc:
                logger.warning("Region lookup failed for %s (%s): %s", region_id, label, exc)
                errors.append(f"{label}: {exc}")

    return {
        "region": region["id"],
        "results": _sort_results(results, search_str),
        "errors": errors,
    }


def search_all_providers(
    query: str,
    all_states: bool = False,
    limit_per_provider: int = 8,
) -> Dict[str, Any]:
    """Legacy Colorado/All-US parallel search."""
    search_str = query.strip()
    if not search_str:
        return {"results": [], "errors": []}

    results: List[Dict[str, Any]] = []
    errors: List[str] = []

    def _run(provider_id: str) -> List[Dict[str, Any]]:
        state = None
        if provider_id == "RecreationDotGov" and not all_states:
            state = "CO"
        return search_campgrounds(
            provider=provider_id,
            query=search_str,
            state=state,
            limit=limit_per_provider,
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(PRIMARY_PROVIDERS)) as pool:
        future_map = {pool.submit(_run, pid): label for pid, label in PRIMARY_PROVIDERS}
        for future in concurrent.futures.as_completed(future_map, timeout=20):
            label = future_map[future]
            try:
                results.extend(future.result())
            except Exception as exc:
                logger.warning("Unified lookup failed for %s: %s", label, exc)
                errors.append(f"{label}: {exc}")

    return {"results": _sort_results(results, search_str), "errors": errors}


def list_region_parks(
    region_id: str,
    category: str = "national",
    refresh: bool = False,
) -> Dict[str, Any]:
    """Return all parks for a region and category (national/state/county/misc/all), cached 24h."""
    region = get_region(region_id)
    if not region:
        raise ValueError(f"Unsupported region: {region_id}")

    cat = (category or "all").strip().lower()
    entries = region.get("providers") or []
    if cat != "all":
        entries = [e for e in entries if e.get("category") == cat]
    if not entries:
        return {"region": region["id"], "category": cat, "parks": [], "errors": [], "cached": False}

    db_cache_key = f"__region_parks__:{region['id']}:{cat}"
    if not refresh:
        try:
            cached = get_cached_campground(db_cache_key, max_age_seconds=_PARK_LIST_CACHE_TTL_SECONDS)
            if cached and isinstance(cached.get("parks"), list):
                return {**cached, "cached": True}
        except Exception:
            pass

    parks: List[Dict[str, Any]] = []
    errors: List[str] = []
    seen = set()

    def _fetch(entry: Dict[str, Any]) -> List[Dict[str, Any]]:
        prov = entry["provider"]
        q = " " if prov in _USEDIRECT_SPACE_LIST_PROVIDERS else ""
        # Use search_campgrounds directly without hitting the query-trimmed cache if q == " "
        search_cls = CAMPSITE_SEARCH_PROVIDER[prov]
        provider_obj = search_cls.provider_class()
        kwargs: Dict[str, Any] = {}
        state_str = (entry.get("state") or "").strip().upper()
        ra_id = entry.get("rec_area_id")
        if state_str and prov in ("RecreationDotGov", "ReserveAmerica"):
            kwargs["state"] = state_str
        if ra_id is not None and prov == "GoingToCamp":
            kwargs["rec_area_id"] = [int(ra_id)]
        raw_results = (
            provider_obj.find_campgrounds(
                search_string=q if q else None,
                verbose=False,
                log=False,
                **kwargs,
            )
            or []
        )
        badge = entry.get("label") or PROVIDER_BADGE_LABELS.get(prov, prov)
        out: List[Dict[str, Any]] = []
        for facility in raw_results[:1000]:
            fac_ra_id = getattr(facility, "recreation_area_id", None)
            if fac_ra_id is None and ra_id is not None:
                fac_ra_id = int(ra_id)
            out.append(
                {
                    "id": int(facility.facility_id),
                    "name": str(facility.facility_name),
                    "recreation_area": str(getattr(facility, "recreation_area", "") or ""),
                    "recreation_area_id": int(fac_ra_id) if fac_ra_id is not None else None,
                    "state": str(getattr(facility, "state", "") or state_str),
                    "provider": prov,
                    "provider_label": badge,
                    "category": entry.get("category", "misc"),
                }
            )
        return out

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(entries))) as pool:
        future_map = {pool.submit(_fetch, e): e.get("label", e["provider"]) for e in entries}
        for future in concurrent.futures.as_completed(future_map, timeout=45):
            label = future_map[future]
            try:
                for item in future.result():
                    key = (item["provider"], item["id"])
                    if key not in seen:
                        seen.add(key)
                        parks.append(item)
            except Exception as exc:
                logger.warning("Failed listing parks for %s (%s): %s", region_id, label, exc)
                errors.append(f"{label}: {exc}")

    parks.sort(key=lambda p: p["name"].lower())
    payload = {
        "region": region["id"],
        "category": cat,
        "parks": parks,
        "errors": errors,
    }
    if parks and not errors:
        try:
            set_cached_campground(db_cache_key, payload)
        except Exception:
            pass
    return {**payload, "cached": False}
