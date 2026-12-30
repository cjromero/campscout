"""
Project Configuration for Pushover Variables
"""

import json
import logging
from os import getenv
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

from camply.config.file_config import FileConfig

logger = logging.getLogger(__name__)
load_dotenv(FileConfig.DOT_CAMPLY_FILE, override=False)


class PushoverConfig:
    """
    Pushover Notification Config Class
    """

    PUSHOVER_API_ENDPOINT: str = "https://api.pushover.net/1/messages.json"
    PUSHOVER_DEFAULT_API_TOKEN: bytes = b"YXNmczFiYXdidGFlYTYyZW41bXo3Y2U5c3A2eGN5"
    API_HEADERS: dict = {"Content-Type": "application/json"}

    PUSH_TOKEN: str = getenv("PUSHOVER_PUSH_TOKEN", None)
    PUSH_USER: str = getenv("PUSHOVER_PUSH_USER", None)


class AppriseConfig:
    """
    Apprise Notification Config Class
    """

    APPRISE_URL: str = getenv("APPRISE_URL", None)


class EmailConfig:
    """
    Email Notification Config Class
    """

    EMAIL_TO_ADDRESS: Optional[str] = getenv("EMAIL_TO_ADDRESS", None)
    DEFAULT_FROM_ADDRESS: str = "camply@juftin.com"
    EMAIL_FROM_ADDRESS: str = getenv("EMAIL_FROM_ADDRESS", DEFAULT_FROM_ADDRESS)
    DEFAULT_SUBJECT_LINE: str = "Camply Notification"
    EMAIL_SUBJECT_LINE: str = getenv("EMAIL_SUBJECT_LINE", DEFAULT_SUBJECT_LINE)
    DEFAULT_SMTP_SERVER: str = "smtp.gmail.com"
    EMAIL_SMTP_SERVER: str = getenv("EMAIL_SMTP_SERVER", DEFAULT_SMTP_SERVER)
    EMAIL_USERNAME: Optional[str] = getenv("EMAIL_USERNAME", None)
    EMAIL_PASSWORD: Optional[str] = getenv("EMAIL_PASSWORD", None)
    DEFAULT_SMTP_PORT: int = 465
    EMAIL_SMTP_PORT: int = int(getenv("EMAIL_SMTP_PORT", DEFAULT_SMTP_PORT))
    EMAIL_USE_STARTTLS: Optional[str] = getenv("EMAIL_USE_STARTTLS", None)

    ENVIRONMENT_VARIABLE_NAMES: List[str] = [
        "EMAIL_TO_ADDRESS",
        "EMAIL_USERNAME",
        "EMAIL_PASSWORD",
    ]
    OPTIONAL_ENVIRONMENT_VARIABLE: List[str] = [
        f"EMAIL_SMTP_SERVER (default: {DEFAULT_SMTP_SERVER})",
        f"EMAIL_FROM_ADDRESS (default: {DEFAULT_FROM_ADDRESS})",
        f'EMAIL_SUBJECT_LINE (default: "{DEFAULT_SUBJECT_LINE}")',
        f"EMAIL_SMTP_PORT (default: {DEFAULT_SMTP_PORT})",
        "EMAIL_USE_STARTTLS (default: auto for port 587)",
    ]


