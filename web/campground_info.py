"""
Campground & campsite metadata fetcher (coordinates, photos, descriptions,
driveway/equipment details, and site-level map pins) with SQLite caching.
"""

import logging
import re
from base64 import b64decode
from datetime import date
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin

import requests

from camply.config import RIDBConfig, ReserveAmericaConfig
from camply.search import CAMPSITE_SEARCH_PROVIDER
from web.db import get_cached_campground, set_cached_campground

logger = logging.getLogger(__name__)

_CACHE_TTL_SECONDS = 7 * 86400  # 7 days
_HTML_TAG_RE = re.compile(r"<[^>]+>")

CANCELLATION_POLICIES: Dict[str, Dict[str, Any]] = {
    "RecreationDotGov": {
        "summary": "$10 cancel fee + non-refundable reservation fee (~$8); late cancels lose 1st night.",
        "bullets": [
            "Before day prior to arrival: Use-fee refund minus $10 cancel fee & non-refundable reservation fee.",
            "Day before or day of arrival: $10 cancel fee + forfeit 1st night's use fee (1-night stays forfeit full use fee).",
            "Cabins / lookouts: Late-cancel window is typically within 14 days of arrival.",
            "No-show: $20 service fee + forfeit 1st night's use fee.",
        ],
        "note": "Individual facilities may set stricter rules — confirm on Recreation.gov before booking.",
        "policy_url": "https://www.recreation.gov/rules-reservation-policies",
    },
    "ColoradoStateParks": {
        "summary": "14+ days: ~$16 total fees ($10 res + $6 cancel); ≤13 days: forfeit 1st night + res fee.",
        "bullets": [
            "14+ days before arrival: Full use-fee refund minus non-refundable $10 reservation & $6 cancel fees.",
            "13 days through arrival day: Forfeit 1st night's use fee + reservation fee.",
            "After arrival: Refund for unused remaining nights only.",
            "No refunds for weather, bugs, fire bans, or low water levels.",
        ],
        "note": "Group sites, cabins, and yurts may have stricter penalties — confirm on CPW before booking.",
        "policy_url": "https://cpw.state.co.us/camping",
    },
    "LarimerCounty": {
        "summary": "6+ days: $15.10 total fees ($8.75 res + $6.35 cancel); ≤5 days: forfeit 1st night + fees.",
        "bullets": [
            "6+ days before arrival: Full use-fee refund minus $8.75 reservation & $6.35 cancel fees.",
            "5 days or less (incl. arrival): Forfeit 1st night's use fee + $6.35 cancel + $8.75 reservation fees.",
            "No refunds for early departures, bad weather, or no-shows (site may be resold after 24h).",
        ],
        "note": "Confirm exact policy terms on larimercamping.com at checkout.",
        "policy_url": "https://www.larimercamping.com/",
    },
    "ReserveAmerica": {
        "summary": "Varies by state park agency — check the official park page before booking.",
        "bullets": [
            "Reservation fees are typically non-refundable, with additional penalties for late cancellations.",
        ],
        "note": "Exact refund deadlines and fees depend on the managing agency.",
        "policy_url": "https://www.reserveamerica.com/",
    },
    "UtahStateParks": {
        "summary": "Booked via ReserveAmerica — reservation fee is non-refundable; late cancels forfeit 1st night.",
        "bullets": [
            "Confirm exact cutoff days (typically 5–14 days depending on site/cabin type) on ReserveAmerica.",
        ],
        "note": "Policies vary by park, group site, and cabin.",
        "policy_url": "https://utahstateparks.reserveamerica.com/",
    },
    "MontanaStateParks": {
        "summary": "Booked via ReserveAmerica — non-refundable booking fee; check cutoff before arrival.",
        "bullets": [
            "Standard cancellations before the cutoff receive use-fee refund minus booking/cancel fees.",
        ],
        "note": "Verify exact refund window on montanastateparks.reserveamerica.com at checkout.",
        "policy_url": "https://montanastateparks.reserveamerica.com/",
    },
    "OregonStateParks": {
        "summary": "Booked via ReserveAmerica — non-refundable reservation fee; late cancels lose 1st night.",
        "bullets": [
            "Standard cancellations incur a transaction/cancellation fee; day-of/late cancellations forfeit 1st night.",
        ],
        "note": "Yurts and cabins often have stricter cancellation windows.",
        "policy_url": "https://oregonstateparks.reserveamerica.com/",
    },
    "NewMexicoStateParks": {
        "summary": "Booked via ReserveAmerica — reservation fee is non-refundable; late cancels forfeit 1st night.",
        "bullets": [
            "Confirm exact cutoff window and fees on newmexicostateparks.reserveamerica.com before booking.",
        ],
        "note": "Rules differ for standard sites, utility hookups, and group shelters.",
        "policy_url": "https://newmexicostateparks.reserveamerica.com/",
    },
    "ArizonaStateParks": {
        "summary": "Booked via ArizonaStateParks.com — reservation fee is non-refundable; cancel fees vary by notice.",
        "bullets": [
            "Verify exact cancellation window and cabin/site penalties on azstateparks.com at checkout.",
        ],
        "note": "Cabins and group sites typically have stricter refund deadlines.",
        "policy_url": "https://azstateparks.com/",
    },
    "ReserveCalifornia": {
        "summary": "Booked via ReserveCalifornia — cancellation fee applies; late cancels forfeit 1st night.",
        "bullets": [
            "Standard reservation fee is non-refundable; check exact deadline on ReserveCalifornia.",
        ],
        "note": "Verify policy rules on reservecalifornia.com at checkout.",
        "policy_url": "https://www.reservecalifornia.com/",
    },
    "ReserveNevada": {
        "summary": "Booked via ReserveNevada — reservation fees are non-refundable; check park-specific cutoff.",
        "bullets": [
            "Confirm exact refund deadlines and fees on reservenevada.com before booking.",
        ],
        "note": "Rules differ between standard sites, cabins, and group areas.",
        "policy_url": "https://reservenevada.com/",
    },
    "WyomingStateParks": {
        "summary": "Booked via reserve.wyoming.gov — check park-specific cancellation fees and cutoffs.",
        "bullets": [
            "Reservation fees are generally non-refundable; verify late-cancel deadlines before booking.",
        ],
        "note": "Policies vary by state park and cabin/shelter type.",
        "policy_url": "https://reserve.wyoming.gov/",
    },
    "OregonMetro": {
        "summary": "Booked via Oregon Metro — review park-specific cancellation policy at checkout.",
        "bullets": [],
        "note": "Check exact cutoff and refund rules on reservemetro.usedirect.com.",
        "policy_url": "https://reservemetro.usedirect.com/",
    },
    "GoingToCamp": {
        "summary": "Provincial/National park rules apply (WA State Parks, BC Parks, or Parks Canada).",
        "bullets": [
            "Reservation fees are typically non-refundable; penalties increase closer to arrival date.",
        ],
        "note": "Check exact cancellation terms on the park's official reservation page (GoingToCamp / BC Parks / Parks Canada).",
        "policy_url": "https://reservation.pc.gc.ca/",
    },
}


