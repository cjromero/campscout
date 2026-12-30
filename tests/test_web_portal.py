"""
Offline unit tests for Web Portal region registry, lookup, availability,
cancellation policies, and watch command builder.
"""

import pytest

from camply.search import CAMPSITE_SEARCH_PROVIDER
from web import availability, campground_info, lookup, manager, portal_health, regions


def test_all_regions_reference_registered_providers():
    expected_ids = {"CO", "UT", "NV", "CA", "OR", "ID", "WY", "MT", "WA", "BC", "AB"}
    actual_ids = {r["id"] for r in regions.list_regions()}
    assert expected_ids.issubset(actual_ids)

    for reg in regions.list_regions():
        assert len(reg["providers"]) >= 1
        for entry in reg["providers"]:
            assert entry["provider"] in CAMPSITE_SEARCH_PROVIDER
            if entry["provider"] == "GoingToCamp":
                assert isinstance(entry.get("rec_area_id"), int)


def test_search_region_parallel_and_fault_isolated(monkeypatch):
    lookup._cache.clear()

    def fake_search(provider, query, state=None, rec_area_id=None, label_override=None, limit=25):
        if rec_area_id == 12:
            return [
                {
                    "id": 100,
                    "name": "Joffre Lakes",
                    "recreation_area": "BC Parks",
                    "recreation_area_id": 12,
                    "state": "",
                    "provider": "GoingToCamp",
                    "provider_label": label_override or "BC Parks",
                }
            ]
        raise RuntimeError("Simulated provider timeout")

    monkeypatch.setattr(lookup, "search_campgrounds", fake_search)
    res = lookup.search_region("BC", "Joffre")
    assert len(res["results"]) == 1
    assert res["results"][0]["name"] == "Joffre Lakes"
    assert res["results"][0]["recreation_area_id"] == 12
    assert len(res["errors"]) == 1


def test_check_availability_goingtocamp_requires_rec_area():
    with pytest.raises(ValueError, match="recreation area ID"):
        availability.check_availability(
            provider="GoingToCamp",
            campground_ids=[123],
            rec_area_ids=[],
            start_date="2027-07-01",
            end_date="2027-07-03",
            nights=2,
        )


def test_check_availability_converts_system_exit(monkeypatch):
    availability._cache.clear()

    class _ExitingSearch:
        def __init__(self, **kwargs):
            raise SystemExit(1)

    monkeypatch.setitem(availability.CAMPSITE_SEARCH_PROVIDER, "MockExitProvider", _ExitingSearch)
    with pytest.raises(ValueError, match="could not complete"):
        availability.check_availability(
            provider="MockExitProvider",
            campground_ids=[999],
            rec_area_ids=[],
            start_date="2027-07-01",
            end_date="2027-07-03",
            nights=2,
        )


@pytest.mark.parametrize(
    "provider",
    [
        "RecreationDotGov",
        "ColoradoStateParks",
        "LarimerCounty",
        "UtahStateParks",
        "MontanaStateParks",
        "OregonStateParks",
        "NewMexicoStateParks",
        "ArizonaStateParks",
        "ReserveCalifornia",
        "ReserveNevada",
        "WyomingStateParks",
        "OregonMetro",
        "GoingToCamp",
    ],
)
def test_cancellation_policies_present_for_all_providers(provider):
    policy = campground_info._cancellation_policy_for(provider, "")
    assert policy.get("summary")
    assert policy.get("policy_url", "").startswith("https://")


def test_build_camply_command_includes_rec_area_for_goingtocamp():
    search = {
        "slug": "banff_test",
        "provider": "GoingToCamp",
        "campground_ids": [-100],
        "rec_area_ids": [14],
        "campsite_ids": [],
        "start_date": "2027-07-10",
        "end_date": "2027-07-13",
        "nights": 3,
        "weekends_only": False,
        "days_of_week": [],
        "equipment_type": "",
        "equipment_length": 0,
        "continuous": True,
        "polling_interval": 10,
        "search_forever": True,
        "notify_first_try": True,
        "offline_search": True,
        "debug": False,
    }
    cfg = {
        "default_notifications": ["homeassistant"],
        "default_polling_interval": 10,
    }
    cmd = manager.build_camply_command(search, settings=cfg)
    assert "--provider" in cmd and "GoingToCamp" in cmd
    assert "--rec-area" in cmd and "14" in cmd
    assert "--campground" in cmd and "-100" in cmd
    assert "--notifications" in cmd and "homeassistant" in cmd


