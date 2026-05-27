"""Unit tests for MCP tool handlers.

All external dependencies (cache, geocoder, SwissEphWrapper) are mocked.
Tests validate input validation, cache routing, and output schema.
"""
from __future__ import annotations

import time
from datetime import date, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from ephemeris.models import AyanamsaMode, HouseCusp, PlanetPosition
from vedic_engine.parashari.models import DashaPeriod, NatalChart, TransitHit
from vedic_engine.parashari.synastry import SynastryReport, SynastryTension
from scoring.models import ConflictWindow, KPConfirmation, QuietPeriod

from mcp_server.cache import ChartCache, ChartNotFoundError
from mcp_server.profile_store import ProfileStore
from mcp_server.session import make_chart_id
from mcp_server.tools.compute_chart import handle_compute_chart
from mcp_server.tools.get_dasha_timeline import handle_get_dasha_timeline
from mcp_server.tools.get_synastry_report import handle_get_synastry_report
from mcp_server.tools.get_transit_stress import handle_get_transit_stress
from mcp_server.tools.score_conflict_probability import handle_score_conflict_probability
from mcp_server.tools.manage_profiles import handle_save_profile, handle_load_profile
from mcp_server.tools.explain_window import handle_explain_window


# ------------------------------------------------------------------
# Fixtures
# ------------------------------------------------------------------

def _make_planet(name: str, lon: float, sign: str = "Aries") -> PlanetPosition:
    return PlanetPosition(
        planet=name,
        longitude=lon,
        sign=sign,
        degree_in_sign=lon % 30,
        nakshatra="Ashwini",
        nakshatra_pada=1,
        retrograde=False,
        speed=1.0,
    )


def _make_house(house: int, lon: float, sign: str = "Aries") -> HouseCusp:
    return HouseCusp(house=house, longitude=lon, sign=sign, degree_in_sign=lon % 30)


def _make_natal_chart(chart_id: str, name: str, birth_time_provided: bool = True) -> NatalChart:
    planets = {
        "Sun": _make_planet("Sun", 270.0, "Capricorn"),
        "Moon": _make_planet("Moon", 210.0, "Scorpio"),
        "Mars": _make_planet("Mars", 0.0, "Aries"),
        "Mercury": _make_planet("Mercury", 255.0, "Sagittarius"),
        "Jupiter": _make_planet("Jupiter", 30.0, "Taurus"),
        "Venus": _make_planet("Venus", 240.0, "Sagittarius"),
        "Saturn": _make_planet("Saturn", 180.0, "Libra"),
        "Rahu": _make_planet("Rahu", 60.0, "Taurus"),
        "Ketu": _make_planet("Ketu", 240.0, "Sagittarius"),
    }
    houses = [_make_house(i + 1, i * 30.0, "Aries") for i in range(12)]
    signs = [
        "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
        "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
    ]
    sign_lords = {
        "Aries": "Mars", "Taurus": "Venus", "Gemini": "Mercury",
        "Cancer": "Moon", "Leo": "Sun", "Virgo": "Mercury",
        "Libra": "Venus", "Scorpio": "Mars", "Sagittarius": "Jupiter",
        "Capricorn": "Saturn", "Aquarius": "Saturn", "Pisces": "Jupiter",
    }
    sign_to_house = {signs[i]: i + 1 for i in range(12)}
    house_to_sign = {i + 1: signs[i] for i in range(12)}
    planet_to_house = {
        "Sun": 10, "Moon": 8, "Mars": 1, "Mercury": 9,
        "Jupiter": 2, "Venus": 9, "Saturn": 7, "Rahu": 2, "Ketu": 9,
    }
    house_lord = {h: sign_lords[house_to_sign[h]] for h in range(1, 13)}

    return NatalChart(
        chart_id=chart_id,
        name=name,
        dob=date(1990, 1, 15),
        birth_time_provided=birth_time_provided,
        latitude=28.6,
        longitude=77.2,
        planets=planets,
        houses=houses,
        ascendant_sign="Aries" if birth_time_provided else None,
        moon_sign="Scorpio",
        sun_sign="Capricorn",
        sign_to_house=sign_to_house,
        planet_to_house=planet_to_house,
        house_to_sign=house_to_sign,
        house_lord=house_lord,
    )


