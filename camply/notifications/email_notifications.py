"""
Push Notifications via Email (SMTP SSL / STARTTLS)
"""
import html as html_lib
import logging
from email.message import EmailMessage
from os import getenv
from smtplib import SMTP, SMTP_SSL
from typing import List, Optional

from camply.config import EmailConfig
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


def _build_campsite_html(
    campsites: List[AvailableCampsite],
    title_prefix: str,
    include_buttons: bool,
    portal_url: str,
) -> str:
    """Build a clean, inline-styled HTML email body with optional action buttons."""
    cards: List[str] = []
    for c in campsites:
        date_str = c.booking_date.strftime("%a, %b %d, %Y")
        end_str = c.booking_end_date.strftime("%a, %b %d, %Y")
        length = extract_vehicle_length(c)
        meta_lines = [
            f"<strong>Dates:</strong> {html_lib.escape(date_str)} &rarr; {html_lib.escape(end_str)} ({int(c.booking_nights)} night{'s' if int(c.booking_nights) != 1 else ''})"
        ]
        if c.campsite_loop_name:
            meta_lines.append(f"<strong>Loop:</strong> {html_lib.escape(str(c.campsite_loop_name))}")
        if c.campsite_type:
            meta_lines.append(f"<strong>Type:</strong> {html_lib.escape(str(c.campsite_type))}")
        if length:
            meta_lines.append(f"<strong>Max Length:</strong> {html_lib.escape(length)}")

        btns_html = ""
        if include_buttons:
            btns: List[str] = []
            if c.booking_url:
                btns.append(
                    f'<a href="{html_lib.escape(str(c.booking_url))}" '
                    'style="display:inline-block;padding:10px 16px;background:#2f9e6f;color:#ffffff;'
                    'text-decoration:none;border-radius:6px;font-weight:700;font-size:13px;margin-right:8px;">'
                    'Book Now &#8599;</a>'
                )
            if portal_url:
                btns.append(
                    f'<a href="{html_lib.escape(portal_url)}" '
                    'style="display:inline-block;padding:10px 14px;background:#1e3a2f;color:#a7f3d0;'
                    'text-decoration:none;border-radius:6px;font-weight:600;font-size:13px;border:1px solid #2f9e6f;">'
                    'Open CampScout</a>'
                )
            if btns:
                btns_html = f'<div style="margin-top:12px;">{"".join(btns)}</div>'

        cards.append(
            '<div style="border:1px solid #2a3f37;border-radius:10px;padding:14px 16px;'
            'margin-bottom:12px;background:#16231e;color:#e6f0ec;">'
            f'<div style="font-size:16px;font-weight:700;color:#ffffff;margin-bottom:4px;">'
            f'{html_lib.escape(str(c.facility_name))} &mdash; Site {html_lib.escape(str(c.campsite_site_name))}</div>'
            f'<div style="font-size:12px;color:#93aba0;margin-bottom:8px;">{html_lib.escape(str(c.recreation_area))}</div>'
            f'<div style="font-size:13px;line-height:1.55;">{"<br/>".join(meta_lines)}</div>'
            f'{btns_html}'
            '</div>'
        )

    return (
        '<html><body style="margin:0;padding:16px;background:#0f1916;font-family:Arial,Helvetica,sans-serif;color:#e6f0ec;">'
        '<div style="max-width:600px;margin:0 auto;">'
        f'<h2 style="margin:0 0 12px;font-size:18px;color:#6ee7b7;">&#9978; {html_lib.escape(title_prefix)}</h2>'
        f'{"".join(cards)}'
        '</div></body></html>'
    )


def _connect_smtp(
    server: str,
    port: int,
    username: str,
    password: str,
    use_starttls: bool,
):
    """Open an authenticated SMTP session using SSL (465) or STARTTLS (587)."""
    if use_starttls:
        client = SMTP(server, port, timeout=20)
        client.ehlo()
        client.starttls()
        client.ehlo()
    else:
        client = SMTP_SSL(server, port, timeout=20)
        client.ehlo()
    client.login(user=username, password=password)
    return client


def _should_use_starttls(port: int) -> bool:
    raw = getenv("EMAIL_USE_STARTTLS", "")
    if raw:
        return raw.strip().lower() in ("1", "true", "yes", "on")
    return port == 587