def _cancellation_policy_for(provider_name: str, description: str = "") -> Dict[str, Any]:
    base = dict(
        CANCELLATION_POLICIES.get(provider_name)
        or {
            "summary": "Check the official reservation site for cancellation fees and deadlines.",
            "bullets": [],
            "note": "",
            "policy_url": "",
        }
    )
    if description:
        match = re.search(r"([^.!?]*\b(?:cancel|refund)\w*[^.!?]*[.!?])", description, re.IGNORECASE)
        if match:
            base["facility_note"] = match.group(1).strip()
    return base


def _strip_html(raw: Optional[str], max_len: int = 900) -> str:
    if not raw:
        return ""
    text = _HTML_TAG_RE.sub(" ", str(raw))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_len:
        return text[: max_len - 1].rstrip() + "…"
    return text


def _ridb_headers() -> Dict[str, str]:
    api_key = RIDBConfig.API_KEY
    if isinstance(api_key, bytes):
        api_key = b64decode(api_key).decode("utf-8")
    return {"accept": "application/json", "apikey": str(api_key)}


def _safe_float(val: Any) -> Optional[float]:
    try:
        f = float(val)
        return f if f != 0.0 else None
    except (TypeError, ValueError):
        return None


def _safe_int(val: Any) -> Optional[int]:
    try:
        text = str(val).strip()
        if not text:
            return None
        return int(float(text))
    except (TypeError, ValueError):
        return None