def _make_populated_cache(*natal_charts: NatalChart) -> ChartCache:
    cache = ChartCache(ttl_seconds=3600, max_entries=500)
    for chart in natal_charts:
        cache.set(
            chart.chart_id,
            {
                "parashari": chart,
                "kp": None,
                "input": MagicMock(),
                "computed_at": time.time(),
            },
        )
    return cache


# ------------------------------------------------------------------
# ChartCache tests
# ------------------------------------------------------------------

class TestChartCache:
    def test_set_and_get(self) -> None:
        cache = ChartCache(ttl_seconds=60)
        cache.set("abc", {"data": 1})
        assert cache.get("abc") == {"data": 1}

    def test_missing_raises(self) -> None:
        cache = ChartCache()
        with pytest.raises(ChartNotFoundError):
            cache.get("nonexistent")

    def test_expired_raises(self) -> None:
        cache = ChartCache(ttl_seconds=0)
        cache.set("abc", {"data": 1})
        with pytest.raises(ChartNotFoundError):
            cache.get("abc")

    def test_delete(self) -> None:
        cache = ChartCache()
        cache.set("abc", {"data": 1})
        cache.delete("abc")
        with pytest.raises(ChartNotFoundError):
            cache.get("abc")

    def test_max_entries_eviction(self) -> None:
        cache = ChartCache(ttl_seconds=3600, max_entries=2)
        cache.set("a", {"v": 1})
        cache.set("b", {"v": 2})
        cache.set("c", {"v": 3})  # Should evict oldest
        # 'c' must be present; at most 2 entries total
        cache.get("c")
        assert len(cache._store) <= 2  # type: ignore[attr-defined]


# ------------------------------------------------------------------
# session.make_chart_id tests
# ------------------------------------------------------------------

class TestMakeChartId:
    def test_deterministic(self) -> None:
        id1 = make_chart_id("Alice", "1990-01-01", "10:30", "New Delhi, India")
        id2 = make_chart_id("Alice", "1990-01-01", "10:30", "New Delhi, India")
        assert id1 == id2

    def test_differs_for_different_inputs(self) -> None:
        id1 = make_chart_id("Alice", "1990-01-01", "10:30", "New Delhi, India")
        id2 = make_chart_id("Bob", "1990-01-01", "10:30", "New Delhi, India")
        assert id1 != id2

    def test_uuid_format(self) -> None:
        import uuid
        cid = make_chart_id("Test", "2000-06-15", None, "Mumbai, India")
        uuid.UUID(cid)  # Raises if not valid UUID


# ------------------------------------------------------------------
# handle_compute_chart tests
# ------------------------------------------------------------------

class TestHandleComputeChart:
    @pytest.mark.asyncio
    async def test_returns_chart_id_and_signs(self) -> None:
        cache = ChartCache()
        geocoder = MagicMock()
        geocoder.geocode.return_value = (28.6, 77.2)
        wrapper = MagicMock()

        natal = _make_natal_chart("ignored", "Test User")
        wrapper.compute_planet_positions.return_value = list(natal.planets.values())
        wrapper.compute_house_cusps.return_value = natal.houses
        wrapper.date_to_jd.return_value = 2451545.0

        result = await handle_compute_chart(
            name="Test User",
            dob="1990-01-15",
            birth_time="12:00",
            birth_location="New Delhi, India",
            cache=cache,
            geocoder=geocoder,
            wrapper=wrapper,
        )

        assert "chart_id" in result
        assert "moon_sign" in result
        assert "sun_sign" in result
        assert result["birth_time_provided"] is True

    @pytest.mark.asyncio
    async def test_no_birth_time_sets_flag_false(self) -> None:
        cache = ChartCache()
        geocoder = MagicMock()
        geocoder.geocode.return_value = (28.6, 77.2)
        wrapper = MagicMock()

        natal = _make_natal_chart("ignored", "Test User", birth_time_provided=False)
        wrapper.compute_planet_positions.return_value = list(natal.planets.values())
        wrapper.date_to_jd.return_value = 2451545.0

        result = await handle_compute_chart(
            name="Test User",
            dob="1990-01-15",
            birth_time=None,
            birth_location="New Delhi, India",
            cache=cache,
            geocoder=geocoder,
            wrapper=wrapper,
        )

        assert result.get("birth_time_provided") is False
        assert result.get("ascendant") is None

    @pytest.mark.asyncio
    async def test_invalid_dob_returns_error(self) -> None:
        cache = ChartCache()
        geocoder = MagicMock()
        wrapper = MagicMock()

        result = await handle_compute_chart(
            name="Test",
            dob="not-a-date",
            birth_time=None,
            birth_location="London",
            cache=cache,
            geocoder=geocoder,
            wrapper=wrapper,
        )

        assert "error" in result

    @pytest.mark.asyncio
    async def test_geocoding_error_returns_error_dict(self) -> None:
        from ephemeris.geocoder import GeocodingError
        cache = ChartCache()
        geocoder = MagicMock()
        geocoder.geocode.side_effect = GeocodingError("Location not found")
        wrapper = MagicMock()

        result = await handle_compute_chart(
            name="Test",
            dob="1990-01-15",
            birth_time="12:00",
            birth_location="Nonexistent Place XYZ",
            cache=cache,
            geocoder=geocoder,
            wrapper=wrapper,
        )

        assert "error" in result