class HomeAssistantConfig:
    """
    Home Assistant Notification Config Class
    """

    HA_URL: Optional[str] = getenv("HA_URL", None)
    HA_TOKEN: Optional[str] = getenv("HA_TOKEN", None)
    DEFAULT_NOTIFY_SERVICES: str = "notify"
    HA_NOTIFY_SERVICES: str = getenv("HA_NOTIFY_SERVICES", DEFAULT_NOTIFY_SERVICES)
    HA_GROUPED_ALERTS: bool = getenv("HA_GROUPED_ALERTS", "true").lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    HA_VERIFY_SSL: bool = getenv("HA_VERIFY_SSL", "true").lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    HA_TITLE_PREFIX: str = getenv("HA_TITLE_PREFIX", "CampScout")
    HA_MOBILE_PRIORITY: str = getenv("HA_MOBILE_PRIORITY", "high").strip().lower()
    HA_MOBILE_STICKY: bool = getenv("HA_MOBILE_STICKY", "true").lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    HA_MOBILE_CHANNEL: str = getenv("HA_MOBILE_CHANNEL", "CampScout").strip()
    HA_ACTION_BUTTONS: bool = getenv("HA_ACTION_BUTTONS", "true").lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    HA_FIRE_EVENT: bool = getenv("HA_FIRE_EVENT", "false").lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    HA_PORTAL_URL: str = getenv("HA_PORTAL_URL", "http://camp.internal").strip()

    ENVIRONMENT_VARIABLE_NAMES: List[str] = [
        "HA_URL",
        "HA_TOKEN",
    ]
    OPTIONAL_ENVIRONMENT_VARIABLE: List[str] = [
        f"HA_NOTIFY_SERVICES (default: {DEFAULT_NOTIFY_SERVICES})",
        "HA_GROUPED_ALERTS (default: true)",
        "HA_VERIFY_SSL (default: true)",
        'HA_TITLE_PREFIX (default: "CampScout")',
        'HA_MOBILE_PRIORITY (default: "high" — high|normal|silent)',
        "HA_MOBILE_STICKY (default: true)",
        'HA_MOBILE_CHANNEL (default: "CampScout")',
        "HA_ACTION_BUTTONS (default: true)",
        "HA_FIRE_EVENT (default: false)",
        'HA_PORTAL_URL (default: "http://camp.internal")',
        "CAMPLY_QUIET_HOURS_START (e.g. 22:00)",
        "CAMPLY_QUIET_HOURS_END (e.g. 07:00)",
    ]


class NtfyConfig:
    """
    Ntfy Notification Config Class
    """

    NTFY_API_ENDPOINT: str = "https://ntfy.sh/"
    NTFY_TOPIC = getenv("NTFY_TOPIC", None)


class PushbulletConfig:
    """
    Pushbullet Notification Config Class
    """

    PUSHBULLET_API_ENDPOINT: str = "https://api.pushbullet.com/v2/pushes"
    API_HEADERS: dict = {"Content-Type": "application/json"}

    API_TOKEN = getenv("PUSHBULLET_API_TOKEN", None)


class TwilioConfig:
    """
    Twilio Notification Config Class
    """

    ACCOUNT_SID = getenv("TWILIO_ACCOUNT_SID", None)
    AUTH_TOKEN = getenv("TWILIO_AUTH_TOKEN", None)
    SOURCE_NUMBER = getenv("TWILIO_SOURCE_NUMBER", None)
    # comma separated set of phone numbers
    DEST_NUMBERS = getenv("TWILIO_DEST_NUMBERS", None)


class SlackConfig:
    """
    Slack Notification Config Class
    """

    SLACK_WEBHOOK: Optional[str] = getenv("SLACK_WEBHOOK", None)


class TelegramConfig:
    """
    Telegram Notification Config Class
    """

    BOT_TOKEN = getenv("TELEGRAM_BOT_TOKEN", None)
    CHAT_ID = getenv("TELEGRAM_CHAT_ID", None)

    API_ENDPOINT: str = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    API_HEADERS: dict = {"Content-Type": "application/json"}
    API_CONTENT: dict = {
        "chat_id": CHAT_ID,
        "parse_mode": "MarkdownV2",
        "disable_web_page_preview": "true",
    }


class WebhookConfig:
    """
    Webhook Notification Config Class
    """

    WEBHOOK_URL: Optional[str] = getenv("WEBHOOK_URL", None)
    DEFAULT_HEADERS: Dict[str, Any] = {"Content-Type": "application/json"}
    WEBHOOK_HEADERS: Dict[str, Any] = json.loads(
        getenv("WEBHOOK_HEADERS", None) or "{}"
    )
