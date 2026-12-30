"""
Historical monthly typical high/low temperatures for campgrounds using the
keyless Open-Meteo Archive API, cached in SQLite for 30 days.
"""

import logging
from collections import defaultdict
from datetime import date
from typing import Any, Dict, List, Optional

import requests

from web.db import get_cached_campground, set_cached_campground
from web.geo import _to_valid_coord

logger = logging.getLogger(__name__)

_CLIMATE_CACHE_TTL = 30 * 86400  # 30 days
MONTH_ABBR = [
    "",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
]


def compute_monthly_normals(daily: Dict[str, List[Any]]) -> Dict[str, Dict[str, int]]:
    """Aggregate daily temperature_2m_max/min arrays into rounded °F monthly averages."""
    times = daily.get("time") or []
    highs = daily.get("temperature_2m_max") or []
    lows = daily.get("temperature_2m_min") or []

    hi_by_month: Dict[int, List[float]] = defaultdict(list)
    lo_by_month: Dict[int, List[float]] = defaultdict(list)

    for idx, iso in enumerate(times):
        try:
            month = int(str(iso)[5:7])
        except (TypeError, ValueError):
            continue
        if not 1 <= month <= 12:
            continue
        if idx < len(highs) and highs[idx] is not None:
            hi_by_month[month].append(float(highs[idx]))
        if idx < len(lows) and lows[idx] is not None:
            lo_by_month[month].append(float(lows[idx]))

    months: Dict[str, Dict[str, int]] = {}
    for m in range(1, 13):
        hi_vals = hi_by_month.get(m) or []
        lo_vals = lo_by_month.get(m) or []
        if not hi_vals or not lo_vals:
            continue
        months[str(m)] = {
            "high_f": round(sum(hi_vals) / len(hi_vals)),
            "low_f": round(sum(lo_vals) / len(lo_vals)),
        }
    return months


def _months_in_range(start_date: Optional[str], end_date: Optional[str]) -> List[int]:
    """Return ordered unique month numbers touched by [start_date, end_date]."""
    try:
        s = date.fromisoformat((start_date or "").strip()[:10])
    except ValueError:
        return []
    try:
        e = date.fromisoformat((end_date or "").strip()[:10]) if end_date else s
    except ValueError:
        e = s
    if e < s:
        s, e = e, s

    seen: List[int] = []
    cur = date(s.year, s.month, 1)
    end_month = date(e.year, e.month, 1)
    while cur <= end_month and len(seen) < 12:
        if cur.month not in seen:
            seen.append(cur.month)
        if cur.month == 12:
            cur = date(cur.year + 1, 1, 1)
        else:
            cur = date(cur.year, cur.month + 1, 1)
    return seen


def summarize_climate(
    climate: Optional[Dict[str, Any]],
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Attach trip-window summary (high/low °F & label) to monthly climate data."""
    if not climate or not climate.get("months"):
        return None
    months_map: Dict[str, Dict[str, int]] = climate["months"]
    trip_months = [m for m in _months_in_range(start_date, end_date) if str(m) in months_map]

    if trip_months:
        sel = trip_months
        if len(sel) == 1:
            label = f"{MONTH_ABBR[sel[0]]} avg"
        elif len(sel) == 2:
            label = f"{MONTH_ABBR[sel[0]]}–{MONTH_ABBR[sel[1]]} avg"
        else:
            label = f"{MONTH_ABBR[sel[0]]}–{MONTH_ABBR[sel[-1]]} avg"
    else:
        sel = [m for m in (6, 7, 8) if str(m) in months_map] or [int(k) for k in sorted(months_map, key=int)]
        label = "Jun–Aug avg" if set(sel) == {6, 7, 8} else "Typical avg"

    avg_hi = round(sum(months_map[str(m)]["high_f"] for m in sel) / len(sel))
    avg_lo = round(sum(months_map[str(m)]["low_f"] for m in sel) / len(sel))

    return {
        "label": label,
        "high_f": avg_hi,
        "low_f": avg_lo,
        "trip_months": trip_months,
        "elevation_ft": climate.get("elevation_ft"),
        "years": climate.get("years"),
        "source": "Open-Meteo (5-yr avg)",
        "months": months_map,
    }


def get_monthly_climate(lat: Any, lon: Any) -> Optional[Dict[str, Any]]:
    """Fetch or return cached 5-year monthly average highs/lows (°F) for coordinates."""
    v_lat = _to_valid_coord(lat, -90.0, 90.0)
    v_lon = _to_valid_coord(lon, -180.0, 180.0)
    if v_lat is None or v_lon is None:
        return None

    # Round to 0.02° (~1.4 mi) to keep mountain elevation accurate while caching well.
    r_lat = round(round(v_lat / 0.02) * 0.02, 2)
    r_lon = round(round(v_lon / 0.02) * 0.02, 2)
    cache_key = f"__climate_v1__:{r_lat}:{r_lon}"

    cached = get_cached_campground(cache_key, max_age_seconds=_CLIMATE_CACHE_TTL)
    if cached and cached.get("months"):
        return cached

    end_year = date.today().year - 1
    start_year = end_year - 4
    try:
        resp = requests.get(
            "https://archive-api.open-meteo.com/v1/archive",
            params={
                "latitude": r_lat,
                "longitude": r_lon,
                "start_date": f"{start_year}-01-01",
                "end_date": f"{end_year}-12-31",
                "daily": "temperature_2m_max,temperature_2m_min",
                "temperature_unit": "fahrenheit",
                "timezone": "auto",
            },
            timeout=12,
        )
        resp.raise_for_status()
        payload = resp.json() or {}
    except Exception as exc:
        logger.warning("Open-Meteo climate lookup failed for (%s, %s): %s", r_lat, r_lon, exc)
        return None

    months = compute_monthly_normals(payload.get("daily") or {})
    if not months:
        return None

    elev_m = payload.get("elevation")
    elev_ft = round(float(elev_m) * 3.28084) if isinstance(elev_m, (int, float)) else None
    data = {
        "lat": r_lat,
        "lon": r_lon,
        "elevation_ft": elev_ft,
        "years": f"{start_year}–{end_year}",
        "months": months,
    }
    set_cached_campground(cache_key, data)
    return data