# ------------------------------------------------------------------
# handle_get_dasha_timeline tests
# ------------------------------------------------------------------

class TestHandleGetDashaTimeline:
    @pytest.mark.asyncio
    async def test_unknown_chart_id_returns_error(self) -> None:
        cache = ChartCache()

        result = await handle_get_dasha_timeline(
            chart_id="00000000-0000-0000-0000-000000000000",
            start_date="2025-01-01",
            end_date="2025-12-31",
            cache=cache,
        )

        assert "error" in result
        assert "chart_id" in result

    @pytest.mark.asyncio
    async def test_returns_periods_list(self) -> None:
        natal = _make_natal_chart("test-chart-001", "Alice")
        cache = _make_populated_cache(natal)

        result = await handle_get_dasha_timeline(
            chart_id=natal.chart_id,
            start_date="2025-01-01",
            end_date="2025-12-31",
            cache=cache,
        )

        assert "periods" in result
        assert isinstance(result["periods"], list)
        if result["periods"]:
            period = result["periods"][0]
            assert "dasha_lord" in period
            assert "antardasha_lord" in period
            assert "conflict_tendency" in period

    @pytest.mark.asyncio
    async def test_invalid_date_returns_error(self) -> None:
        cache = ChartCache()

        result = await handle_get_dasha_timeline(
            chart_id="some-id",
            start_date="bad-date",
            end_date="2025-12-31",
            cache=cache,
        )

        assert "error" in result


# ------------------------------------------------------------------
# handle_get_transit_stress tests
# ------------------------------------------------------------------

class TestHandleGetTransitStress:
    @pytest.mark.asyncio
    async def test_unknown_chart_id_returns_error(self) -> None:
        cache = ChartCache()
        wrapper = MagicMock()

        result = await handle_get_transit_stress(
            chart_id="00000000-0000-0000-0000-000000000000",
            start_date="2025-06-01",
            end_date="2025-06-07",
            cache=cache,
            wrapper=wrapper,
        )

        assert "error" in result

    @pytest.mark.asyncio
    async def test_returns_transit_hits_list(self) -> None:
        natal = _make_natal_chart("test-chart-002", "Bob")
        cache = _make_populated_cache(natal)
        wrapper = MagicMock()

        planets_today = list(natal.planets.values())
        wrapper.compute_planet_positions.return_value = planets_today
        wrapper.date_to_jd.return_value = 2451545.0

        result = await handle_get_transit_stress(
            chart_id=natal.chart_id,
            start_date="2025-06-01",
            end_date="2025-06-02",
            cache=cache,
            wrapper=wrapper,
        )

        assert "transit_hits" in result
        assert isinstance(result["transit_hits"], list)


# ------------------------------------------------------------------
# handle_get_synastry_report tests
# ------------------------------------------------------------------

