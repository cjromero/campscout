"""
Offline unit tests for Western US UseDirect state park providers
(ReserveNevada, WyomingStateParks, ReserveCalifornia, OregonMetro).
"""

import pytest

from camply.providers import (
    OregonMetro,
    ReserveCalifornia,
    ReserveNevada,
    WyomingStateParks,
)
from camply.search import CAMPSITE_SEARCH_PROVIDER
from camply.search.search_usedirect import (
    SearchOregonMetro,
    SearchReserveCalifornia,
    SearchReserveNevada,
    SearchWyomingStateParks,
)


@pytest.mark.parametrize(
    ("provider_cls", "search_cls", "state_code", "expected_host"),
    [
        (ReserveNevada, SearchReserveNevada, "NV", "nevadardr.usedirect.com"),
        (WyomingStateParks, SearchWyomingStateParks, "WY", "wyordr.usedirect.com"),
        (ReserveCalifornia, SearchReserveCalifornia, "CA", "recreation-management.tylerapp.com"),
        (OregonMetro, SearchOregonMetro, "OR", "oregonrdr.usedirect.com"),
    ],
)
def test_usedirect_western_providers_configured(
    provider_cls, search_cls, state_code, expected_host
):
    assert provider_cls.state_code == state_code
    assert expected_host in provider_cls.base_url
    assert CAMPSITE_SEARCH_PROVIDER[provider_cls.__name__] is search_cls


def test_reserve_california_booking_url_format():
    provider = ReserveCalifornia()
    url = provider.get_booking_url(recreation_area_id=625, facility_id=1234)
    assert url == "https://www.reservecalifornia.com/park/625/1234"


def test_reserve_nevada_and_wyoming_urls():
    nv = ReserveNevada()
    wy = WyomingStateParks()
    assert nv.campground_url == "https://reservenevada.com"
    assert nv.rdr_path == "nevadardr/"
    assert wy.campground_url == "https://reserve.wyoming.gov"
    assert wy.rdr_path == "wyomingrdr/"
