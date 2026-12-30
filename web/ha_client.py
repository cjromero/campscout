"""
Home Assistant discovery and test notification helpers.
"""

import logging
from typing import Any, Dict, List

import requests

from camply.notifications.email_notifications import _connect_smtp
from camply.notifications.home_assistant import HomeAssistantNotifications
from web.db import get_settings, load_secrets

logger = logging.getLogger(__name__)


def check_ha_status_and_services() -> Dict[str, Any]:
    """Query Home Assistant /api/ and discover available notify.* services."""
    settings = get_settings()
    secrets = load_secrets()
    ha_url = str(settings.get("ha_url", "")).strip().rstrip("/")
    ha_token = secrets.get("HA_TOKEN", "").strip()
    verify_ssl = bool(settings.get("ha_verify_ssl", True))

    if not ha_url or not ha_token:
        return {
            "connected": False,
            "error": "Home Assistant URL or token not configured.",
            "notify_services": [],
        }

    headers = {
        "Authorization": f"Bearer {ha_token}",
        "Content-Type": "application/json",
    }
    try:
        status_resp = requests.get(
            f"{ha_url}/api/",
            headers=headers,
            timeout=10,
            verify=verify_ssl,
        )
        status_resp.raise_for_status()
        services_resp = requests.get(
            f"{ha_url}/api/services",
            headers=headers,
            timeout=10,
            verify=verify_ssl,
        )
        services_resp.raise_for_status()
        notify_services: List[Dict[str, str]] = []
        for entry in services_resp.json():
            if entry.get("domain") == "notify":
                svc_map = entry.get("services", {}) or {}
                for name, meta in sorted(svc_map.items()):
                    if name == "send_message":
                        continue
                    notify_services.append(
                        {
                            "id": name,
                            "full_name": f"notify.{name}",
                            "description": (meta or {}).get("description", ""),
                        }
                    )
        return {
            "connected": True,
            "ha_url": ha_url,
            "message": status_resp.json().get("message", "API running."),
            "notify_services": notify_services,
        }
    except requests.RequestException as exc:
        logger.warning("Home Assistant status check failed: %s", exc)
        return {
            "connected": False,
            "ha_url": ha_url,
            "error": str(exc),
            "notify_services": [],
        }


def send_test_home_assistant(target: str = "", message: str = "") -> Dict[str, Any]:
    """Send a test notification to Home Assistant."""
    settings = get_settings()
    secrets = load_secrets()
    ha_url = str(settings.get("ha_url", "")).strip()
    ha_token = secrets.get("HA_TOKEN", "").strip()
    services = target.strip() or str(settings.get("ha_default_services", "notify"))
    verify_ssl = bool(settings.get("ha_verify_ssl", True))
    title_prefix = str(settings.get("ha_title_prefix", "CampScout"))

    notifier = HomeAssistantNotifications(
        ha_url=ha_url,
        ha_token=ha_token,
        notify_services=services,
        grouped_alerts=True,
        verify_ssl=verify_ssl,
        title_prefix=title_prefix,
        mobile_priority=str(settings.get("ha_mobile_priority") or "high"),
        mobile_sticky=bool(settings.get("ha_mobile_sticky", True)),
        mobile_channel=str(settings.get("ha_mobile_channel") or "CampScout"),
        action_buttons=bool(settings.get("ha_action_buttons", True)),
        fire_event=False,
    )
    body = message.strip() or "Test alert from CampScout — Home Assistant notifications are working!"
    responses = notifier.send_message(
        message=body,
        title=f"{title_prefix}: Test Notification",
        short_message="Test alert from CampScout — working!",
        url="http://camp.internal",
        notification_id="campscout_test",
        tag="campscout-test",
        ignore_quiet_hours=True,
    )
    results = getattr(notifier, "last_results", None) or {}
    sent = results.get("sent", notifier.notify_services)
    failed = results.get("failed", [])
    return {
        "ok": len(failed) == 0,
        "targets_sent": len(responses),
        "targets": sent,
        "failed_targets": failed,
    }