class TestHandleGetSynastryReport:
    @pytest.mark.asyncio
    async def test_missing_chart_id_returns_error(self) -> None:
        cache = ChartCache()

        result = await handle_get_synastry_report(
            chart_id_1="00000000-0000-0000-0000-000000000001",
            chart_id_2="00000000-0000-0000-0000-000000000002",
            cache=cache,
        )

        assert "error" in result

    @pytest.mark.asyncio
    async def test_calls_synastry_analyzer_and_returns_report(self) -> None:
        natal1 = _make_natal_chart("chart-001", "Alice")
        natal2 = _make_natal_chart("chart-002", "Bob")
        cache = _make_populated_cache(natal1, natal2)

        result = await handle_get_synastry_report(
            chart_id_1=natal1.chart_id,
            chart_id_2=natal2.chart_id,
            cache=cache,
        )

        assert "synastry_tensions" in result
        assert "overall_synastry_tension" in result
        assert "dominant_theme" in result
        assert isinstance(result["synastry_tensions"], list)

    @pytest.mark.asyncio
    async def test_second_chart_missing_returns_error(self) -> None:
        natal1 = _make_natal_chart("chart-001", "Alice")
        cache = _make_populated_cache(natal1)

        result = await handle_get_synastry_report(
            chart_id_1=natal1.chart_id,
            chart_id_2="00000000-0000-0000-0000-000000000099",
            cache=cache,
        )

        assert "error" in result


# ------------------------------------------------------------------
# handle_score_conflict_probability tests
# ------------------------------------------------------------------

class TestHandleScoreConflictProbability:
    @pytest.mark.asyncio
    async def test_returns_conflict_windows_key(self) -> None:
        natal1 = _make_natal_chart("chart-A", "Alice")
        natal2 = _make_natal_chart("chart-B", "Bob")
        cache = _make_populated_cache(natal1, natal2)
        wrapper = MagicMock()
        wrapper.compute_planet_positions.return_value = list(natal1.planets.values())
        wrapper.date_to_jd.return_value = 2451545.0

        from scoring.weights_loader import load_weights
        weights = load_weights()

        result = await handle_score_conflict_probability(
            chart_id_1=natal1.chart_id,
            chart_id_2=natal2.chart_id,
            start_date="2025-06-01",
            end_date="2025-08-31",
            cache=cache,
            wrapper=wrapper,
            weights=weights,
        )

        assert "conflict_windows" in result
        assert "quiet_periods" in result
        assert "confidence" in result
        assert "couple" in result
        assert isinstance(result["conflict_windows"], list)
        assert isinstance(result["quiet_periods"], list)

    @pytest.mark.asyncio
    async def test_missing_chart_returns_error(self) -> None:
        cache = ChartCache()
        wrapper = MagicMock()

        from scoring.weights_loader import load_weights
        weights = load_weights()

        result = await handle_score_conflict_probability(
            chart_id_1="00000000-0000-0000-0000-000000000001",
            chart_id_2="00000000-0000-0000-0000-000000000002",
            start_date="2025-06-01",
            end_date="2025-08-31",
            cache=cache,
            wrapper=wrapper,
            weights=weights,
        )

        assert "error" in result

    @pytest.mark.asyncio
    async def test_no_birth_time_gives_reduced_confidence(self) -> None:
        natal1 = _make_natal_chart("chart-C", "Charlie", birth_time_provided=False)
        natal2 = _make_natal_chart("chart-D", "Diana", birth_time_provided=True)
        cache = _make_populated_cache(natal1, natal2)
        wrapper = MagicMock()
        wrapper.compute_planet_positions.return_value = list(natal1.planets.values())
        wrapper.date_to_jd.return_value = 2451545.0

        from scoring.weights_loader import load_weights
        weights = load_weights()

        result = await handle_score_conflict_probability(
            chart_id_1=natal1.chart_id,
            chart_id_2=natal2.chart_id,
            start_date="2025-06-01",
            end_date="2025-08-31",
            cache=cache,
            wrapper=wrapper,
            weights=weights,
        )

        assert result.get("confidence") == "reduced"
        assert result.get("birth_time_caveat") is not None

    @pytest.mark.asyncio
    async def test_conflict_scores_in_range(self) -> None:
        natal1 = _make_natal_chart("chart-E", "Eve")
        natal2 = _make_natal_chart("chart-F", "Frank")
        cache = _make_populated_cache(natal1, natal2)
        wrapper = MagicMock()
        wrapper.compute_planet_positions.return_value = list(natal1.planets.values())
        wrapper.date_to_jd.return_value = 2451545.0

        from scoring.weights_loader import load_weights
        weights = load_weights()

        result = await handle_score_conflict_probability(
            chart_id_1=natal1.chart_id,
            chart_id_2=natal2.chart_id,
            start_date="2025-06-01",
            end_date="2025-08-31",
            cache=cache,
            wrapper=wrapper,
            weights=weights,
        )

        for w in result.get("conflict_windows", []):
            assert 0 <= w["conflict_score"] <= 100, (
                f"conflict_score {w['conflict_score']} out of range"
            )