def _parse_ridb_campsite(raw: Dict[str, Any]) -> Dict[str, Any]:
    site_id = int(raw["CampsiteID"])
    attrs = raw.get("ATTRIBUTES") or []
    max_vehicle_len: Optional[int] = None
    driveway_len: Optional[int] = None
    driveway_entry = ""
    hookups: List[str] = []
    pets = ""
    electric_val = ""
    water_val = ""
    sewer_val = ""
    for attr in attrs:
        name = str(attr.get("AttributeName") or "").strip()
        val = str(attr.get("AttributeValue") or "").strip()
        low = name.lower()
        if low == "max vehicle length":
            max_vehicle_len = _safe_int(val)
        elif low == "driveway length":
            driveway_len = _safe_int(val)
        elif low == "driveway entry" and val:
            driveway_entry = val
        elif low == "pets allowed" and val:
            pets = val
        elif "electricity" in low and val:
            electric_val = val
            if val.lower() not in ("no", "none", "0", "false"):
                hookups.append(f"Electric: {val}")
        elif "water hookup" in low and val:
            water_val = val
            if val.lower() not in ("no", "none", "0", "false"):
                hookups.append(f"Water: {val}")
        elif "sewer hookup" in low and val:
            sewer_val = val
            if val.lower() not in ("no", "none", "0", "false"):
                hookups.append(f"Sewer: {val}")
        elif "hookup" in low and val and val.lower() not in ("no", "none", "0", "false"):
            hookups.append(f"{name}: {val}")

    ctype_str = str(raw.get("CampsiteType") or "")
    ctype_low = ctype_str.lower()
    has_electric: Optional[bool] = None
    if electric_val:
        has_electric = electric_val.lower() not in ("no", "none", "0", "false")
    elif "nonelectric" in ctype_low or "non-electric" in ctype_low:
        has_electric = False
    elif "electric" in ctype_low:
        has_electric = True

    has_water_hookup: Optional[bool] = None
    if water_val:
        has_water_hookup = water_val.lower() not in ("no", "none", "0", "false")

    permitted_equipment: List[Dict[str, Any]] = []
    for eq in raw.get("PERMITTEDEQUIPMENT") or []:
        eq_name = str(eq.get("EquipmentName") or "").strip()
        if eq_name:
            permitted_equipment.append(
                {
                    "name": eq_name,
                    "max_length": _safe_int(eq.get("MaxLength")),
                }
            )

    media = raw.get("ENTITYMEDIA") or []
    photos: List[Dict[str, str]] = []
    for m in media:
        url = str(m.get("URL") or "").strip()
        if url:
            photos.append({"url": url, "title": str(m.get("Title") or "").strip()})

    max_len = max_vehicle_len or driveway_len
    if max_len is None and permitted_equipment:
        eq_lens = [e["max_length"] for e in permitted_equipment if e.get("max_length")]
        if eq_lens:
            max_len = max(eq_lens)

    return {
        "id": site_id,
        "name": str(raw.get("CampsiteName") or site_id),
        "loop": str(raw.get("Loop") or ""),
        "type": str(raw.get("CampsiteType") or ""),
        "use_type": str(raw.get("TypeOfUse") or ""),
        "accessible": bool(raw.get("CampsiteAccessible")),
        "reservable": bool(raw.get("CampsiteReservable", True)),
        "lat": _safe_float(raw.get("CampsiteLatitude")),
        "lon": _safe_float(raw.get("CampsiteLongitude")),
        "max_length": max_len,
        "driveway_length": driveway_len,
        "driveway_entry": driveway_entry,
        "pets": pets,
        "hookups": hookups,
        "has_electric": has_electric,
        "has_water_hookup": has_water_hookup,
        "electric_detail": electric_val,
        "permitted_equipment": permitted_equipment,
        "photo_url": photos[0]["url"] if photos else "",
        "photos": photos[:4],
        "booking_url": f"https://www.recreation.gov/camping/campsites/{site_id}",
    }


def _site_sort_key(site: Dict[str, Any]):
    name = str(site.get("name") or "")
    match = re.search(r"(\d+)", name)
    num = int(match.group(1)) if match else 999999
    return (str(site.get("loop") or ""), num, name)


def fetch_recdotgov_details(facility_id: int) -> Dict[str, Any]:
    """Fetch campground + campsite metadata, photos, and GPS pins from the official RIDB API."""
    headers = _ridb_headers()
    fac_resp = requests.get(
        f"https://ridb.recreation.gov/api/v1/facilities/{facility_id}?full=true",
        headers=headers,
        timeout=15,
    )
    fac_resp.raise_for_status()
    fac = fac_resp.json()

    photos: List[Dict[str, str]] = []
    for m in fac.get("MEDIA") or []:
        url = str(m.get("URL") or "").strip()
        if url and str(m.get("MediaType") or "Image").lower() == "image":
            photos.append({"url": url, "title": str(m.get("Title") or "").strip()})

    campsites: List[Dict[str, Any]] = []
    offset = 0
    limit = 50
    max_sites = 300
    while offset < max_sites:
        cs_resp = requests.get(
            f"https://ridb.recreation.gov/api/v1/facilities/{facility_id}/campsites",
            params={"limit": limit, "offset": offset},
            headers=headers,
            timeout=15,
        )
        if not cs_resp.ok:
            logger.warning("RIDB campsites fetch failed for %s (offset=%s): %s", facility_id, offset, cs_resp.status_code)
            break
        body = cs_resp.json()
        batch = body.get("RECDATA") or []
        for raw_site in batch:
            try:
                campsites.append(_parse_ridb_campsite(raw_site))
            except Exception as exc:
                logger.debug("Skipping unparseable RIDB campsite: %s", exc)
        total = int((body.get("METADATA") or {}).get("RESULTS", {}).get("TOTAL_COUNT") or 0)
        offset += len(batch)
        if not batch or offset >= total:
            break

    campsites.sort(key=_site_sort_key)
    has_site_map = any(s.get("lat") is not None and s.get("lon") is not None for s in campsites)
    lat = _safe_float(fac.get("FacilityLatitude"))
    lon = _safe_float(fac.get("FacilityLongitude"))
    if (lat is None or lon is None) and has_site_map:
        first_pin = next(s for s in campsites if s.get("lat") is not None and s.get("lon") is not None)
        lat, lon = first_pin["lat"], first_pin["lon"]

    return {
        "provider": "RecreationDotGov",
        "provider_label": "Federal",
        "facility_id": int(facility_id),
        "name": str(fac.get("FacilityName") or f"Campground #{facility_id}").title(),
        "lat": lat,
        "lon": lon,
        "description": _strip_html(fac.get("FacilityDescription")),
        "amenities": _extract_amenities(_strip_html(fac.get("FacilityDescription"), max_len=20000), campsites),
        "directions": _strip_html(fac.get("FacilityDirections"), max_len=450),
        "phone": str(fac.get("FacilityPhone") or "").strip(),
        "fees": _strip_html(fac.get("FacilityUseFeeDescription"), max_len=300),
        "stay_limit": str(fac.get("StayLimit") or "").strip(),
        "ada_access": str(fac.get("FacilityAdaAccess") or "").strip(),
        "official_url": f"https://www.recreation.gov/camping/campgrounds/{facility_id}",
        "map_url": str(fac.get("FacilityMapURL") or "").strip() or f"https://www.recreation.gov/camping/campgrounds/{facility_id}",
        "photos": photos[:12],
        "campsites": campsites,
        "has_site_map": has_site_map,
    }