class EmailNotifications(BaseNotifications):
    """
    Notifications via Email
    """

    email_subject = EmailConfig.EMAIL_SUBJECT_LINE
    email_from = EmailConfig.EMAIL_FROM_ADDRESS
    email_to = EmailConfig.EMAIL_TO_ADDRESS
    email_username = EmailConfig.EMAIL_USERNAME
    _email_password = EmailConfig.EMAIL_PASSWORD
    email_smtp_server = EmailConfig.EMAIL_SMTP_SERVER
    email_smtp_server_port = EmailConfig.EMAIL_SMTP_PORT

    def __init__(self):
        """
        Data Validation

        **kwargs
            Accepts: from, to, subject, username, password, server, port
        """
        super().__init__()
        # PERFORM SOME VALIDATION
        self.email_subject = getenv("EMAIL_SUBJECT_LINE", self.email_subject)
        self.email_from = getenv("EMAIL_FROM_ADDRESS", self.email_from)
        self.email_to = getenv("EMAIL_TO_ADDRESS", self.email_to)
        self.email_username = getenv("EMAIL_USERNAME", self.email_username)
        self._email_password = getenv("EMAIL_PASSWORD", self._email_password)
        self.email_smtp_server = getenv("EMAIL_SMTP_SERVER", self.email_smtp_server)
        self.email_smtp_server_port = int(
            getenv("EMAIL_SMTP_PORT", self.email_smtp_server_port)
        )
        self.email_use_starttls = _should_use_starttls(self.email_smtp_server_port)
        self.title_prefix = (getenv("EMAIL_TITLE_PREFIX") or "CampScout").strip()
        prio = (getenv("EMAIL_PRIORITY") or "high").strip().lower()
        self.email_priority = prio if prio in ("high", "normal") else "high"
        self.action_buttons = _env_bool("EMAIL_ACTION_BUTTONS", True)
        self.grouped_alerts = _env_bool("EMAIL_GROUPED_ALERTS", True)
        self.html_format = _env_bool("EMAIL_HTML", True)
        self.portal_url = (getenv("HA_PORTAL_URL") or "http://camp.internal").strip()

        if any(
            [
                self.email_to in [None, ""],
                self.email_username in [None, ""],
                self._email_password in [None, ""],
            ]
        ):
            variable_names = "\n\t".join(EmailConfig.ENVIRONMENT_VARIABLE_NAMES)
            optional_variable_names = "\n\t".join(
                EmailConfig.OPTIONAL_ENVIRONMENT_VARIABLE
            )
            error_message = (
                "Email Notification Auth Parameters not set. Run `camply configure` "
                f"or set the following Environment Variables:\n\t{variable_names}"
                "\nOptional Environment Variables:\n\t"
                f"{optional_variable_names}"
            )
            logger.error(error_message)
            raise EnvironmentError(error_message)
        # ATTEMPT AN EMAIL LOGIN AT INIT TO THROW ERRORS EARLY
        _email_server = _connect_smtp(
            server=self.email_smtp_server,
            port=self.email_smtp_server_port,
            username=self.email_username,
            password=self._email_password,
            use_starttls=self.email_use_starttls,
        )
        _email_server.quit()

    def send_message(self, message: str, **kwargs) -> None:
        """
        Send a message via Email

        Parameters
        ----------
        message: str
            Email Body
        **kwargs
            Accepts: from, to, subject, username, password, server, port,
            ignore_quiet_hours

        Returns
        -------
        object
        """
        if not kwargs.get("ignore_quiet_hours", False) and is_in_quiet_hours():
            logger.info("Quiet hours active — suppressing Email notification.")
            return

        email = EmailMessage()
        email.set_content(message)
        html_body: Optional[str] = kwargs.get("html_body")
        if html_body:
            email.add_alternative(html_body, subtype="html")
        email["Subject"] = kwargs.get("subject", self.email_subject)
        email["From"] = kwargs.get("from", self.email_from)
        raw_to = kwargs.get("to", self.email_to)
        recipients = [addr.strip() for addr in str(raw_to).split(",") if addr.strip()]
        email["To"] = ", ".join(recipients)
        priority = str(kwargs.get("priority", self.email_priority) or "normal").lower()
        if priority == "high":
            email["X-Priority"] = "1"
            email["Importance"] = "High"
        email_server_user = kwargs.get("username", self.email_username)
        email_server_password = kwargs.get("password", self._email_password)
        email_server_smtp_server = kwargs.get("server", self.email_smtp_server)
        email_server_smtp_server_port = int(
            kwargs.get("port", self.email_smtp_server_port)
        )
        use_starttls = kwargs.get(
            "use_starttls", _should_use_starttls(email_server_smtp_server_port)
        )
        email_server = _connect_smtp(
            server=email_server_smtp_server,
            port=email_server_smtp_server_port,
            username=email_server_user,
            password=email_server_password,
            use_starttls=use_starttls,
        )
        logger.info(f"Sending Email to {email['To']}: {email['Subject']}")
        email_server.send_message(email)
        logger.info("Email sent successfully")
        email_server.quit()

    def _send_campsite_batch(self, batch: List[AvailableCampsite]) -> None:
        master_email_body_list = []
        for campsite in batch:
            message_title, formatted_dict = self.format_standard_campsites(
                campsite=campsite,
            )
            fields = [message_title]
            for key, value in formatted_dict.items():
                if key == "Permitted Equipment":
                    value = value.replace("\n  - ", "\n  \t  - ")
                fields.append(f"\t{key}: {value}")
            if self.action_buttons and self.portal_url:
                fields.append(f"\tOpen CampScout: {self.portal_url}")
            composed_message = "\n".join(fields) + "\n\n"
            master_email_body_list.append(composed_message)
        master_email_body = "\n".join(master_email_body_list)
        summary_title, _, _ = format_digest_summary(
            campsites=batch,
            title_prefix=self.title_prefix,
        )
        subject = (
            summary_title
            if self.email_subject in (EmailConfig.DEFAULT_SUBJECT_LINE, "CampScout Notification", "")
            else self.email_subject
        )
        html_body = (
            _build_campsite_html(
                campsites=batch,
                title_prefix=self.title_prefix,
                include_buttons=self.action_buttons,
                portal_url=self.portal_url,
            )
            if self.html_format
            else None
        )
        self.send_message(
            message=master_email_body,
            subject=subject,
            html_body=html_body,
            priority=self.email_priority,
            ignore_quiet_hours=True,
        )

    def send_campsites(self, campsites: List[AvailableCampsite], **kwargs) -> None:
        """
        Send a message with a campsite object

        Parameters
        ----------
        campsites: List[AvailableCampsite]
        """
        if len(campsites) == 0:
            return
        if is_in_quiet_hours():
            logger.info(
                "Quiet hours active — suppressing Email alert for %d site(s).",
                len(campsites),
            )
            return

        if self.grouped_alerts or len(campsites) == 1:
            self._send_campsite_batch(campsites)
        else:
            for campsite in campsites:
                self._send_campsite_batch([campsite])