# ------------------------------------------------------------------
# ProfileStore tests
# ------------------------------------------------------------------

class TestProfileStore:
    def test_save_and_load(self, tmp_path) -> None:
        store = ProfileStore(path=tmp_path / "profiles.json")
        store.save("uday", {"name": "Uday", "dob": "1990-06-15", "birth_location": "Mumbai, India"})
        profile = store.load("uday")
        assert profile["name"] == "Uday"

    def test_load_missing_raises(self, tmp_path) -> None:
        from mcp_server.profile_store import ProfileNotFoundError
        store = ProfileStore(path=tmp_path / "profiles.json")
        with pytest.raises(ProfileNotFoundError):
            store.load("nobody")

    def test_key_is_normalised_lowercase(self, tmp_path) -> None:
        store = ProfileStore(path=tmp_path / "profiles.json")
        store.save("  Alice  ", {"name": "Alice"})
        assert store.load("alice")["name"] == "Alice"

    def test_list_profiles(self, tmp_path) -> None:
        store = ProfileStore(path=tmp_path / "profiles.json")
        store.save("alice", {"name": "Alice"})
        store.save("bob", {"name": "Bob"})
        assert sorted(store.list_profiles()) == ["alice", "bob"]

    def test_overwrite_existing(self, tmp_path) -> None:
        store = ProfileStore(path=tmp_path / "profiles.json")
        store.save("alice", {"name": "Alice", "dob": "1990-01-01"})
        store.save("alice", {"name": "Alice", "dob": "1991-02-02"})
        assert store.load("alice")["dob"] == "1991-02-02"

    def test_persists_to_disk(self, tmp_path) -> None:
        path = tmp_path / "profiles.json"
        store1 = ProfileStore(path=path)
        store1.save("carol", {"name": "Carol"})

        store2 = ProfileStore(path=path)
        assert store2.load("carol")["name"] == "Carol"


# ------------------------------------------------------------------
# handle_save_profile / handle_load_profile tests
# ------------------------------------------------------------------

class TestSaveAndLoadProfile:
    @pytest.mark.asyncio
    async def test_save_profile_returns_saved_true(self, tmp_path) -> None:
        store = ProfileStore(path=tmp_path / "profiles.json")
        result = await handle_save_profile(
            profile_name="uday",
            name="Uday M",
            dob="1990-06-15",
            birth_location="Mumbai, India",
            birth_time="14:30",
            store=store,
        )
        assert result["saved"] is True
        assert result["profile_name"] == "uday"
        assert result["birth_time"] == "14:30"

    @pytest.mark.asyncio
    async def test_save_profile_invalid_dob_returns_error(self, tmp_path) -> None:
        store = ProfileStore(path=tmp_path / "profiles.json")
        result = await handle_save_profile(
            profile_name="bad",
            name="Test",
            dob="not-a-date",
            birth_location="Mumbai",
            birth_time=None,
            store=store,
        )
        assert "error" in result

    @pytest.mark.asyncio
    async def test_save_profile_invalid_birth_time_returns_error(self, tmp_path) -> None:
        store = ProfileStore(path=tmp_path / "profiles.json")
        result = await handle_save_profile(
            profile_name="bad",
            name="Test",
            dob="1990-01-01",
            birth_location="Mumbai",
            birth_time="25:99",
            store=store,
        )
        assert "error" in result

    @pytest.mark.asyncio
    async def test_load_profile_missing_returns_error_and_available(self, tmp_path) -> None:
        store = ProfileStore(path=tmp_path / "profiles.json")
        result = await handle_load_profile(
            profile_name="nobody",
            store=store,
            cache=ChartCache(),
            geocoder=MagicMock(),
            wrapper=MagicMock(),
        )
        assert "error" in result
        assert "available_profiles" in result

    @pytest.mark.asyncio
    async def test_load_profile_computes_chart_and_adds_profile_name(self, tmp_path) -> None:
        store = ProfileStore(path=tmp_path / "profiles.json")
        store.save("uday", {
            "name": "Uday M",
            "dob": "1990-06-15",
            "birth_location": "Mumbai, India",
            "birth_time": "14:30",
        })

        cache = ChartCache()
        geocoder = MagicMock()
        geocoder.geocode.return_value = (19.07, 72.87)
        wrapper = MagicMock()
        natal = _make_natal_chart("ignored", "Uday M")
        wrapper.compute_planet_positions.return_value = list(natal.planets.values())
        wrapper.compute_house_cusps.return_value = natal.houses
        wrapper.date_to_jd.return_value = 2451545.0

        result = await handle_load_profile(
            profile_name="uday",
            store=store,
            cache=cache,
            geocoder=geocoder,
            wrapper=wrapper,
        )

        assert "error" not in result
        assert result["profile_name"] == "uday"
        assert "chart_id" in result

    @pytest.mark.asyncio
    async def test_load_profile_geocoding_error_returns_error(self, tmp_path) -> None:
        from ephemeris.geocoder import GeocodingError
        store = ProfileStore(path=tmp_path / "profiles.json")
        store.save("uday", {
            "name": "Uday M",
            "dob": "1990-06-15",
            "birth_location": "Nowhere",
            "birth_time": None,
        })
        geocoder = MagicMock()
        geocoder.geocode.side_effect = GeocodingError("Not found")

        result = await handle_load_profile(
            profile_name="uday",
            store=store,
            cache=ChartCache(),
            geocoder=geocoder,
            wrapper=MagicMock(),
        )
        assert "error" in result