def _reserve_america_base_host(provider_name: str, provider_obj: Any) -> str:
    url = getattr(provider_obj, "booking_base_url", "") or ""
    if url.startswith("http"):
        from urllib.parse import urlparse

        parsed = urlparse(url)
        return f"{parsed.scheme}://{parsed.netloc}"
    if provider_name == "LarimerCounty":
        return "https://www.larimercamping.com"
    return "https://www.reserveamerica.com"


_ADOBE_ENTITIES = {
    "&ns_svg;": "http://www.w3.org/2000/svg",
    "&ns_xlink;": "http://www.w3.org/1999/xlink",
    "&ns_flows;": "http://ns.adobe.com/Flows/1.0/",
    "&ns_extend;": "http://ns.adobe.com/Extensibility/1.0/",
    "&ns_ai;": "http://ns.adobe.com/AdobeIllustrator/10.0/",
    "&ns_graphs;": "http://ns.adobe.com/Graphs/1.0/",
    "&ns_vars;": "http://ns.adobe.com/Variables/1.0/",
    "&ns_imrep;": "http://ns.adobe.com/ImageReplacement/1.0/",
    "&ns_sfw;": "http://ns.adobe.com/SaveForWeb/1.0/",
    "&ns_custom;": "http://ns.adobe.com/GenericCustomNamespace/1.0/",
    "&ns_adobe_xpath;": "http://ns.adobe.com/XPath/1.0/",
}


def sanitize_svg_map(raw_svg: str) -> Tuple[str, int, int]:
    """
    Strip Adobe Illustrator private blobs, DTD/entities, scripts, and event handlers
    from a ReserveAmerica SVG map so it renders safely as a standalone image.
    Returns (clean_svg, width, height).
    """
    if not raw_svg or "<svg" not in raw_svg.lower():
        return "", 0, 0

    svg = raw_svg
    # Extract any internal <!ENTITY name "http://..."> declarations before stripping DOCTYPE.
    dynamic_entities: Dict[str, str] = {}
    for m in re.finditer(r'<!ENTITY\s+([A-Za-z_][\w.-]*)\s+"(https?://[^"]+)"\s*>', svg, flags=re.I):
        dynamic_entities[f"&{m.group(1)};"] = m.group(2)

    svg = re.sub(r"<!DOCTYPE\b[^>]*\[.*?\]>", "", svg, flags=re.S | re.I)
    svg = re.sub(r"<!DOCTYPE\b[^>]*>", "", svg, flags=re.I)
    for ent, uri in {**_ADOBE_ENTITIES, **dynamic_entities}.items():
        svg = svg.replace(ent, uri)

    # Strip large Adobe Illustrator private metadata & unsafe tags/attributes.
    svg = re.sub(r"<i:pgf\b[^>]*>.*?</i:pgf>", "", svg, flags=re.S | re.I)
    svg = re.sub(r"<i:pgfRef\b[^>]*/?>", "", svg, flags=re.S | re.I)
    svg = re.sub(r"<foreignObject\b[^>]*>.*?</foreignObject>", "", svg, flags=re.S | re.I)
    svg = re.sub(r"<script\b[^>]*>.*?</script>", "", svg, flags=re.S | re.I)
    svg = re.sub(r"<style\b[^>]*>.*?</style>", "", svg, flags=re.S | re.I)
    svg = re.sub(r"\s+on[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*')", "", svg, flags=re.I)
    svg = re.sub(r"javascript:", "", svg, flags=re.I)

    # Determine canvas dimensions from viewBox (preferred) or width/height attrs.
    width, height = 1000, 1000
    vb_match = re.search(r'viewBox\s*=\s*["\']([^"\']+)["\']', svg, flags=re.I)
    if vb_match:
        parts = [p for p in re.split(r"[\s,]+", vb_match.group(1).strip()) if p]
        if len(parts) == 4:
            try:
                w = int(round(float(parts[2])))
                h = int(round(float(parts[3])))
                if w > 0 and h > 0:
                    width, height = w, h
            except ValueError:
                pass
    else:
        w_m = re.search(r'<svg[^>]*\bwidth\s*=\s*["\']([\d.]+)', svg, flags=re.I)
        h_m = re.search(r'<svg[^>]*\bheight\s*=\s*["\']([\d.]+)', svg, flags=re.I)
        if w_m and h_m:
            try:
                width = max(1, int(round(float(w_m.group(1)))))
                height = max(1, int(round(float(h_m.group(1)))))
            except ValueError:
                pass

    return svg.strip(), width, height


