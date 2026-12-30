"""
Push Notifications via Home Assistant REST API
"""

import logging
import re
from os import getenv
from typing import Any, Dict, List, Optional

import requests

from camply.config.notification_config import HomeAssistantConfig
from camply.containers import AvailableCampsite
from camply.notifications.base_notifications import BaseNotifications
from camply.notifications.notification_helpers import (
    extract_vehicle_length,
    format_digest_summary,
    is_in_quiet_hours,
)

logger = logging.getLogger(__name__)


def _env_bool(name: str, default: bool) -> bool:
    raw = getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _is_mobile_service(service: str) -> bool:
    return service.lower().startswith("mobile_app_")


def _is_tv_service(service: str) -> bool:
    low = service.lower()
    return "webos" in low or "_tv" in low or low.endswith("tv")


def _safe_notif_id(raw: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", (raw or "campscout").strip()).strip("_")
    return cleaned[:64] or "campscout"


def _parse_services(raw: Optional[str]) -> List[str]:
    """Normalize a comma-separated list of Home Assistant notify services."""
    if not raw:
        return ["notify"]
    services: List[str] = []
    for item in raw.split(","):
        cleaned = item.strip()
        if not cleaned:
            continue
        if cleaned.startswith("notify."):
            cleaned = cleaned[len("notify.") :]
        if cleaned not in services:
            services.append(cleaned)
    return services or ["notify"]


class HomeAssistantNotifications(BaseNotifications):
    """
    Notifications via Home Assistant (`/api/services/notify/<target>`)
    """

    last_gasp: bool = False

    def __init__(
        self,
        ha_url: Optional[str] = None,
        ha_token: Optional[str] = None,
        notify_services: Optional[str] = None,
        grouped_alerts: Optional[bool] = None,
        verify_ssl: Optional[bool] = None,
        title_prefix: Optional[str] = None,
        mobile_priority: Optional[str] = None,
        mobile_sticky: Optional[bool] = None,
        mobile_channel: Optional[str] = None,
        action_buttons: Optional[bool] = None,
        fire_event: Optional[bool] = None,
        portal_url: Optional[str] = None,
    ) -> None:
        super().__init__()
        url = (
            ha_url
            if ha_url is not None
            else (getenv("HA_URL") or HomeAssistantConfig.HA_URL)
        ) or ""
        token = (
            ha_token
            if ha_token is not None
            else (getenv("HA_TOKEN") or HomeAssistantConfig.HA_TOKEN)
        ) or ""
        self.ha_url = url.strip().rstrip("/")
        self.ha_token = token.strip()
        self.notify_services = _parse_services(
            notify_services
            if notify_services is not None
            else (getenv("HA_NOTIFY_SERVICES") or HomeAssistantConfig.HA_NOTIFY_SERVICES)
        )
        self.grouped_alerts = (
            grouped_alerts
            if grouped_alerts is not None
            else _env_bool("HA_GROUPED_ALERTS", HomeAssistantConfig.HA_GROUPED_ALERTS)
        )
        self.verify_ssl = (
            verify_ssl
            if verify_ssl is not None
            else _env_bool("HA_VERIFY_SSL", HomeAssistantConfig.HA_VERIFY_SSL)
        )
        self.title_prefix = (
            title_prefix
            if title_prefix is not None
            else (getenv("HA_TITLE_PREFIX") or HomeAssistantConfig.HA_TITLE_PREFIX)
        )
        prio = (
            mobile_priority
            if mobile_priority is not None
            else (getenv("HA_MOBILE_PRIORITY") or HomeAssistantConfig.HA_MOBILE_PRIORITY)
        )
        self.mobile_priority = prio.strip().lower() if prio else "high"
        if self.mobile_priority not in ("high", "normal", "silent"):
            self.mobile_priority = "high"
        self.mobile_sticky = (
            mobile_sticky
            if mobile_sticky is not None
            else _env_bool("HA_MOBILE_STICKY", HomeAssistantConfig.HA_MOBILE_STICKY)
        )
        self.mobile_channel = (
            mobile_channel
            if mobile_channel is not None
            else (getenv("HA_MOBILE_CHANNEL") or HomeAssistantConfig.HA_MOBILE_CHANNEL)
        ).strip()
        self.action_buttons = (
            action_buttons
            if action_buttons is not None
            else _env_bool("HA_ACTION_BUTTONS", HomeAssistantConfig.HA_ACTION_BUTTONS)
        )
        self.fire_event_enabled = (
            fire_event
            if fire_event is not None
            else _env_bool("HA_FIRE_EVENT", HomeAssistantConfig.HA_FIRE_EVENT)
        )
        self.portal_url = (
            portal_url
            if portal_url is not None
            else (getenv("HA_PORTAL_URL") or HomeAssistantConfig.HA_PORTAL_URL)
        ).strip()

        if not self.ha_url or not self.ha_token:
            variable_names = "\n\t".join(HomeAssistantConfig.ENVIRONMENT_VARIABLE_NAMES)
            optional_names = "\n\t".join(
                HomeAssistantConfig.OPTIONAL_ENVIRONMENT_VARIABLE
            )
            error_message = (
                "Home Assistant Notification Auth Parameters not set. "
                f"Set the following Environment Variables:\n\t{variable_names}"
                f"\nOptional Environment Variables:\n\t{optional_names}"
            )
            logger.error(error_message)
            raise EnvironmentError(error_message)

        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.ha_token}",
                "Content-Type": "application/json",
            }
        )

    def _build_service_payload(
        self,
        service: str,
        title: str,
        message: str,
        url: str,
        tag: str,
        short_message: str = "",
        notification_id: str = "",
    ) -> Dict[str, Any]:
        # 1. Persistent HA web panel notification
        if service == "persistent_notification":
            body = f"{message}\n\n[Open booking page]({url})" if url else message
            payload: Dict[str, Any] = {
                "title": title,
                "message": body,
                "notification_id": _safe_notif_id(notification_id or tag),
            }
            return payload

        # 2. TV banner (compact text, no phone-only data keys)
        if _is_tv_service(service):
            tv_msg = short_message.strip() or message.splitlines()[0][:180]
            return {
                "message": f"{title} — {tv_msg}" if title else tv_msg,
            }

        # 3. Mobile / Push target (Pixel / Android Companion App & default notify)
        data: Dict[str, Any] = {"tag": tag or "campscout"}
        if url:
            data["url"] = url
            data["clickAction"] = url
        if _is_mobile_service(service):
            if self.mobile_priority == "high":
                data["ttl"] = 0
                data["priority"] = "high"
                data["importance"] = "high"
            elif self.mobile_priority == "silent":
                data["importance"] = "low"
            if self.mobile_sticky:
                data["sticky"] = True
            if self.mobile_channel:
                data["channel"] = self.mobile_channel
            if self.action_buttons:
                actions: List[Dict[str, str]] = []
                if url:
                    actions.append({"action": "URI", "title": "Book Now", "uri": url})
                if self.portal_url and self.portal_url != url:
                    actions.append(
                        {"action": "URI", "title": "Open CampScout", "uri": self.portal_url}
                    )
                if actions:
                    data["actions"] = actions
        return {
            "title": title,
            "message": message,
            "data": data,
        }

    def fire_event(self, event_type: str, event_data: Dict[str, Any]) -> bool:
        """Emit a native Home Assistant event for custom user automations."""
        endpoint = f"{self.ha_url}/api/events/{event_type}"
        try:
            response = self.session.post(
                url=endpoint,
                json=event_data,
                timeout=15,
                verify=self.verify_ssl,
            )
            response.raise_for_status()
            logger.info("Fired Home Assistant event %s", event_type)
            return True
        except requests.RequestException as exc:
            logger.warning("Failed to fire Home Assistant event %s: %s", event_type, exc)
            return False

    def send_message(self, message: str, **kwargs) -> List[requests.Response]:
        """
        Send a message to one or more Home Assistant notify services.

        Parameters
        ----------
        message: str
            Notification body text
        **kwargs
            title: str - notification title
            url: str - optional deep-link / booking URL
            target: str - override comma-separated target service(s)
            tag: str - notification grouping/dedup tag
            short_message: str - compact single-line text for TV banners
            notification_id: str - stable ID for persistent_notification updates
            ignore_quiet_hours: bool - force send even during quiet hours
        """
        if not kwargs.get("ignore_quiet_hours", False) and is_in_quiet_hours():
            logger.info(
                "Quiet hours active — suppressing Home Assistant notification."
            )
            return []

        title = kwargs.get("title") or f"{self.title_prefix} Notification"
        url = (kwargs.get("url") or "").strip()
        tag = str(kwargs.get("tag") or "campscout")
        short_message = str(kwargs.get("short_message") or "")
        notification_id = str(kwargs.get("notification_id") or "")
        target_override = kwargs.get("target")
        services = (
            _parse_services(target_override)
            if target_override
            else self.notify_services
        )

        responses: List[requests.Response] = []
        sent_services: List[str] = []
        errors: List[str] = []
        for service in services:
            if service == "persistent_notification":
                endpoint = f"{self.ha_url}/api/services/persistent_notification/create"
            else:
                endpoint = f"{self.ha_url}/api/services/notify/{service}"
            payload = self._build_service_payload(
                service=service,
                title=title,
                message=message,
                url=url,
                tag=tag,
                short_message=short_message,
                notification_id=notification_id,
            )

            try:
                response = self.session.post(
                    url=endpoint,
                    json=payload,
                    timeout=15,
                    verify=self.verify_ssl,
                )
                response.raise_for_status()
                logger.info(
                    "Sent Home Assistant notification via notify.%s: %s",
                    service,
                    title,
                )
                responses.append(response)
                sent_services.append(service)
            except requests.RequestException as exc:
                err_text = f"notify.{service}: {exc}"
                logger.warning(
                    "Failed to send Home Assistant notification to %s", err_text
                )
                errors.append(err_text)

        self.last_results = {"sent": sent_services, "failed": errors}
        if errors and not responses:
            raise ConnectionError(
                "Home Assistant notification failed for all targets: "
                + "; ".join(errors)
            )
        return responses

    def send_campsites(self, campsites: List[AvailableCampsite], **kwargs) -> None:
        """
        Send campsite availability alerts to Home Assistant.
        """
        if not campsites:
            return

        if is_in_quiet_hours():
            logger.info(
                "Quiet hours active — suppressing Home Assistant alert for %d site(s).",
                len(campsites),
            )
            return

        if self.fire_event_enabled:
            for campsite in campsites:
                self.fire_event(
                    "campscout_site_found",
                    {
                        "park": str(campsite.facility_name or ""),
                        "recreation_area": str(campsite.recreation_area or ""),
                        "campsite_id": int(campsite.campsite_id),
                        "site": str(campsite.campsite_site_name or ""),
                        "loop": str(campsite.campsite_loop_name or ""),
                        "start_date": campsite.booking_date.strftime("%Y-%m-%d"),
                        "end_date": campsite.booking_end_date.strftime("%Y-%m-%d"),
                        "nights": int(campsite.booking_nights),
                        "campsite_type": str(campsite.campsite_type or ""),
                        "booking_url": str(campsite.booking_url or ""),
                    },
                )

        if self.grouped_alerts and len(campsites) > 1:
            title, body, primary_url = format_digest_summary(
                campsites=campsites,
                title_prefix=self.title_prefix,
            )
            first = campsites[0]
            short_msg = (
                f"{len(campsites)} sites open at {first.facility_name} "
                f"({first.booking_date.strftime('%b %d')}–{first.booking_end_date.strftime('%b %d')})"
            )
            self.send_message(
                message=body,
                title=title,
                url=primary_url,
                tag="campscout-digest",
                notification_id=f"campscout_digest_{first.facility_id}",
                short_message=short_msg,
                ignore_quiet_hours=True,
            )
            return

        for campsite in campsites:
            date_str = campsite.booking_date.strftime("%a, %b %d, %Y")
            end_str = campsite.booking_end_date.strftime("%a, %b %d, %Y")
            title = (
                f"{self.title_prefix}: {campsite.facility_name} "
                f"(Site {campsite.campsite_site_name})"
            )
            short_msg = (
                f"Site {campsite.campsite_site_name} open "
                f"{campsite.booking_date.strftime('%b %d')}–{campsite.booking_end_date.strftime('%b %d')} "
                f"({campsite.booking_nights}n)"
            )
            lines = [
                f"{campsite.recreation_area}",
                f"Dates: {date_str} → {end_str} ({campsite.booking_nights} nights)",
            ]
            if campsite.campsite_type:
                lines.append(f"Type: {campsite.campsite_type}")
            length = extract_vehicle_length(campsite)
            if length:
                lines.append(f"Max Length: {length}")
            url = campsite.booking_url or ""
            if url:
                lines.append(f"Book: {url}")
            nid = (
                f"campscout_{campsite.campsite_id}_"
                f"{campsite.booking_date.strftime('%Y%m%d')}"
            )
            self.send_message(
                message="\n".join(lines),
                title=title,
                url=url,
                tag=f"campscout-{campsite.campsite_id}",
                notification_id=nid,
                short_message=short_msg,
                ignore_quiet_hours=True,
            )
