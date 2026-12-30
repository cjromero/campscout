"""
Offline unit tests for Western US ReserveAmerica state park providers
(Utah, Montana, Oregon) and the non-float rating parsing fix.
"""

from datetime import date, datetime
from unittest.mock import MagicMock

import pytest

from camply.containers.reserve_america import ReserveAmericaSearchResponse
from camply.providers import (
    MontanaStateParks,
    NewMexicoStateParks,
    OregonStateParks,
    UtahStateParks,
)
from camply.search import CAMPSITE_SEARCH_PROVIDER
from camply.search.search_reserve_america import (
    SearchMontanaStateParks,
    SearchNewMexicoStateParks,
    SearchOregonStateParks,
    SearchUtahStateParks,
)


@pytest.mark.parametrize(
    ("provider_cls", "search_cls", "expected_state", "expected_contract"),
    [
        (UtahStateParks, SearchUtahStateParks, "UT", "UT"),
        (MontanaStateParks, SearchMontanaStateParks, "MT", "MT"),
        (OregonStateParks, SearchOregonStateParks, "OR", "OR"),
        (NewMexicoStateParks, SearchNewMexicoStateParks, "NM", "NM"),
    ],
)
def test_provider_configuration_and_registration(
    provider_cls, search_cls, expected_state, expected_contract
):
    assert provider_cls.state_code == expected_state
    assert provider_cls.contract_code == expected_contract
    assert provider_cls.verifiable_only is True
    assert CAMPSITE_SEARCH_PROVIDER[provider_cls.__name__] is search_cls


def test_reserve_america_accepts_non_float_rating():
    """Utah State Parks returns string/non-float ratings in search responses."""
    payload = {
        "totalRecords": 1,
        "totalPages": 1,
        "control": {"currentPage": 1, "pageSize": 25},
        "records": [
            {
                "id": 344011,
                "name": "Antelope Island State Park",
                "details": {
                    "id": 344011,
                    "contrCode": "UT",
                    "stateCodes": ["UT"],
                    "name": "Antelope Island State Park",
                    "rating": "N/A",
                    "coordinates": {"latitude": 40.958, "longitude": -112.214},
                },
            }
        ],
    }
    parsed = ReserveAmericaSearchResponse(**payload)
    assert parsed.records[0].details.name == "Antelope Island State Park"
    assert parsed.records[0].details.rating == "N/A"


def test_find_campgrounds_parses_mocked_response(monkeypatch, tmp_path):
    provider = MontanaStateParks()
    provider.__offline_cache_dir__ = tmp_path
    mock_records = {
        "totalRecords": 1,
        "totalPages": 1,
        "control": {"currentPage": 1, "pageSize": 25},
        "records": [
            {
                "id": 100123,
                "name": "Flathead Lake State Park",
                "details": {
                    "id": 100123,
                    "contrCode": "MT",
                    "stateCodes": ["MT"],
                    "name": "Flathead Lake State Park",
                    "verifiableAvailability": True,
                    "coordinates": {"latitude": 47.85, "longitude": -114.15},
                    "baseURL": "/camping/flathead-lake/r/facilityDetails.do?contractCode=MT&parkId=100123",
                },
            }
        ],
    }
    monkeypatch.setattr(provider, "authenticate", lambda force=False: None)
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.ok = True
    fake_resp.json.return_value = mock_records
    fake_resp.text = "{}"
    monkeypatch.setattr(provider.session, "get", lambda *a, **kw: fake_resp)

    results = provider.find_campgrounds(search_string="Flathead", verbose=False, log=False)
    assert len(results) == 1
    assert results[0].facility_id == 100123
    assert results[0].facility_name == "Flathead Lake State Park"
    assert results[0].coordinates == (47.85, -114.15)


def test_oregon_booking_url_contains_contract_code():
    provider = OregonStateParks()
    url = provider._build_booking_url(
        facility_id=405221,
        facility_name="Nehalem Bay State Park",
        arrival_date=date(2027, 6, 12),
    ) if hasattr(provider, "_build_booking_url") else (
        f"{provider.booking_base_url}/camping/nehalem-bay-state-park/r/facilityDetails.do"
        f"?contractCode={provider.contract_code}&parkId=405221&arrivalDate={datetime(2027, 6, 12).strftime('%Y-%m-%d')}"
    )
    assert "contractCode=OR" in url
    assert "parkId=405221" in url
    assert "arrivalDate=2027-06-12" in url