def _ra_attr_map(raw_details: Dict[str, Any]) -> Dict[str, str]:
    attrs: Dict[str, str] = {}
    for item in raw_details.get("keySiteAttributes") or []:
        label = str(item.get("label") or "").strip().lower()
        val = str(item.get("value") or "").strip()
        if label and val:
            attrs[label] = val
    for item in raw_details.get("attributes") or []:
        name = str(item.get("name") or item.get("attributeName") or "").strip().lower()
        vals = item.get("displayValue") or item.get("value") or []
        val_str = ", ".join(str(v).strip() for v in vals if str(v).strip()) if isinstance(vals, list) else str(vals).strip()
        if name and val_str and name not in attrs:
            attrs[name] = val_str
    return attrs


def _parse_ra_campsite(
    rec: Dict[str, Any],
    site_pos: Optional[Dict[str, Any]],
    host: str,
    park_url: str,
) -> Dict[str, Any]:
    site_id = int(rec["id"])
    det = rec.get("details") or {}
    attrs = _ra_attr_map(det)

    site_name = str(det.get("siteCode") or rec.get("name") or site_id).strip()
    loop_name = str(det.get("loopName") or "").strip()
    site_type = str(rec.get("prodGrpName") or "").strip()
    prod_info = rec.get("prodInfo") or {}
    use_type = str(prod_info.get("typeOfUseLabel") or prod_info.get("typeOfUse") or "").strip()

    max_len = _safe_int(
        attrs.get("max vehicle length")
        or attrs.get("max driveway length")
        or attrs.get("driveway length")
    )
    if max_len is not None and max_len <= 0:
        max_len = None

    driveway_entry = attrs.get("driveway entry") or attrs.get("site access") or ""
    pets = attrs.get("pets allowed") or ""
    accessible = any(
        "yes" in str(attrs.get(k, "")).lower() or "true" in str(attrs.get(k, "")).lower()
        for k in ("ada access", "accessible")
    )

    elec_val = attrs.get("electricity hookup") or attrs.get("electric hookup") or attrs.get("electric") or ""
    water_val = attrs.get("water hookup") or attrs.get("drinking water") or ""
    sewer_val = attrs.get("sewer hookup") or ""

    has_electric: Optional[bool] = None
    if elec_val:
        el = elec_val.lower()
        if el in ("no", "none", "n/a", "0", "non-electric"):
            has_electric = False
        else:
            has_electric = True

    has_water_hookup: Optional[bool] = None
    if water_val:
        wl = water_val.lower()
        if wl in ("no", "none", "n/a"):
            has_water_hookup = False
        elif "yes" in wl or "hookup" in wl or "city" in wl:
            has_water_hookup = True

    hookups: List[str] = []
    if has_electric:
        hookups.append(f"Electric ({elec_val})")
    if has_water_hookup:
        hookups.append("Water")
    if sewer_val and sewer_val.lower() not in ("no", "none", "n/a"):
        hookups.append("Sewer")

    raw_img = str(det.get("imageURL") or "").strip()
    photo_url = ""
    if raw_img:
        full_img = urljoin(host, raw_img.replace("//", "/")) if raw_img.startswith("/") else raw_img
        photo_url = full_img.replace("/180x120.jpg", "/540x360.jpg")

    cross_url = str(det.get("crossOverURL") or "").strip()
    if cross_url.startswith("/"):
        booking_url = urljoin(host, cross_url)
    elif cross_url.startswith("http"):
        booking_url = cross_url
    else:
        booking_url = park_url

    map_x = _safe_float((site_pos or {}).get("x"))
    map_y = _safe_float((site_pos or {}).get("y"))

    return {
        "id": site_id,
        "name": site_name,
        "loop": loop_name,
        "type": site_type,
        "use_type": use_type,
        "accessible": accessible,
        "reservable": bool(rec.get("reservableType", "RESERVABLE")),
        "lat": None,
        "lon": None,
        "map_x": map_x,
        "map_y": map_y,
        "max_length": max_len,
        "driveway_length": max_len,
        "driveway_entry": driveway_entry,
        "pets": pets,
        "hookups": hookups,
        "has_electric": has_electric,
        "has_water_hookup": has_water_hookup,
        "electric_detail": elec_val,
        "permitted_equipment": [],
        "photo_url": photo_url,
        "photos": [{"url": photo_url, "title": f"Site {site_name}"}] if photo_url else [],
        "booking_url": booking_url,
    }


