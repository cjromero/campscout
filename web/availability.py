"""
Fast one-shot live availability checker using camply's existing search providers.
"""

import datetime
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from camply.containers import AvailableCampsite, SearchWindow
from camply.search import CAMPSITE_SEARCH_PROVIDER

logger = logging.getLogger(__name__)

_CACHE_TTL_SECONDS = 60  # Short cache so UI filter toggles stay snappy
_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}


def _serialize_site(site: AvailableCampsite) -> Dict[str, Any]:
    attrs = getattr(site, "campsite_attributes", None) or []
    max_len = ""
    driveway_entry = ""
    for attr in attrs:
        aname = getattr(attr, "attribute_name", None)
        aval = str(getattr(attr, "attribute_value", "") or "").strip()
        if aname in ("Max Vehicle Length", "Driveway Length") and aval and not max_len:
            max_len = aval
        elif aname == "Driveway Entry" and aval:
            driveway_entry = aval

    return {
        "campsite_id": int(site.campsite_id),
        "site_name": str(site.campsite_site_name or site.campsite_id),
        "loop_name": str(site.campsite_loop_name or ""),
        "facility_name": str(site.facility_name or ""),
        "facility_id": int(site.facility_id),
        "recreation_area": str(site.recreation_area or ""),
        "recreation_area_id": int(site.recreation_area_id) if site.recreation_area_id is not None else None,
        "booking_date": site.booking_date.strftime("%Y-%m-%d"),
        "booking_end_date": site.booking_end_date.strftime("%Y-%m-%d"),
        "booking_nights": int(site.booking_nights),
        "campsite_type": str(site.campsite_type or ""),
        "max_length": max_len,
        "driveway_entry": driveway_entry,
        "booking_url": str(site.booking_url or ""),
    }


def check_availability(
    provider: str,
    campground_ids: List[int],
    rec_area_ids: List[int],
    start_date: str,
    end_date: str,
    nights: int = 1,
    equipment_type: str = "",
    equipment_length: int = 0,
    weekends_only: bool = False,
    days_of_week: Optional[List[str]] = None,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """Run a single live availability check and return matching campsites."""
    provider_name = provider.strip()
    if provider_name not in CAMPSITE_SEARCH_PROVIDER:
        raise ValueError(f"Unsupported provider: {provider_name}")
    if not campground_ids and not rec_area_ids:
        raise ValueError("Please select a campground before checking availability.")
    if provider_name == "GoingToCamp" and not rec_area_ids:
        raise ValueError("GoingToCamp searches require a recreation area ID.")

    start_dt = datetime.date.fromisoformat(start_date.strip())
    end_dt = datetime.date.fromisoformat(end_date.strip())
    if end_dt <= start_dt:
        raise ValueError("Checkout date must be after arrival date.")

    total_span = (end_dt - start_dt).days
    nights_val = max(1, min(total_span, int(nights or total_span)))
    eq_type = (equipment_type or "").strip()
    eq_len = max(0, int(equipment_length or 0))
    equipment = [(eq_type, eq_len if eq_len > 0 else None)] if eq_type else None

    cache_key = (
        f"{provider_name}|{sorted(campground_ids)}|{sorted(rec_area_ids)}|"
        f"{start_date}|{end_date}|{nights_val}|{eq_type}|{eq_len}|{weekends_only}|{sorted(days_of_week or [])}"
    )
    if not force_refresh:
        cached = _cache.get(cache_key)
        if cached and (time.monotonic() - cached[0]) < _CACHE_TTL_SECONDS:
            return {**cached[1], "cached": True}

    search_cls = CAMPSITE_SEARCH_PROVIDER[provider_name]
    kwargs: Dict[str, Any] = {
        "search_window": SearchWindow(start_date=start_dt, end_date=end_dt),
        "campgrounds": campground_ids or None,
        "recreation_area": rec_area_ids or None,
        "nights": nights_val,
        "weekends_only": bool(weekends_only),
        "offline_search": False,
    }
    if provider_name != "GoingToCamp":
        kwargs["equipment"] = equipment
    if days_of_week:
        kwargs["search_days_of_week"] = days_of_week

    try:
        searcher = search_cls(**kwargs)
        matching = (
            searcher._search_matching_campsites_available(
                log=False,
                verbose=False,
                raise_error=False,
            )
            or []
        )
    except SystemExit as exc:
        raise ValueError(
            f"Provider {provider_name} could not complete the search for those parameters (exit {exc})."
        ) from exc

    serialized = [_serialize_site(s) for s in matching]
    serialized.sort(key=lambda s: (s["booking_date"], s["loop_name"], s["site_name"]))
    open_site_ids = sorted({s["campsite_id"] for s in serialized})

    result: Dict[str, Any] = {
        "checked_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "provider": provider_name,
        "start_date": start_date,
        "end_date": end_date,
        "nights": nights_val,
        "total_matches": len(serialized),
        "total_open_sites": len(open_site_ids),
        "open_site_ids": open_site_ids,
        "available_sites": serialized,
        "cached": False,
    }
    _cache[cache_key] = (time.monotonic(), result)
    return result