def test_run_portal_health_checks_mocked(monkeypatch):
    def fake_search(provider, query, state=None, rec_area_id=None, label_override=None, limit=3):
        if provider == "ReserveNevada":
            raise RuntimeError("timeout")
        return [{"name": f"Sample {query}", "id": 1}]

    monkeypatch.setattr(portal_health, "search_campgrounds", fake_search)
    res = portal_health.run_portal_health_checks()
    assert res["total"] == len(portal_health.PORTAL_CHECKS)
    assert res["passed"] == res["total"] - 1
    nv = next(r for r in res["results"] if r["id"] == "nv_state")
    assert nv["status"] == "error"
    assert "timeout" in nv["error"]


def test_get_status_reports_found_and_preserves_is_running(monkeypatch):
    from web.manager import ProcessManager, WorkerRuntime

    class _AliveProc:
        returncode = None

    pm = ProcessManager.__new__(ProcessManager)
    pm.workers = {
        1: WorkerRuntime(search_id=1, slug="found_watch", process=_AliveProc(), pid=999),
        2: WorkerRuntime(search_id=2, slug="running_watch", process=_AliveProc(), pid=1000),
    }

    fake_found = {
        "found_watch": [
            {
                "campsite_id": 42,
                "site_name": "024",
                "loop_name": "A",
                "booking_date": "2027-06-10",
                "booking_end_date": "2027-06-13",
                "booking_nights": 3,
                "booking_url": "https://www.recreation.gov/camping/campsites/42",
            }
        ],
        "running_watch": [],
    }
    monkeypatch.setattr("web.manager.read_found_sites", lambda slug: fake_found.get(slug, []))

    st_found = pm.get_status({"id": 1, "slug": "found_watch", "end_date": "2099-01-01", "auto_expire": True, "enabled": True})
    assert st_found["status"] == "found"
    assert st_found["is_running"] is True
    assert st_found["process_alive"] is True
    assert st_found["pid"] == 999
    assert st_found["found_count"] == 1
    assert st_found["latest_found"]["site_name"] == "024"
    assert st_found["latest_found"]["booking_url"].endswith("/42")

    st_running = pm.get_status({"id": 2, "slug": "running_watch", "end_date": "2099-01-01", "auto_expire": True, "enabled": True})
    assert st_running["status"] == "running"
    assert st_running["is_running"] is True
    assert st_running["latest_found"] is None

    # Enabled watch with no live subprocess (e.g. between polls / restarting) still reports running
    st_between = pm.get_status({"id": 4, "slug": "running_watch", "end_date": "2099-01-01", "auto_expire": True, "enabled": True})
    assert st_between["status"] == "running"
    assert st_between["is_running"] is True
    assert st_between["process_alive"] is False
    assert st_between["pid"] is None

    # Explicitly disabled watch reports stopped
    st_stopped = pm.get_status({"id": 5, "slug": "running_watch", "end_date": "2099-01-01", "auto_expire": True, "enabled": False})
    assert st_stopped["status"] == "stopped"
    assert st_stopped["is_running"] is False

    st_expired = pm.get_status({"id": 3, "slug": "found_watch", "end_date": "2020-01-01", "auto_expire": True, "enabled": False})
    assert st_expired["status"] == "expired"
    assert st_expired["is_running"] is False


def test_all_region_providers_have_valid_category():
    from web.regions import list_park_categories, list_regions

    valid = {c["id"] for c in list_park_categories()}
    assert valid == {"national", "state", "county", "misc"}
    for region in list_regions():
        for entry in region["providers"]:
            assert entry.get("category") in valid, f"{region['id']}:{entry}"