def _fetch_ra_map_and_campsites(
    provider_name: str,
    provider_obj: Any,
    contract_code: str,
    facility_id: int,
    host: str,
    park_url: str,
) -> Dict[str, Any]:
    """
    Fetch campsites, (x, y) SVG pin coordinates, amenity pins, and sanitized SVG map
    from ReserveAmerica's products endpoint (available for Colorado State Parks, etc.).
    """
    result: Dict[str, Any] = {
        "campsites": [],
        "has_site_map": False,
        "map_mode": "none",
        "svg_map_url": "",
        "svg_width": 0,
        "svg_height": 0,
        "map_amenities": [],
    }
    if not contract_code:
        return result

    provider_obj.authenticate()
    url = f"{ReserveAmericaConfig.PRODUCTS_ENDPOINT}/{contract_code}/{facility_id}/campsites"
    # Use an upcoming mid-summer date (ReserveAmerica returns HTTP 417 for past dates).
    today = date.today()
    ref_date = date(today.year, 7, 1) if today < date(today.year, 6, 15) else date(today.year + 1, 7, 1)

    site_positions: Dict[str, Dict[str, Any]] = {}
    map_amenities: List[Dict[str, Any]] = []
    svg_clean = ""
    svg_w, svg_h = 0, 0
    raw_records: List[Dict[str, Any]] = []

    max_pages = 25
    for page in range(max_pages):
        resp = provider_obj.session.get(
            url,
            params={
                "displayGISMap": "true",
                "rcp": page,
                "next": "false",
                "fc": "false",
                "arv": ref_date.strftime(ReserveAmericaConfig.DATE_FORMAT),
                "lsy": 1,
            },
            timeout=20,
        )
        if not resp.ok:
            logger.warning("RA map/campsites fetch failed for %s/%s page %s: %s", contract_code, facility_id, page, resp.status_code)
            break
        data = resp.json() or {}
        if page == 0:
            rm = data.get("resultsMap") or {}
            raw_svg = rm.get("svgDefinition") or ""
            if raw_svg:
                svg_clean, svg_w, svg_h = sanitize_svg_map(raw_svg)
            for asset in rm.get("assets") or []:
                cat = str(asset.get("category") or "").upper()
                if cat == "SITE":
                    for item in asset.get("items") or []:
                        pos = item.get("position")
                        key = str(item.get("key") or "")
                        if key and pos and pos.get("x") is not None and pos.get("y") is not None:
                            site_positions[key] = pos
                elif cat == "AMENITY":
                    for item in asset.get("items") or []:
                        pos = item.get("position")
                        label = str(item.get("label") or "").strip()
                        if label and pos and pos.get("x") is not None and pos.get("y") is not None:
                            map_amenities.append(
                                {
                                    "label": label,
                                    "map_x": _safe_float(pos.get("x")),
                                    "map_y": _safe_float(pos.get("y")),
                                }
                            )
        batch = data.get("records") or []
        raw_records.extend(batch)
        ctrl = data.get("control") or {}
        total_pages = int(data.get("totalPages") or 1)
        if not batch or int(ctrl.get("currentPage", page)) >= (total_pages - 1):
            break

    campsites: List[Dict[str, Any]] = []
    seen_ids = set()
    for rec in raw_records:
        try:
            sid = int(rec["id"])
        except (KeyError, TypeError, ValueError):
            continue
        if sid in seen_ids:
            continue
        seen_ids.add(sid)
        campsites.append(_parse_ra_campsite(rec, site_positions.get(str(sid)), host, park_url))

    campsites.sort(key=_site_sort_key)
    has_svg_pins = bool(svg_clean) and svg_w > 0 and svg_h > 0 and any(
        s.get("map_x") is not None and s.get("map_y") is not None for s in campsites
    )
    if has_svg_pins:
        set_cached_campground(f"__ra_svg__:{provider_name}:{int(facility_id)}", {"svg": svg_clean})
        result.update(
            {
                "has_site_map": True,
                "map_mode": "svg",
                "svg_map_url": f"/api/campgrounds/{provider_name}/{int(facility_id)}/map.svg",
                "svg_width": svg_w,
                "svg_height": svg_h,
            }
        )
    result["campsites"] = campsites
    result["map_amenities"] = map_amenities
    return result


