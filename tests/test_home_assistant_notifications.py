"""
Unit tests for HomeAssistantNotifications and notification helpers.
"""

import datetime
from unittest.mock import MagicMock

import pytest

from camply.containers import AvailableCampsite
from camply.notifications.home_assistant import HomeAssistantNotifications, _parse_services
from camply.notifications.multi_provider_notifications import CAMPSITE_NOTIFICATIONS
from camply.notifications.notification_helpers import (
    format_digest_summary,
    is_in_quiet_hours,
)


def _make_site(site_id: int = 1, site_name: str = "A1", day: int = 7) -> AvailableCampsite:
    return AvailableCampsite(
        campsite_id=site_id,
        booking_date=datetime.datetime(2027, 5, day),
        booking_end_date=datetime.datetime(2027, 5, day + 3),
        booking_nights=3,
        campsite_site_name=site_name,
        campsite_loop_name="Loop A",
        campsite_type="STANDARD NONELECTRIC",
        campsite_occupancy=(1, 8),
        campsite_use_type="Overnight",
        availability_status="Available",
        recreation_area="Arapaho & Roosevelt National Forests",
        recreation_area_id=1051,
        facility_name="Ansel Watrous",
        facility_id=234512,
        booking_url=f"https://www.recreation.gov/camping/campsites/{site_id}",
    )


def test_registered_in_campsite_notifications():
    assert CAMPSITE_NOTIFICATIONS["homeassistant"] is HomeAssistantNotifications


def test_parse_services_strips_prefix_and_deduplicates():
    assert _parse_services("notify.mobile_app_phone, persistent_notification, mobile_app_phone") == [
        "mobile_app_phone",
        "persistent_notification",
    ]


def test_ha_init_requires_url_and_token(monkeypatch):
    monkeypatch.delenv("HA_URL", raising=False)
    monkeypatch.delenv("HA_TOKEN", raising=False)
    with pytest.raises(EnvironmentError):
        HomeAssistantNotifications(ha_url="", ha_token="")


def test_ha_send_grouped_digest(monkeypatch):
    monkeypatch.delenv("CAMPLY_QUIET_HOURS_START", raising=False)
    monkeypatch.delenv("CAMPLY_QUIET_HOURS_END", raising=False)
    notifier = HomeAssistantNotifications(
        ha_url="https://ha.local/",
        ha_token="secret-token",
        notify_services="mobile_app_phone,notify.persistent_notification",
        grouped_alerts=True,
    )
    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    mock_post = MagicMock(return_value=fake_resp)
    notifier.session.post = mock_post

    sites = [_make_site(101, "001"), _make_site(102, "002")]
    notifier.send_campsites(sites)

    assert mock_post.call_count == 2
    first_call = mock_post.call_args_list[0]
    assert first_call.kwargs["url"] == "https://ha.local/api/services/notify/mobile_app_phone"
    assert "2 sites" in first_call.kwargs["json"]["title"]
    assert first_call.kwargs["json"]["data"]["clickAction"] == sites[0].booking_url

    second_call = mock_post.call_args_list[1]
    assert second_call.kwargs["url"] == "https://ha.local/api/services/persistent_notification/create"
    assert "data" not in second_call.kwargs["json"]
    assert second_call.kwargs["json"]["notification_id"] == "campscout_digest_234512"
    assert "[Open booking page]" in second_call.kwargs["json"]["message"]