def send_ha_system_alert(title: str, message: str, notification_id: str) -> bool:
    """Send a non-intrusive system alert (watch error / portal health) to HA Panel only."""
    settings = get_settings()
    secrets = load_secrets()
    ha_url = str(settings.get("ha_url", "")).strip()
    ha_token = secrets.get("HA_TOKEN", "").strip()
    if not ha_url or not ha_token:
        return False
    active = [str(x).lower() for x in (settings.get("default_notifications") or [])]
    if "homeassistant" not in active:
        return False
    try:
        notifier = HomeAssistantNotifications(
            ha_url=ha_url,
            ha_token=ha_token,
            notify_services="persistent_notification",
            verify_ssl=bool(settings.get("ha_verify_ssl", True)),
            title_prefix=str(settings.get("ha_title_prefix") or "CampScout"),
            fire_event=False,
        )
        notifier.send_message(
            message=message,
            title=title,
            url="http://camp.internal",
            notification_id=notification_id,
            ignore_quiet_hours=True,
        )
        return True
    except Exception as exc:
        logger.warning("Failed sending HA system alert (%s): %s", notification_id, exc)
        return False


def send_test_email(to_override: str = "", message: str = "") -> Dict[str, Any]:
    """Send a test email using configured SMTP settings."""
    from email.message import EmailMessage

    settings = get_settings()
    secrets = load_secrets()

    smtp_server = str(settings.get("email_smtp_server", "smtp.gmail.com")).strip()
    smtp_port = int(settings.get("email_smtp_port", 465))
    use_starttls = bool(settings.get("email_use_starttls", False)) or smtp_port == 587
    username = str(settings.get("email_username", "")).strip()
    password = secrets.get("EMAIL_PASSWORD", "").strip()
    from_addr = str(settings.get("email_from_address", "")).strip() or username
    to_raw = to_override.strip() or str(settings.get("email_default_to", "")).strip()
    recipients = [r.strip() for r in to_raw.split(",") if r.strip()]

    if not username or not password:
        raise ValueError("Email username and SMTP password must be saved before testing.")
    if not recipients:
        raise ValueError("At least one recipient email address is required.")

    title_prefix = str(settings.get("email_title_prefix") or "CampScout").strip()
    priority = str(settings.get("email_priority") or "high").strip().lower()
    include_buttons = bool(settings.get("email_action_buttons", True))
    html_format = bool(settings.get("email_html_format", True))
    portal_url = str(settings.get("portal_base_url") or "http://camp.internal").strip()
    body_text = (
        message.strip()
        or f"Test email from {title_prefix}! Your SMTP notification settings are working."
    )
    if include_buttons and portal_url:
        body_text = f"{body_text}\n\nOpen CampScout: {portal_url}"

    msg = EmailMessage()
    msg["Subject"] = f"{title_prefix} — Test Email"
    msg["From"] = from_addr
    msg["To"] = ", ".join(recipients)
    if priority == "high":
        msg["X-Priority"] = "1"
        msg["Importance"] = "High"
    msg.set_content(body_text)
    if html_format:
        import html as html_lib

        btn_html = ""
        if include_buttons and portal_url:
            btn_html = (
                f'<div style="margin-top:14px;">'
                f'<a href="{html_lib.escape(portal_url)}" '
                'style="display:inline-block;padding:10px 16px;background:#2f9e6f;color:#ffffff;'
                'text-decoration:none;border-radius:6px;font-weight:700;font-size:13px;">'
                'Open CampScout &#8599;</a></div>'
            )
        msg.add_alternative(
            '<html><body style="margin:0;padding:16px;background:#0f1916;font-family:Arial,Helvetica,sans-serif;color:#e6f0ec;">'
            '<div style="max-width:560px;margin:0 auto;border:1px solid #2a3f37;border-radius:10px;padding:16px;background:#16231e;">'
            f'<h2 style="margin:0 0 8px;font-size:17px;color:#6ee7b7;">&#9978; {html_lib.escape(title_prefix)}</h2>'
            f'<p style="margin:0;font-size:13px;line-height:1.5;">{html_lib.escape(message.strip() or "Test email from CampScout — your SMTP notification settings are working!")}</p>'
            f'{btn_html}</div></body></html>',
            subtype="html",
        )

    client = _connect_smtp(
        server=smtp_server,
        port=smtp_port,
        username=username,
        password=password,
        use_starttls=use_starttls,
    )
    try:
        client.send_message(msg)
    finally:
        client.quit()

    return {"ok": True, "recipients": recipients}