def test_list_region_parks_filters_by_category_and_sorts(monkeypatch):
    import types
    from web import lookup

    class _FakeFac:
        def __init__(self, fid, name, ra_id=None):
            self.facility_id = fid
            self.facility_name = name
            self.recreation_area = "Test Area"
            self.recreation_area_id = ra_id
            self.state = "CO"

    class _FakeProv:
        def find_campgrounds(self, search_string=None, verbose=False, log=False, **kwargs):
            return [_FakeFac(2, "Zeta Park"), _FakeFac(1, "Alpha Park")]

    class _FakeSearch:
        provider_class = _FakeProv

    monkeypatch.setitem(lookup.CAMPSITE_SEARCH_PROVIDER, "ColoradoStateParks", _FakeSearch)
    monkeypatch.setattr(lookup, "get_cached_campground", lambda *a, **k: None)
    monkeypatch.setattr(lookup, "set_cached_campground", lambda *a, **k: None)

    res = lookup.list_region_parks("CO", category="state", refresh=True)
    assert res["region"] == "CO"
    assert res["category"] == "state"
    assert [p["name"] for p in res["parks"]] == ["Alpha Park", "Zeta Park"]

    empty = lookup.list_region_parks("UT", category="county", refresh=True)
    assert empty["parks"] == []


def test_extract_amenities_from_description_and_sites():
    am_yes = campground_info._extract_amenities(
        "Flush toilets and drinking water are available. RV dump station on site. Are There Electric Hookups Available? Yes. 49 campsites have electric hookups.",
        [],
    )
    assert am_yes["electric"]["status"] == "yes"
    assert am_yes["water"]["status"] == "yes"
    assert am_yes["dump"]["status"] == "yes"

    am_no = campground_info._extract_amenities(
        "Rustic sites without hookups. No drinking water and no dump station.",
        [],
    )
    assert am_no["electric"]["status"] == "no"
    assert am_no["water"]["status"] == "no"
    assert am_no["dump"]["status"] == "no"

    am_sites = campground_info._extract_amenities(
        "",
        [{"has_electric": True, "has_water_hookup": True}, {"has_electric": False, "has_water_hookup": False}],
    )
    assert am_sites["electric"]["status"] == "yes"
    assert "1 site" in am_sites["electric"]["detail"]
    assert am_sites["water"]["status"] == "yes"
    assert am_sites["dump"]["status"] == "unknown"


def test_haversine_miles_known_distances():
    from web.geo import haversine_miles

    # Identical points -> 0 miles
    assert haversine_miles(40.3596, -105.6032, 40.3596, -105.6032) == pytest.approx(0.0, abs=1e-6)

    # Douglas County, CO -> Moraine Park Campground (~72 mi straight line)
    co_to_rmnp = haversine_miles(39.47556, -104.87580, 40.3596, -105.6032)
    assert co_to_rmnp is not None and 68 <= co_to_rmnp <= 76

    # Amarillo, TX -> Moraine Park Campground (~405 mi straight line)
    tx_to_rmnp = haversine_miles(35.21103, -101.83037, 40.3596, -105.6032)
    assert tx_to_rmnp is not None and 395 <= tx_to_rmnp <= 425

    # Invalid / out-of-range coordinates -> None
    assert haversine_miles(None, -105.0, 40.0, -105.0) is None
    assert haversine_miles(95.0, -105.0, 40.0, -105.0) is None
    assert haversine_miles(40.0, -200.0, 40.0, -105.0) is None
    assert haversine_miles("abc", -105.0, 40.0, -105.0) is None


def test_directions_url_builds_google_maps_driving_link():
    from urllib.parse import parse_qs, urlparse
    from web.geo import directions_url

    url = directions_url(
        dest_lat=40.3596,
        dest_lon=-105.6032,
        home_lat=39.47556,
        home_lon=-104.87580,
    )
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    assert parsed.scheme == "https"
    assert parsed.netloc == "www.google.com"
    assert parsed.path == "/maps/dir/"
    assert qs["api"] == ["1"]
    assert qs["origin"] == ["39.47556,-104.8758"]
    assert qs["destination"] == ["40.3596,-105.6032"]
    assert qs["travelmode"] == ["driving"]

    # Missing home coords -> falls back to pin search URL
    fallback = directions_url(dest_lat=40.3596, dest_lon=-105.6032)
    fb_parsed = urlparse(fallback)
    assert fb_parsed.path == "/maps/search/"
    assert parse_qs(fb_parsed.query)["query"] == ["40.3596,-105.6032"]

    # Invalid destination -> empty string
    assert directions_url(dest_lat=None, dest_lon=-105.6) == ""
    assert directions_url(dest_lat=120, dest_lon=-105.6) == ""