# ------------------------------------------------------------------
# handle_explain_window tests
# ------------------------------------------------------------------

class TestHandleExplainWindow:
    @pytest.mark.asyncio
    async def test_missing_chart_returns_error(self) -> None:
        cache = ChartCache()
        wrapper = MagicMock()

        result = await handle_explain_window(
            chart_id_1="00000000-0000-0000-0000-000000000001",
            chart_id_2="00000000-0000-0000-0000-000000000002",
            target_date="2025-09-15",
            cache=cache,
            wrapper=wrapper,
        )
        assert "error" in result

    @pytest.mark.asyncio
    async def test_invalid_date_returns_error(self) -> None:
        cache = ChartCache()
        wrapper = MagicMock()

        result = await handle_explain_window(
            chart_id_1="00000000-0000-0000-0000-000000000001",
            chart_id_2="00000000-0000-0000-0000-000000000002",
            target_date="not-a-date",
            cache=cache,
            wrapper=wrapper,
        )
        assert "error" in result

    @pytest.mark.asyncio
    async def test_returns_expected_keys(self) -> None:
        natal1 = _make_natal_chart("chart-explain-1", "Alice")
        natal2 = _make_natal_chart("chart-explain-2", "Bob")
        cache = _make_populated_cache(natal1, natal2)
        wrapper = MagicMock()
        wrapper.compute_planet_positions.return_value = list(natal1.planets.values())
        wrapper.date_to_jd.return_value = 2451545.0

        result = await handle_explain_window(
            chart_id_1=natal1.chart_id,
            chart_id_2=natal2.chart_id,
            target_date="2025-09-15",
            cache=cache,
            wrapper=wrapper,
        )

        assert "error" not in result
        assert result["target_date"] == "2025-09-15"
        assert "person_1" in result
        assert "person_2" in result
        assert "synastry_baseline" in result
        assert "score_breakdown" in result

        breakdown = result["score_breakdown"]
        assert "transit_score" in breakdown
        assert "dasha_score" in breakdown
        assert "synastry_score" in breakdown
        assert "kp_score" in breakdown
        assert "day_score" in breakdown

        assert 0 <= breakdown["day_score"] <= 100

    @pytest.mark.asyncio
    async def test_person_fields_contain_transit_hits_and_dasha(self) -> None:
        natal1 = _make_natal_chart("chart-explain-3", "Charlie")
        natal2 = _make_natal_chart("chart-explain-4", "Diana")
        cache = _make_populated_cache(natal1, natal2)
        wrapper = MagicMock()
        wrapper.compute_planet_positions.return_value = list(natal1.planets.values())
        wrapper.date_to_jd.return_value = 2451545.0

        result = await handle_explain_window(
            chart_id_1=natal1.chart_id,
            chart_id_2=natal2.chart_id,
            target_date="2025-06-01",
            cache=cache,
            wrapper=wrapper,
        )

        p1 = result["person_1"]
        assert "name" in p1
        assert "transit_hits" in p1
        assert isinstance(p1["transit_hits"], list)
        assert "active_dasha" in p1  # may be None if no dasha covers that date