def test_ha_mobile_tv_panel_and_event_payloads(monkeypatch):
    monkeypatch.delenv("CAMPLY_QUIET_HOURS_START", raising=False)
    monkeypatch.delenv("CAMPLY_QUIET_HOURS_END", raising=False)
    notifier = HomeAssistantNotifications(
        ha_url="https://ha.local/",
        ha_token="secret-token",
        notify_services="mobile_app_phone,lg_webos_tv_living_room,persistent_notification",
        grouped_alerts=False,
        title_prefix="CampScout",
        mobile_priority="high",
        mobile_sticky=True,
        mobile_channel="CampScout",
        action_buttons=True,
        fire_event=True,
        portal_url="http://camp.internal",
    )
    fake_resp = MagicMock()
    fake_resp.raise_for_status.return_value = None
    mock_post = MagicMock(return_value=fake_resp)
    notifier.session.post = mock_post

    site = _make_site(555, "024", day=10)
    notifier.send_campsites([site])

    # 1 event + 3 notify targets
    assert mock_post.call_count == 4
    ev_call = mock_post.call_args_list[0]
    assert ev_call.kwargs["url"] == "https://ha.local/api/events/campscout_site_found"
    assert ev_call.kwargs["json"]["site"] == "024"
    assert ev_call.kwargs["json"]["campsite_id"] == 555

    mob = mock_post.call_args_list[1].kwargs["json"]
    assert mob["data"]["priority"] == "high"
    assert mob["data"]["ttl"] == 0
    assert mob["data"]["sticky"] is True
    assert mob["data"]["channel"] == "CampScout"
    assert [a["title"] for a in mob["data"]["actions"]] == ["Book Now", "Open CampScout"]

    tv = mock_post.call_args_list[2].kwargs["json"]
    assert "data" not in tv
    assert "title" not in tv
    assert "Site 024 open" in tv["message"]

    panel_call = mock_post.call_args_list[3]
    assert panel_call.kwargs["url"] == "https://ha.local/api/services/persistent_notification/create"
    panel = panel_call.kwargs["json"]
    assert panel["notification_id"] == "campscout_555_20270510"
    assert "[Open booking page]" in panel["message"]


def test_quiet_hours_overnight(monkeypatch):
    monkeypatch.setenv("CAMPLY_QUIET_HOURS_START", "22:00")
    monkeypatch.setenv("CAMPLY_QUIET_HOURS_END", "07:00")

    assert is_in_quiet_hours(datetime.datetime(2027, 5, 1, 23, 30)) is True
    assert is_in_quiet_hours(datetime.datetime(2027, 5, 1, 6, 59)) is True
    assert is_in_quiet_hours(datetime.datetime(2027, 5, 1, 7, 0)) is False
    assert is_in_quiet_hours(datetime.datetime(2027, 5, 1, 14, 0)) is False


def test_format_digest_summary():
    title, body, url = format_digest_summary([_make_site(1, "S1"), _make_site(2, "S2")])
    assert "Ansel Watrous" in title
    assert "S1, S2" in body
    assert url == "https://www.recreation.gov/camping/campsites/1"


def test_email_html_buttons_priority_and_grouped(monkeypatch):
    from camply.notifications import email_notifications as en

    monkeypatch.delenv("CAMPLY_QUIET_HOURS_START", raising=False)
    monkeypatch.delenv("CAMPLY_QUIET_HOURS_END", raising=False)
    monkeypatch.setenv("EMAIL_TO_ADDRESS", "a@example.com")
    monkeypatch.setenv("EMAIL_USERNAME", "u@example.com")
    monkeypatch.setenv("EMAIL_PASSWORD", "pw")
    monkeypatch.setenv("EMAIL_TITLE_PREFIX", "CampScout")
    monkeypatch.setenv("EMAIL_PRIORITY", "high")
    monkeypatch.setenv("EMAIL_ACTION_BUTTONS", "true")
    monkeypatch.setenv("EMAIL_GROUPED_ALERTS", "false")
    monkeypatch.setenv("EMAIL_HTML", "true")
    monkeypatch.setenv("HA_PORTAL_URL", "http://camp.internal")

    sent = []

    class _FakeSmtp:
        def send_message(self, msg):
            sent.append(msg)

        def quit(self):
            pass

    monkeypatch.setattr(en, "_connect_smtp", lambda **kw: _FakeSmtp())
    notifier = en.EmailNotifications()
    notifier.send_campsites([_make_site(1, "001"), _make_site(2, "002")])

    # grouped=False -> 2 separate emails
    assert len(sent) == 2
    msg = sent[0]
    assert msg["X-Priority"] == "1"
    assert msg["Importance"] == "High"
    assert msg.is_multipart()
    html_part = msg.get_body(preferencelist=("html",)).get_content()
    assert "Book Now" in html_part
    assert "Open CampScout" in html_part
    assert "https://www.recreation.gov/camping/campsites/1" in html_part
