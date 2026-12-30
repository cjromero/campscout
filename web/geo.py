"""
Geographic helpers: distance calculation, Google Maps driving directions URL
builder, and multi-candidate address geocoding via OpenStreetMap Nominatim.
"""

import math
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import requests

EARTH_RADIUS_MILES = 3958.8


def _to_valid_coord(value: Any, min_val: float, max_val: float) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num < min_val or num > max_val:
        return None
    return num


def haversine_miles(
    lat1: Any,
    lon1: Any,
    lat2: Any,
    lon2: Any,
) -> Optional[float]:
    """Return great-circle distance in statute miles between two WGS84 points."""
    a_lat = _to_valid_coord(lat1, -90.0, 90.0)
    a_lon = _to_valid_coord(lon1, -180.0, 180.0)
    b_lat = _to_valid_coord(lat2, -90.0, 90.0)
    b_lon = _to_valid_coord(lon2, -180.0, 180.0)
    if None in (a_lat, a_lon, b_lat, b_lon):
        return None

    r_lat1, r_lat2 = math.radians(a_lat), math.radians(b_lat)
    d_lat = math.radians(b_lat - a_lat)
    d_lon = math.radians(b_lon - a_lon)
    h = (
        math.sin(d_lat / 2.0) ** 2
        + math.cos(r_lat1) * math.cos(r_lat2) * math.sin(d_lon / 2.0) ** 2
    )
    h = min(1.0, max(0.0, h))
    return EARTH_RADIUS_MILES * 2.0 * math.atan2(math.sqrt(h), math.sqrt(1.0 - h))


def directions_url(
    dest_lat: Any,
    dest_lon: Any,
    home_lat: Any = None,
    home_lon: Any = None,
    travel_mode: str = "driving",
) -> str:
    """
    Build a Google Maps URLs API v1 driving directions URL from home to destination.
    Falls back to a pin search URL if valid home coordinates are not available.
    """
    d_lat = _to_valid_coord(dest_lat, -90.0, 90.0)
    d_lon = _to_valid_coord(dest_lon, -180.0, 180.0)
    if d_lat is None or d_lon is None:
        return ""

    h_lat = _to_valid_coord(home_lat, -90.0, 90.0)
    h_lon = _to_valid_coord(home_lon, -180.0, 180.0)
    if h_lat is not None and h_lon is not None:
        params = {
            "api": "1",
            "origin": f"{h_lat},{h_lon}",
            "destination": f"{d_lat},{d_lon}",
            "travelmode": travel_mode,
        }
        return f"https://www.google.com/maps/dir/?{urlencode(params, safe=',')}"

    params = {"api": "1", "query": f"{d_lat},{d_lon}"}
    return f"https://www.google.com/maps/search/?{urlencode(params, safe=',')}"


def geocode_address(query: str, limit: int = 5) -> Optional[Dict[str, Any]]:
    """
    Resolve an address or city/state via OpenStreetMap Nominatim, returning up to
    `limit` candidates so ambiguous street addresses can be disambiguated.
    """
    cleaned = (query or "").strip()
    if len(cleaned) < 2:
        raise ValueError("Enter at least 2 characters to search.")

    resp = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params={"q": cleaned, "format": "json", "limit": max(1, min(int(limit), 10))},
        headers={"User-Agent": "CampScout/1.0 (LAN campsite portal)"},
        timeout=10,
    )
    resp.raise_for_status()
    hits = resp.json() or []
    if not hits:
        return None

    candidates: List[Dict[str, Any]] = []
    for item in hits:
        lat = _to_valid_coord(item.get("lat"), -90.0, 90.0)
        lon = _to_valid_coord(item.get("lon"), -180.0, 180.0)
        if lat is None or lon is None:
            continue
        candidates.append(
            {
                "display_name": str(item.get("display_name") or cleaned),
                "lat": round(lat, 5),
                "lon": round(lon, 5),
            }
        )
    if not candidates:
        return None

    top = candidates[0]
    return {
        "display_name": top["display_name"],
        "lat": top["lat"],
        "lon": top["lon"],
        "ambiguous": len(candidates) > 1,
        "candidates": candidates,
    }
