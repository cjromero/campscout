"""
Offline unit tests for Washington, BC Parks, and Parks Canada via GoingToCamp.
"""

from datetime import date

import pytest

from camply.providers.going_to_camp.going_to_camp_provider import (
    CAMP_SITE,
    NON_GROUP_EQUIPMENT,
    GoingToCamp,
)
from camply.providers.going_to_camp.rec_areas import RECREATION_AREAS


@pytest.mark.parametrize(
    ("domain", "expected_id", "expected_name_part"),
    [
        ("washington.goingtocamp.com", 3, "Washington"),
        ("tacomapower.goingtocamp.com", 6, "Tacoma"),
        ("camping.bcparks.ca", 12, "BC Parks"),
        ("reservation.pc.gc.ca", 14, "Parks Canada"),
    ],
)
def test_going_to_camp_western_and_canada_rec_areas(
    domain, expected_id, expected_name_part
):
    assert domain in RECREATION_AREAS
    ra = RECREATION_AREAS[domain]
    assert ra.recreation_area_id == expected_id
    assert expected_name_part in ra.recreation_area


def test_going_to_camp_reservation_link():
    gtc = GoingToCamp()
    url = gtc.get_reservation_link(
        rec_area_domain_name="camping.bcparks.ca",
        resource_location_id=-2147483600,
        map_id=-2147483500,
        equipment_id=NON_GROUP_EQUIPMENT,
        sub_equipment_id=None,
        party_size=2,
        start_date=date(2027, 7, 10),
        end_date=date(2027, 7, 13),
    )
    assert url.startswith("https://camping.bcparks.ca/create-booking/results?")
    assert "startDate=2027-07-10" in url
    assert "endDate=2027-07-13" in url
    assert "resourceLocationId=-2147483600" in url


def test_find_campgrounds_bc_parks_mocked_en_ca(monkeypatch):
    gtc = GoingToCamp()

    def fake_api(rec_area_id, endpoint_name, params=None):
        assert rec_area_id == 12
        if endpoint_name == "LIST_CAMPGROUNDS":
            return [
                {
                    "resourceLocationId": -100,
                    "resourceCategoryIds": [CAMP_SITE],
                    "localizedValues": [{"fullName": "Joffre Lakes Campground"}],
                    "region": "Sea to Sky",
                    "park_alerts": {"en-CA": [{"messageTitle": "Trail open"}]},
                },
                {
                    "resourceLocationId": -101,
                    "resourceCategoryIds": [],  # should be filtered out
                    "localizedValues": [{"fullName": "Day Use Only"}],
                },
            ]
        if endpoint_name == "CAMP_DETAILS":
            return [{"resourceLocationId": -100, "mapId": -200}]
        raise AssertionError(f"Unexpected endpoint: {endpoint_name}")

    monkeypatch.setattr(gtc, "_api_request", fake_api)
    results = gtc.find_campgrounds(rec_area_id=[12], search_string="Joffre")
    assert len(results) == 1
    assert results[0].facility_name == "Joffre Lakes Campground"
    assert results[0].facility_id == -100
    assert results[0].recreation_area_id == 12
    assert results[0].map_id == -200


def test_find_campgrounds_skips_facilities_missing_from_maps(monkeypatch):
    """Regression test for WA State Parks / Parks Canada KeyError on missing map entries."""
    gtc = GoingToCamp()

    def fake_api(rec_area_id, endpoint_name, params=None):
        if endpoint_name == "LIST_CAMPGROUNDS":
            return [
                {
                    "resourceLocationId": -999,
                    "resourceCategoryIds": [CAMP_SITE],
                    "localizedValues": [{"fullName": "Orphan Location"}],
                },
                {
                    "resourceLocationId": -100,
                    "resourceCategoryIds": [CAMP_SITE],
                    "localizedValues": [{"fullName": "Tunnel Mountain Village I"}],
                },
            ]
        if endpoint_name == "CAMP_DETAILS":
            return [{"resourceLocationId": -100, "mapId": -200}]
        raise AssertionError(f"Unexpected endpoint: {endpoint_name}")

    monkeypatch.setattr(gtc, "_api_request", fake_api)
    results = gtc.find_campgrounds(rec_area_id=[14], search_string="")
    assert len(results) == 1
    assert results[0].facility_name == "Tunnel Mountain Village I"


def test_find_campgrounds_uses_root_map_id_from_resource_location(monkeypatch):
    """Support newer GoingToCamp payloads where /api/maps has resourceLocationId=None."""
    gtc = GoingToCamp()

    def fake_api(rec_area_id, endpoint_name, params=None):
        if endpoint_name == "LIST_CAMPGROUNDS":
            return [
                {
                    "resourceLocationId": -2147483606,
                    "rootMapId": -2147483576,
                    "resourceCategoryIds": [CAMP_SITE],
                    "localizedValues": [{"fullName": "Golden Ears Provincial Park"}],
                }
            ]
        if endpoint_name == "CAMP_DETAILS":
            return [{"resourceLocationId": None, "mapId": -2147483552}]
        raise AssertionError(f"Unexpected endpoint: {endpoint_name}")

    monkeypatch.setattr(gtc, "_api_request", fake_api)
    results = gtc.find_campgrounds(rec_area_id=[12], search_string="Golden Ears")
    assert len(results) == 1
    assert results[0].facility_id == -2147483606
    assert results[0].map_id == -2147483576
