"""
Region registry mapping US states and Canadian provinces to camply providers.
"""

from typing import Any, Dict, List, Optional

PARK_CATEGORIES: List[Dict[str, str]] = [
    {"id": "national", "label": "National (Federal / Parks Canada)"},
    {"id": "state", "label": "State / Provincial"},
    {"id": "county", "label": "County"},
    {"id": "misc", "label": "Misc / Other"},
]

REGIONS: List[Dict[str, Any]] = [
    {
        "id": "CO",
        "label": "Colorado",
        "country": "US",
        "center": [39.5501, -105.7821],
        "providers": [
            {"provider": "RecreationDotGov", "label": "Federal (USFS/NPS/BLM)", "state": "CO", "category": "national"},
            {"provider": "ColoradoStateParks", "label": "CO State Parks", "category": "state"},
            {"provider": "LarimerCounty", "label": "Larimer County", "category": "county"},
        ],
        "note": "",
    },
    {
        "id": "UT",
        "label": "Utah",
        "country": "US",
        "center": [39.3210, -111.0937],
        "providers": [
            {"provider": "RecreationDotGov", "label": "Federal (USFS/NPS/BLM)", "state": "UT", "category": "national"},
            {"provider": "UtahStateParks", "label": "UT State Parks", "category": "state"},
        ],
        "note": "",
    },
    {
        "id": "NV",
        "label": "Nevada",
        "country": "US",
        "center": [38.8026, -116.4194],
        "providers": [
            {"provider": "RecreationDotGov", "label": "Federal (USFS/NPS/BLM)", "state": "NV", "category": "national"},
            {"provider": "ReserveNevada", "label": "NV State Parks", "category": "state"},
        ],
        "note": "Nevada State Parks uses ReserveNevada (UseDirect) — equipment length filtering is not supported by its API yet.",
    },
    {
        "id": "CA",
        "label": "California",
        "country": "US",
        "center": [36.7783, -119.4179],
        "providers": [
            {"provider": "RecreationDotGov", "label": "Federal (USFS/NPS/BLM)", "state": "CA", "category": "national"},
            {"provider": "ReserveCalifornia", "label": "CA State Parks", "category": "state"},
        ],
        "note": "California State Parks (ReserveCalifornia) does not support equipment length filtering via API yet.",
    },
    {
        "id": "OR",
        "label": "Oregon",
        "country": "US",
        "center": [43.8041, -120.5542],
        "providers": [
            {"provider": "RecreationDotGov", "label": "Federal (USFS/NPS/BLM)", "state": "OR", "category": "national"},
            {"provider": "OregonStateParks", "label": "OR State Parks", "category": "state"},
        ],
        "note": "",
    },
    {
        "id": "ID",
        "label": "Idaho",
        "country": "US",
        "center": [44.0682, -114.7420],
        "providers": [
            {"provider": "RecreationDotGov", "label": "Federal (USFS/NPS/BLM)", "state": "ID", "category": "national"},
        ],
        "note": "Idaho State Parks (IDAHO TIME / getoutside.idaho.gov) uses a closed proprietary portal with no public API. Federal USFS, BLM & NPS campgrounds in Idaho are searchable here.",
    },
    {
        "id": "WY",
        "label": "Wyoming",
        "country": "US",
        "center": [43.0760, -107.2903],
        "providers": [
            {"provider": "RecreationDotGov", "label": "Federal (USFS/NPS/BLM)", "state": "WY", "category": "national"},
            {"provider": "WyomingStateParks", "label": "WY State Parks", "category": "state"},
        ],
        "note": "Yellowstone / Grand Teton campgrounds are listed under Federal (Recreation.gov). Wyoming State Parks uses UseDirect (no equipment length filter).",
    },
    {
        "id": "MT",
        "label": "Montana",
        "country": "US",
        "center": [46.8797, -110.3626],
        "providers": [
            {"provider": "RecreationDotGov", "label": "Federal (USFS/NPS/BLM)", "state": "MT", "category": "national"},
            {"provider": "MontanaStateParks", "label": "MT State Parks", "category": "state"},
        ],
        "note": "",
    },
    {
        "id": "WA",
        "label": "Washington",
        "country": "US",
        "center": [47.7511, -120.7401],
        "providers": [
            {"provider": "RecreationDotGov", "label": "Federal (USFS/NPS/BLM)", "state": "WA", "category": "national"},
            {"provider": "GoingToCamp", "label": "WA State Parks", "rec_area_id": 3, "category": "state"},
            {"provider": "GoingToCamp", "label": "Tacoma Power Parks", "rec_area_id": 6, "category": "misc"},
        ],
        "note": "",
    },
    {
        "id": "BC",
        "label": "British Columbia",
        "country": "CA",
        "center": [53.7267, -127.6476],
        "providers": [
            {"provider": "GoingToCamp", "label": "BC Parks", "rec_area_id": 12, "category": "state"},
            {"provider": "GoingToCamp", "label": "Parks Canada", "rec_area_id": 14, "category": "national"},
        ],
        "note": "Covers BC Provincial Parks and Parks Canada national parks (Yoho, Kootenay, Glacier, Pacific Rim, etc.).",
    },
    {
        "id": "AB",
        "label": "Alberta",
        "country": "CA",
        "center": [53.9333, -116.5765],
        "providers": [
            {"provider": "GoingToCamp", "label": "Parks Canada", "rec_area_id": 14, "category": "national"},
        ],
        "note": "Covers Parks Canada in Alberta (Banff, Jasper, Waterton Lakes, Elk Island). Alberta Provincial Parks (shop.albertaparks.ca) sits behind a Queue-it waiting room and cannot be polled automatically.",
    },
    {
        "id": "AZ",
        "label": "Arizona",
        "country": "US",
        "center": [34.0489, -111.0937],
        "providers": [
            {"provider": "RecreationDotGov", "label": "Federal (USFS/NPS/BLM)", "state": "AZ", "category": "national"},
            {"provider": "ArizonaStateParks", "label": "AZ State Parks", "category": "state"},
        ],
        "note": "Arizona State Parks uses UseDirect (equipment length filtering is not supported by its API yet). Maricopa County Parks' upstream UseDirect endpoint currently returns HTTP 404.",
    },
    {
        "id": "NM",
        "label": "New Mexico",
        "country": "US",
        "center": [34.5199, -105.8701],
        "providers": [
            {"provider": "RecreationDotGov", "label": "Federal (USFS/NPS/BLM)", "state": "NM", "category": "national"},
            {"provider": "NewMexicoStateParks", "label": "NM State Parks", "category": "state"},
        ],
        "note": "",
    },
]

REGIONS_BY_ID: Dict[str, Dict[str, Any]] = {r["id"]: r for r in REGIONS}

PROVIDER_BADGE_LABELS: Dict[str, str] = {
    "RecreationDotGov": "Federal",
    "ColoradoStateParks": "CO State Park",
    "LarimerCounty": "Larimer County",
    "UtahStateParks": "UT State Park",
    "MontanaStateParks": "MT State Park",
    "OregonStateParks": "OR State Park",
    "NewMexicoStateParks": "NM State Park",
    "ArizonaStateParks": "AZ State Park",
    "OregonMetro": "OR Metro",
    "ReserveCalifornia": "CA State Park",
    "ReserveNevada": "NV State Park",
    "WyomingStateParks": "WY State Park",
    "GoingToCamp": "GoingToCamp",
    "ReserveAmerica": "ReserveAmerica",
    "Yellowstone": "Yellowstone",
}


def get_region(region_id: str) -> Optional[Dict[str, Any]]:
    return REGIONS_BY_ID.get((region_id or "").strip().upper())


def list_regions() -> List[Dict[str, Any]]:
    return REGIONS


def list_park_categories() -> List[Dict[str, str]]:
    return PARK_CATEGORIES