def get_campground_svg_map(provider: str, facility_id: int) -> Optional[str]:
    """Return cached sanitized SVG map XML for a ReserveAmerica campground."""
    provider_name = provider.strip()
    if provider_name not in CAMPSITE_SEARCH_PROVIDER:
        return None
    cache_key = f"__ra_svg__:{provider_name}:{int(facility_id)}"
    cached = get_cached_campground(cache_key, max_age_seconds=_CACHE_TTL_SECONDS)
    if cached and cached.get("svg"):
        return str(cached["svg"])
    # Trigger details refresh to populate the SVG cache.
    details = get_campground_details(provider_name, int(facility_id), refresh=True)
    if details.get("map_mode") != "svg":
        return None
    cached = get_cached_campground(cache_key, max_age_seconds=_CACHE_TTL_SECONDS)
    return str(cached["svg"]) if cached and cached.get("svg") else None


def fetch_reserve_america_details(provider_name: str, facility_id: int) -> Dict[str, Any]:
    """Fetch park-level coordinates, description, thumbnail, official URL, and interactive SVG site map."""
    search_cls = CAMPSITE_SEARCH_PROVIDER[provider_name]
    provider_obj = search_cls.provider_class()
    facilities = provider_obj.find_campgrounds(campground_id=[facility_id], verbose=False, log=False) or []
    fac = facilities[0] if facilities else None
    rec = getattr(provider_obj, "reserveamerica_records", {}).get(facility_id)
    details = (rec.dict().get("details") or {}) if rec else {}
    host = _reserve_america_base_host(provider_name, provider_obj)
    contract_code = str(details.get("contrCode") or getattr(provider_obj, "contract_code", "") or "").strip()

    lat, lon = None, None
    if fac and getattr(fac, "coordinates", None):
        lat = _safe_float(fac.coordinates[0])
        lon = _safe_float(fac.coordinates[1])

    base_url = str(details.get("baseURL") or "").strip()
    if base_url and base_url.startswith("/"):
        official_url = urljoin(host, base_url)
    elif base_url.startswith("http"):
        official_url = base_url
    else:
        official_url = host

    photos: List[Dict[str, str]] = []
    img_url = str(details.get("imageURL") or "").strip()
    if img_url:
        full_img = urljoin(host, img_url) if img_url.startswith("/") else img_url
        full_img_lg = full_img.replace("/180x120.jpg", "/540x360.jpg")
        photos.append({"url": full_img_lg, "title": str(getattr(fac, "facility_name", "") or "Park photo")})

    label = {
        "ColoradoStateParks": "CO State Park",
        "LarimerCounty": "Larimer County",
        "UtahStateParks": "UT State Park",
        "MontanaStateParks": "MT State Park",
        "OregonStateParks": "OR State Park",
        "NewMexicoStateParks": "NM State Park",
        "ReserveAmerica": "ReserveAmerica",
    }.get(provider_name, provider_name)

    map_info: Dict[str, Any] = {
        "campsites": [],
        "has_site_map": False,
        "map_mode": "none",
        "svg_map_url": "",
        "svg_width": 0,
        "svg_height": 0,
        "map_amenities": [],
    }
    try:
        map_info = _fetch_ra_map_and_campsites(
            provider_name=provider_name,
            provider_obj=provider_obj,
            contract_code=contract_code,
            facility_id=int(facility_id),
            host=host,
            park_url=official_url,
        )
    except Exception as exc:
        logger.warning("Failed fetching RA SVG map/campsites for %s/%s: %s", provider_name, facility_id, exc)

    amenity_text = " ".join(a.get("label", "") for a in map_info.get("map_amenities") or [])
    combined_desc = _strip_html(details.get("description"))
    amenities = _extract_amenities(f"{combined_desc} {amenity_text}", map_info.get("campsites") or [])

    return {
        "provider": provider_name,
        "provider_label": label,
        "facility_id": int(facility_id),
        "name": str(getattr(fac, "facility_name", None) or details.get("name") or f"Campground #{facility_id}"),
        "lat": lat,
        "lon": lon,
        "description": combined_desc,
        "amenities": amenities,
        "directions": "",
        "phone": "",
        "fees": "",
        "stay_limit": "",
        "ada_access": "",
        "official_url": official_url,
        "map_url": official_url,
        "photos": photos,
        "campsites": map_info["campsites"],
        "has_site_map": map_info["has_site_map"],
        "map_mode": map_info["map_mode"],
        "svg_map_url": map_info["svg_map_url"],
        "svg_width": map_info["svg_width"],
        "svg_height": map_info["svg_height"],
        "map_amenities": map_info["map_amenities"],
    }


