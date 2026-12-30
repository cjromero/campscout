"""
Shared notification policy and formatting helpers.
"""

import datetime
import logging
from os import getenv
from typing import Dict, List, Optional, Tuple

from camply.containers import AvailableCampsite

logger = logging.getLogger(__name__)


def _parse_hhmm(value: str) -> Optional[datetime.time]:
    """Parse an HH:MM string into a datetime.time object."""
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        parts = cleaned.split(":")
        if len(parts) != 2:
            return None
        hour, minute = int(parts[0]), int(parts[1])
        return datetime.time(hour=hour, minute=minute)
    except (ValueError, TypeError):
        logger.warning("Invalid quiet hours time value: %s (expected HH:MM)", value)
        return None


def is_in_quiet_hours(now: Optional[datetime.datetime] = None) -> bool:
    """
    Return True if the current local time falls within configured quiet hours.

    Controlled by environment variables:
      - CAMPLY_QUIET_HOURS_START (e.g. "22:00")
      - CAMPLY_QUIET_HOURS_END (e.g. "07:00")
    """
    start_str = getenv("CAMPLY_QUIET_HOURS_START", "").strip()
    end_str = getenv("CAMPLY_QUIET_HOURS_END", "").strip()
    if not start_str or not end_str:
        return False

    start = _parse_hhmm(start_str)
    end = _parse_hhmm(end_str)
    if start is None or end is None or start == end:
        return False

    current = (now or datetime.datetime.now()).time()
    if start < end:
        return start <= current < end
    # Overnight window (e.g., 22:00 -> 07:00)
    return current >= start or current < end


def format_digest_summary(
    campsites: List[AvailableCampsite],
    title_prefix: str = "Camply",
    max_lines: int = 8,
) -> Tuple[str, str, str]:
    """
    Build a concise grouped summary (title, body, primary_url) for multiple campsites.
    """
    count = len(campsites)
    if count == 0:
        return f"{title_prefix}: 0 Sites Found", "No campsites available.", ""

    facilities = sorted({c.facility_name for c in campsites if c.facility_name})
    facility_label = facilities[0] if len(facilities) == 1 else f"{len(facilities)} campgrounds"
    title = f"{title_prefix}: {count} {'site' if count == 1 else 'sites'} at {facility_label}"

    # Group by (facility_name, booking_date, booking_nights)
    grouped: Dict[Tuple[str, str, int], List[AvailableCampsite]] = {}
    for camp in campsites:
        date_str = camp.booking_date.strftime("%a %b %d")
        key = (camp.facility_name, date_str, camp.booking_nights)
        grouped.setdefault(key, []).append(camp)

    lines: List[str] = []
    for (facility, date_str, nights), items in list(grouped.items())[:max_lines]:
        names = [str(item.campsite_site_name) for item in items if item.campsite_site_name]
        preview = ", ".join(names[:4])
        if len(names) > 4:
            preview += f" (+{len(names) - 4} more)"
        if len(facilities) > 1:
            lines.append(f"• {facility} — {date_str} ({nights}n): {len(items)} site(s) [{preview}]")
        else:
            lines.append(f"• {date_str} ({nights}n): {len(items)} site(s) — {preview}")

    remaining_groups = len(grouped) - max_lines
    if remaining_groups > 0:
        lines.append(f"• ...and {remaining_groups} more date group(s)")

    primary_url = campsites[0].booking_url or ""
    if primary_url:
        lines.append(f"Book: {primary_url}")

    return title, "\n".join(lines), primary_url


def extract_vehicle_length(campsite: AvailableCampsite) -> Optional[str]:
    """Extract max vehicle / driveway length from campsite attributes if present."""
    attrs = getattr(campsite, "campsite_attributes", None) or []
    for preferred in ("Max Vehicle Length", "Driveway Length"):
        for attr in attrs:
            name = getattr(attr, "attribute_name", None)
            if name == preferred:
                val = str(getattr(attr, "attribute_value", "")).strip()
                if val and val != "0":
                    return f"{val} ft"
    return None