def test_geocode_address_flags_ambiguity_and_returns_candidates(monkeypatch):
    from web import geo

    class _FakeResp:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            pass

        def json(self):
            return self._payload

    monkeypatch.setattr(
        geo.requests,
        "get",
        lambda *a, **k: _FakeResp(
            [
                {
                    "lat": "35.2110253",
                    "lon": "-101.8303707",
                    "display_name": "569, East 2nd Avenue, Amarillo, Texas, 79101, USA",
                },
                {
                    "lat": "39.4755619",
                    "lon": "-104.8758046",
                    "display_name": "569, East 2nd Avenue, Douglas County, Colorado, 80108, USA",
                },
            ]
        ),
    )

    res = geo.geocode_address("569 East 2nd Avenue")
    assert res["ambiguous"] is True
    assert len(res["candidates"]) == 2
    assert res["lat"] == 35.21103
    assert res["lon"] == -101.83037
    assert res["candidates"][1]["lat"] == 39.47556
    assert res["candidates"][1]["lon"] == -104.8758

    monkeypatch.setattr(geo.requests, "get", lambda *a, **k: _FakeResp([]))
    assert geo.geocode_address("NoSuchPlaceXYZ123") is None

    with pytest.raises(ValueError):
        geo.geocode_address("x")


def test_climate_monthly_normals_and_summary(monkeypatch):
    from web import climate

    daily = {
        "time": ["2024-05-10", "2024-05-11", "2024-06-01", "2024-07-15", "2024-08-15"],
        "temperature_2m_max": [60.0, 64.0, 72.0, 78.0, 76.0],
        "temperature_2m_min": [32.0, 36.0, 40.0, 45.0, 44.0],
    }
    normals = climate.compute_monthly_normals(daily)
    assert normals["5"] == {"high_f": 62, "low_f": 34}
    assert normals["7"] == {"high_f": 78, "low_f": 45}

    raw = {"elevation_ft": 8130, "years": "2021–2025", "months": normals}
    may_trip = climate.summarize_climate(raw, "2027-05-28", "2027-05-31")
    assert may_trip["label"] == "May avg"
    assert may_trip["high_f"] == 62
    assert may_trip["low_f"] == 34
    assert may_trip["trip_months"] == [5]

    span_trip = climate.summarize_climate(raw, "2027-05-30", "2027-06-02")
    assert span_trip["label"] == "May–Jun avg"
    assert span_trip["high_f"] == 67
    assert span_trip["low_f"] == 37
    assert span_trip["trip_months"] == [5, 6]

    default_sum = climate.summarize_climate(raw)
    assert default_sum["label"] == "Jun–Aug avg"
    assert default_sum["high_f"] == round((72 + 78 + 76) / 3)

    # Cache hit skips network request
    monkeypatch.setattr(climate, "get_cached_campground", lambda *a, **k: raw)
    monkeypatch.setattr(climate.requests, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should use cache")))
    assert climate.get_monthly_climate(40.3596, -105.6032) == raw

    # Upstream failure returns None cleanly
    monkeypatch.setattr(climate, "get_cached_campground", lambda *a, **k: None)
    monkeypatch.setattr(climate.requests, "get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("timeout")))
    assert climate.get_monthly_climate(40.3596, -105.6032) is None


def test_sanitize_svg_map_strips_ai_blobs_scripts_and_parses_viewbox():
    raw = (
        '<?xml version="1.0"?>'
        '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd" ['
        '<!ENTITY ns_ai "http://ns.adobe.com/AdobeIllustrator/10.0/">]>'
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:i="&ns_ai;" viewBox="0 0 1006 1003">'
        '<i:pgfRef xlink:href="#adobe_illustrator_pgf"/>'
        '<g i:extraneous="self" onclick="alert(1)"><path d="M0 0 L10 10"/></g>'
        '<foreignObject><div/></foreignObject>'
        '<script>alert(1)</script>'
        '<i:pgf id="adobe_illustrator_pgf"><![CDATA[HUGE_BLOB]]></i:pgf>'
        '</svg>'
    )
    clean, w, h = campground_info.sanitize_svg_map(raw)
    assert (w, h) == (1006, 1003)
    assert "<path" in clean
    assert "HUGE_BLOB" not in clean
    assert "<script" not in clean.lower()
    assert "foreignObject" not in clean
    assert "onclick=" not in clean
    assert "<!DOCTYPE" not in clean
    assert "&ns_ai;" not in clean
    assert "http://ns.adobe.com/AdobeIllustrator/10.0/" in clean


def test_parse_ra_campsite_extracts_svg_coords_photo_and_hookups():
    rec = {
        "id": 73161,
        "name": "001BC",
        "prodGrpName": "RV Electric",
        "prodInfo": {"typeOfUseLabel": "Overnight"},
        "reservableType": "RESERVABLE",
        "details": {
            "siteCode": "001BC",
            "loopName": "Aspen Loop",
            "imageURL": "/webphotos//CO/pid50032/sid73161/0/180x120.jpg",
            "crossOverURL": "/camping/mueller/r/campsiteDetails.do?siteId=73161",
            "keySiteAttributes": [
                {"key": "109", "label": "Max Vehicle Length", "value": "35"},
            ],
            "attributes": [
                {"name": "Electricity Hookup", "displayValue": ["50 Amp"]},
                {"name": "Water Hookup", "displayValue": ["Yes"]},
                {"name": "Pets Allowed", "displayValue": ["Domestic"]},
                {"name": "Driveway Entry", "displayValue": ["Pull-Through"]},
            ],
        },
    }
    site = campground_info._parse_ra_campsite(
        rec,
        site_pos={"x": 199, "y": 227},
        host="https://www.reserveamerica.com",
        park_url="https://www.reserveamerica.com/camping/mueller",
    )
    assert site["id"] == 73161
    assert site["map_x"] == 199.0
    assert site["map_y"] == 227.0
    assert site["max_length"] == 35
    assert site["has_electric"] is True
    assert site["has_water_hookup"] is True
    assert site["photo_url"] == "https://www.reserveamerica.com/webphotos/CO/pid50032/sid73161/0/540x360.jpg"
    assert site["booking_url"].startswith("https://www.reserveamerica.com/camping/mueller/r/campsiteDetails.do")


def test_fetch_ra_map_and_campsites_sets_svg_mode_and_caches_svg(monkeypatch):
    cached_writes = {}
    monkeypatch.setattr(campground_info, "set_cached_campground", lambda k, v: cached_writes.__setitem__(k, v))

    class _FakeResp:
        ok = True
        status_code = 200

        def json(self):
            return {
                "totalPages": 1,
                "control": {"currentPage": 0},
                "resultsMap": {
                    "svgDefinition": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 800"><path d="M0 0"/></svg>',
                    "assets": [
                        {"category": "SITE", "items": [{"key": "73161", "position": {"x": 200, "y": 300}}]},
                        {"category": "AMENITY", "items": [{"label": "Comfort Station", "position": {"x": 100, "y": 120}}]},
                    ],
                },
                "records": [
                    {
                        "id": 73161,
                        "name": "001",
                        "prodGrpName": "Standard",
                        "details": {"siteCode": "001", "loopName": "Loop A"},
                    }
                ],
            }

    class _FakeSession:
        def get(self, *a, **k):
            return _FakeResp()

    class _FakeProv:
        session = _FakeSession()

        def authenticate(self):
            pass

    res = campground_info._fetch_ra_map_and_campsites(
        provider_name="ColoradoStateParks",
        provider_obj=_FakeProv(),
        contract_code="CO",
        facility_id=50032,
        host="https://www.reserveamerica.com",
        park_url="https://www.reserveamerica.com/park",
    )
    assert res["map_mode"] == "svg"
    assert res["has_site_map"] is True
    assert res["svg_map_url"] == "/api/campgrounds/ColoradoStateParks/50032/map.svg"
    assert (res["svg_width"], res["svg_height"]) == (1000, 800)
    assert len(res["map_amenities"]) == 1
    assert "__ra_svg__:ColoradoStateParks:50032" in cached_writes
