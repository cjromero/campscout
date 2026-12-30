"""
Configuration paths and static metadata for the Camply Web Portal.
"""

import os
from pathlib import Path
from typing import Dict, List

DATA_DIR = Path(os.getenv("CAMPLY_DATA_DIR", "/data")).resolve()
DB_PATH = DATA_DIR / "camply_portal.db"
STATE_DIR = DATA_DIR / "state"
LOGS_DIR = DATA_DIR / "logs"
SECRETS_ENV_PATH = DATA_DIR / "secrets.env"
LEGACY_SCRIPTS_DIR = Path(os.getenv("CAMPLY_LEGACY_DIR", "/legacy")).resolve()

MAX_LOG_BYTES = int(os.getenv("CAMPLY_MAX_LOG_BYTES", str(2 * 1024 * 1024)))  # 2 MB
CAMPLY_BIN = os.getenv("CAMPLY_BIN", "camply")

SUPPORTED_PROVIDERS: List[Dict[str, str]] = [
    {"id": "RecreationDotGov", "label": "Recreation.gov (Federal — USFS / NPS / BLM)"},
    {"id": "ColoradoStateParks", "label": "Colorado State Parks (CPW / ReserveAmerica)"},
    {"id": "LarimerCounty", "label": "Larimer County (Horsetooth / Carter Lake)"},
    {"id": "UtahStateParks", "label": "Utah State Parks (ReserveAmerica)"},
    {"id": "MontanaStateParks", "label": "Montana State Parks (ReserveAmerica)"},
    {"id": "OregonStateParks", "label": "Oregon State Parks (ReserveAmerica)"},
    {"id": "NewMexicoStateParks", "label": "New Mexico State Parks (ReserveAmerica)"},
    {"id": "ArizonaStateParks", "label": "Arizona State Parks (AZStateParks / UseDirect)"},
    {"id": "OregonMetro", "label": "Oregon Metro Parks (UseDirect)"},
    {"id": "ReserveCalifornia", "label": "California State Parks (ReserveCalifornia)"},
    {"id": "ReserveNevada", "label": "Nevada State Parks (ReserveNevada)"},
    {"id": "WyomingStateParks", "label": "Wyoming State Parks (reserve.wyoming.gov)"},
    {"id": "GoingToCamp", "label": "GoingToCamp (WA State / BC Parks / Parks Canada)"},
    {"id": "ReserveAmerica", "label": "ReserveAmerica (Other State Parks)"},
    {"id": "Yellowstone", "label": "Yellowstone National Park Lodges"},
]

EQUIPMENT_TYPES: List[str] = [
    "Trailer",
    "RV",
    "Tent",
    "Cabin",
    "Group",
    "",
]

COLORADO_PRESETS: List[Dict[str, object]] = [
    {
        "label": "Ansel Watrous (Poudre Canyon)",
        "provider": "RecreationDotGov",
        "campground_ids": [234512],
    },
    {
        "label": "Moraine Park (RMNP)",
        "provider": "RecreationDotGov",
        "campground_ids": [232463],
    },
    {
        "label": "Glacier Basin (RMNP)",
        "provider": "RecreationDotGov",
        "campground_ids": [232462],
    },
    {
        "label": "Aspenglen (RMNP)",
        "provider": "RecreationDotGov",
        "campground_ids": [233187],
    },
    {
        "label": "Cheyenne Mountain State Park",
        "provider": "ColoradoStateParks",
        "campground_ids": [50081],
    },
    {
        "label": "Mueller State Park",
        "provider": "ColoradoStateParks",
        "campground_ids": [50032],
    },
    {
        "label": "Cherry Creek State Park",
        "provider": "ColoradoStateParks",
        "campground_ids": [50022],
    },
    {
        "label": "Chatfield State Park",
        "provider": "ColoradoStateParks",
        "campground_ids": [50021],
    },
    {
        "label": "Golden Gate Canyon State Park",
        "provider": "ColoradoStateParks",
        "campground_ids": [50026],
    },
    {
        "label": "St. Vrain State Park",
        "provider": "ColoradoStateParks",
        "campground_ids": [50044],
    },
    {
        "label": "Boyd Lake State Park",
        "provider": "ColoradoStateParks",
        "campground_ids": [50015],
    },
    {
        "label": "Horsetooth Reservoir",
        "provider": "LarimerCounty",
        "campground_ids": [710105],
    },
    {
        "label": "Carter Lake",
        "provider": "LarimerCounty",
        "campground_ids": [710102],
    },
    {
        "label": "Flatiron Reservoir",
        "provider": "LarimerCounty",
        "campground_ids": [710103],
    },
    {
        "label": "Hermit Park Open Space",
        "provider": "LarimerCounty",
        "campground_ids": [710104],
    },
    {
        "label": "Pinewood Reservoir",
        "provider": "LarimerCounty",
        "campground_ids": [710106],
    },
]

SECRET_KEYS: List[str] = [
    "HA_TOKEN",
    "EMAIL_PASSWORD",
    "PUSHOVER_PUSH_TOKEN",
    "PUSHOVER_PUSH_USER",
    "NTFY_TOPIC",
    "WEBHOOK_URL",
    "WEBHOOK_HEADERS",
]

DEFAULT_SETTINGS: Dict[str, object] = {
    "ha_url": "",
    "ha_verify_ssl": True,
    "ha_default_services": "persistent_notification",
    "ha_grouped_alerts": True,
    "ha_title_prefix": "CampScout",
    "ha_mobile_priority": "high",
    "ha_mobile_sticky": True,
    "ha_mobile_channel": "CampScout",
    "ha_action_buttons": True,
    "ha_notify_errors": True,
    "ha_notify_health": True,
    "ha_fire_event": False,
    "email_smtp_server": "smtp.gmail.com",
    "email_smtp_port": 465,
    "email_use_starttls": False,
    "email_username": "",
    "email_from_address": "",
    "email_default_to": "",
    "email_subject_line": "CampScout Notification",
    "email_title_prefix": "CampScout",
    "email_priority": "high",
    "email_action_buttons": True,
    "email_grouped_alerts": True,
    "email_html_format": True,
    "default_notifications": ["homeassistant", "email"],
    "default_equipment_type": "Trailer",
    "default_equipment_length": 25,
    "default_polling_interval": 10,
    "global_realert_hours": 0,
    "global_continuous": True,
    "global_search_forever": True,
    "global_notify_first_try": True,
    "global_offline_search": True,
    "global_auto_expire": True,
    "quiet_hours_enabled": False,
    "quiet_hours_start": "22:00",
    "quiet_hours_end": "07:00",
    "home_address": "",
    "home_lat": None,
    "home_lon": None,
}


def ensure_directories() -> None:
    """Ensure persistent directories exist."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