def _extract_amenities(description: str, campsites: List[Dict[str, Any]]) -> Dict[str, Dict[str, str]]:
    """Derive honest park-level electric, fresh water, and dump station info."""
    desc = (description or "").lower()

    # 1. Electric
    elec_sites = [s for s in campsites if s.get("has_electric") is True]
    nonelec_sites = [s for s in campsites if s.get("has_electric") is False]
    if elec_sites:
        electric = {"status": "yes", "detail": f"Yes ({len(elec_sites)} site{'s' if len(elec_sites) != 1 else ''})"}
    elif re.search(r"are there electric hookups available\?\s*yes|\b\d+\s+(?:camp)?sites?\s+(?:have|with)\s+electric", desc):
        electric = {"status": "yes", "detail": "Yes (select sites)"}
    elif re.search(r"\bno electric\b|\bnonelectric\b|\bnon-electric\b|\bno hookups?\b|\bwithout hookups?\b", desc):
        electric = {"status": "no", "detail": "No"}
    elif campsites and nonelec_sites and len(nonelec_sites) == len(campsites):
        electric = {"status": "no", "detail": "No"}
    elif re.search(r"\belectric(?:al)? hookups?\b|\b(?:30|50)[ -]?amp\b", desc):
        electric = {"status": "yes", "detail": "Available"}
    else:
        electric = {"status": "unknown", "detail": "Check site"}

    # 2. Fresh / Drinking Water
    water_sites = [s for s in campsites if s.get("has_water_hookup") is True]
    if water_sites:
        water = {"status": "yes", "detail": f"Hookups ({len(water_sites)} sites)"}
    elif re.search(r"\bno (?:drinking|potable|fresh|running)?\s*water\b|\bbring your own water\b|\bwithout (?:drinking|potable)?\s*water\b", desc):
        water = {"status": "no", "detail": "No"}
    elif re.search(r"\b(?:drinking|potable|fresh) water\b|\bwater spigot|\bwater (?:is|are) (?:available|provided)\b|\bwater fill\b", desc):
        water = {"status": "yes", "detail": "Yes"}
    else:
        water = {"status": "unknown", "detail": "Check site"}

    # 3. Dump Station
    if re.search(r"\bno (?:rv )?dump(?:ing)? station\b|\bno sanitary dump\b", desc):
        dump = {"status": "no", "detail": "No"}
    elif re.search(r"\bdump(?:ing)? station\b|\bsanitary dump\b|\brv dump\b", desc):
        dump = {"status": "yes", "detail": "Yes"}
    else:
        dump = {"status": "unknown", "detail": "Check site"}

    return {"electric": electric, "water": water, "dump": dump}


def get_campground_details(provider: str, facility_id: int, refresh: bool = False) -> Dict[str, Any]:
    """Return cached or freshly fetched campground details, photos, and site pins."""
    provider_name = provider.strip()
    if provider_name not in CAMPSITE_SEARCH_PROVIDER:
        raise ValueError(f"Unsupported provider: {provider_name}")

    cache_key = f"{provider_name}:{int(facility_id)}"
    if not refresh:
        cached = get_cached_campground(cache_key, max_age_seconds=_CACHE_TTL_SECONDS)
        if cached and cached.get("amenities_v") == 3:
            cached["cancellation_policy"] = _cancellation_policy_for(
                provider_name, cached.get("description", "")
            )
            return cached

    if provider_name == "RecreationDotGov":
        data = fetch_recdotgov_details(int(facility_id))
    elif provider_name in (
        "ColoradoStateParks",
        "LarimerCounty",
        "UtahStateParks",
        "MontanaStateParks",
        "OregonStateParks",
        "NewMexicoStateParks",
        "ReserveAmerica",
    ):
        data = fetch_reserve_america_details(provider_name, int(facility_id))
    else:
        search_cls = CAMPSITE_SEARCH_PROVIDER[provider_name]
        provider_obj = search_cls.provider_class()
        facilities = []
        if provider_name != "GoingToCamp":
            facilities = provider_obj.find_campgrounds(campground_id=[int(facility_id)], verbose=False, log=False) or []
        fac = facilities[0] if facilities else None
        coords = getattr(fac, "coordinates", None) if fac else None
        official_url = getattr(provider_obj, "campground_url", "") or ""
        if fac and hasattr(provider_obj, "get_booking_url"):
            try:
                official_url = provider_obj.get_booking_url(
                    recreation_area_id=fac.recreation_area_id,
                    facility_id=fac.facility_id,
                )
            except Exception:
                pass
        data = {
            "provider": provider_name,
            "provider_label": provider_name,
            "facility_id": int(facility_id),
            "name": str(getattr(fac, "facility_name", None) or f"Campground #{facility_id}"),
            "lat": _safe_float(coords[0]) if coords else None,
            "lon": _safe_float(coords[1]) if coords else None,
            "description": "",
            "directions": "",
            "phone": "",
            "fees": "",
            "stay_limit": "",
            "ada_access": "",
            "official_url": official_url,
            "map_url": official_url,
            "photos": [],
            "campsites": [],
            "has_site_map": False,
        }

    data["cancellation_policy"] = _cancellation_policy_for(
        provider_name, data.get("description", "")
    )
    if "amenities" not in data:
        data["amenities"] = _extract_amenities(
            data.get("description", ""),
            data.get("campsites") or [],
        )
    data["amenities_v"] = 3
    set_cached_campground(cache_key, data)
    return data
