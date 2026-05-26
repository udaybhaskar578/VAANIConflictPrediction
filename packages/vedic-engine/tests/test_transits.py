"""
Tests for TransitAnalyzer.

The mock NatalChart is built for a person with:
  - Moon in Scorpio (longitude 220°)
  - Venus in Taurus (longitude 40°)
  - No birth time (so Ascendant-dependent signals are skipped)

Most tests exercise the pure geometry helpers directly (no ephemeris calls).
The get_transit_hits integration test builds a minimal chart and runs over a
3-day window using synthetic transit data injected via a stub wrapper.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Optional
from unittest.mock import MagicMock

import pytest

from ephemeris.models import AyanamsaMode, HouseCusp, PlanetPosition, SIGNS
from vedic_engine.parashari.models import NatalChart, TransitHit
from vedic_engine.parashari.transits import TransitAnalyzer


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

def _make_planet(name: str, longitude: float) -> PlanetPosition:
    sign_idx = int(longitude % 360 // 30)
    sign = SIGNS[sign_idx]
    deg = longitude % 30
    from ephemeris.models import longitude_to_nakshatra
    nak, pada = longitude_to_nakshatra(longitude)
    return PlanetPosition(
        planet=name,
        longitude=longitude,
        sign=sign,
        degree_in_sign=deg,
        nakshatra=nak,
        nakshatra_pada=pada,
        retrograde=False,
        speed=1.0,
    )


def _make_natal_chart(birth_time_provided: bool = False) -> NatalChart:
    """
    Minimal chart:
      Moon at 220° = Scorpio (7th sign)
      Venus at 40°  = Taurus (2nd sign)
      Sun at 10°    = Aries (1st sign)
    Ascendant = Aries if birth_time_provided.
    """
    moon = _make_planet("Moon", 220.0)
    venus = _make_planet("Venus", 40.0)
    sun = _make_planet("Sun", 10.0)
    mars = _make_planet("Mars", 90.0)       # Cancer
    saturn = _make_planet("Saturn", 300.0)  # Capricorn
    mercury = _make_planet("Mercury", 50.0)
    jupiter = _make_planet("Jupiter", 150.0)
    rahu = _make_planet("Rahu", 60.0)
    ketu = _make_planet("Ketu", 240.0)

    planets = {
        "Moon": moon,
        "Venus": venus,
        "Sun": sun,
        "Mars": mars,
        "Saturn": saturn,
        "Mercury": mercury,
        "Jupiter": jupiter,
        "Rahu": rahu,
        "Ketu": ketu,
    }

    ascendant_sign: Optional[str] = "Aries" if birth_time_provided else None

    # Whole-sign houses from Aries ascendant (or Moon sign if no birth time)
    anchor = ascendant_sign if ascendant_sign else "Scorpio"
    anchor_idx = SIGNS.index(anchor)
    sign_to_house = {SIGNS[(anchor_idx + i) % 12]: i + 1 for i in range(12)}
    house_to_sign = {v: k for k, v in sign_to_house.items()}
    planet_to_house = {p: sign_to_house[pos.sign] for p, pos in planets.items()}
    house_lord = {
        1: "Mars", 2: "Venus", 3: "Mercury", 4: "Moon",
        5: "Sun", 6: "Mercury", 7: "Venus", 8: "Mars",
        9: "Jupiter", 10: "Saturn", 11: "Saturn", 12: "Jupiter",
    }

    houses: list[HouseCusp] = []
    for i in range(12):
        lon = ((anchor_idx + i) * 30) % 360
        sign = SIGNS[(anchor_idx + i) % 12]
        houses.append(HouseCusp(house=i + 1, longitude=lon, sign=sign, degree_in_sign=0.0))

    return NatalChart(
        chart_id="test-chart-001",
        name="Test Person",
        dob=date(1990, 6, 15),
        birth_time_provided=birth_time_provided,
        latitude=18.96,
        longitude=72.82,
        planets=planets,
        houses=houses,
        ascendant_sign=ascendant_sign,
        moon_sign="Scorpio",
        sun_sign="Aries",
        sign_to_house=sign_to_house,
        planet_to_house=planet_to_house,
        house_to_sign=house_to_sign,
        house_lord=house_lord,
    )


@pytest.fixture(scope="module")
def chart_no_birth_time() -> NatalChart:
    return _make_natal_chart(birth_time_provided=False)


@pytest.fixture(scope="module")
def chart_with_birth_time() -> NatalChart:
    return _make_natal_chart(birth_time_provided=True)


@pytest.fixture(scope="module")
def analyzer() -> TransitAnalyzer:
    return TransitAnalyzer()


# ---------------------------------------------------------------------------
# _angular_distance
# ---------------------------------------------------------------------------

class TestAngularDistance:
    def test_same_longitude_is_zero(self, analyzer: TransitAnalyzer) -> None:
        assert analyzer._angular_distance(45.0, 45.0) == 0.0

    def test_opposite_longitudes_is_180(self, analyzer: TransitAnalyzer) -> None:
        assert analyzer._angular_distance(0.0, 180.0) == 180.0

    def test_reflex_arc_returns_short_arc(self, analyzer: TransitAnalyzer) -> None:
        # 270° separation should return 90° (shortest arc)
        assert analyzer._angular_distance(0.0, 270.0) == 90.0

    def test_negative_modulo_handled(self, analyzer: TransitAnalyzer) -> None:
        # 350° to 10° = 20° arc
        assert pytest.approx(analyzer._angular_distance(350.0, 10.0), abs=1e-9) == 20.0

    def test_commutative(self, analyzer: TransitAnalyzer) -> None:
        assert analyzer._angular_distance(30.0, 200.0) == analyzer._angular_distance(200.0, 30.0)

    def test_result_always_between_0_and_180(self, analyzer: TransitAnalyzer) -> None:
        for lon1 in range(0, 360, 37):
            for lon2 in range(0, 360, 53):
                d = analyzer._angular_distance(float(lon1), float(lon2))
                assert 0.0 <= d <= 180.0


# ---------------------------------------------------------------------------
# _sign_from_house
# ---------------------------------------------------------------------------

class TestSignFromHouse:
    def test_7th_from_aries_is_libra(self, analyzer: TransitAnalyzer) -> None:
        assert analyzer._sign_from_house("Aries", 7) == "Libra"

    def test_1st_from_any_sign_is_itself(self, analyzer: TransitAnalyzer) -> None:
        for sign in SIGNS:
            assert analyzer._sign_from_house(sign, 1) == sign

    def test_12th_from_aries_is_pisces(self, analyzer: TransitAnalyzer) -> None:
        assert analyzer._sign_from_house("Aries", 12) == "Pisces"

    def test_13th_wraps_to_1st(self, analyzer: TransitAnalyzer) -> None:
        # 1-based formula: 13th from Aries = (0+13-1)%12 = 0 = Aries (completes one full cycle)
        assert analyzer._sign_from_house("Aries", 13) == "Aries"

    def test_7th_from_libra_is_aries(self, analyzer: TransitAnalyzer) -> None:
        assert analyzer._sign_from_house("Libra", 7) == "Aries"

    def test_4th_from_cancer_is_libra(self, analyzer: TransitAnalyzer) -> None:
        assert analyzer._sign_from_house("Cancer", 4) == "Libra"


# ---------------------------------------------------------------------------
# _planet_in_house
# ---------------------------------------------------------------------------

class TestPlanetInHouse:
    def test_moon_sign_is_house_1_when_no_birth_time(
        self, analyzer: TransitAnalyzer, chart_no_birth_time: NatalChart
    ) -> None:
        # Moon is in Scorpio (220°). Without birth time, house 1 = Scorpio.
        result = analyzer._planet_in_house(220.0, chart_no_birth_time)
        assert result == 1

    def test_7th_from_moon_sign_scorpio_is_taurus(
        self, analyzer: TransitAnalyzer, chart_no_birth_time: NatalChart
    ) -> None:
        # Taurus is 40° longitude, 7th house from Scorpio
        result = analyzer._planet_in_house(40.0, chart_no_birth_time)
        assert result == 7

    def test_house_in_range_1_to_12(
        self, analyzer: TransitAnalyzer, chart_no_birth_time: NatalChart
    ) -> None:
        for lon in range(0, 360, 30):
            h = analyzer._planet_in_house(float(lon), chart_no_birth_time)
            assert 1 <= h <= 12

    def test_ascendant_based_house_when_birth_time_provided(
        self, analyzer: TransitAnalyzer, chart_with_birth_time: NatalChart
    ) -> None:
        # Ascendant is Aries. Aries starts at 0°. House 1 = Aries.
        result = analyzer._planet_in_house(0.0, chart_with_birth_time)
        assert result == 1


# ---------------------------------------------------------------------------
# get_transit_hits — stub wrapper integration
# ---------------------------------------------------------------------------

def _make_stub_wrapper(daily_positions: list[PlanetPosition]) -> MagicMock:
    """Create a wrapper stub that always returns the same planet positions."""
    wrapper = MagicMock()
    wrapper.date_to_jd.return_value = 2451545.0
    wrapper.compute_planet_positions.return_value = daily_positions
    return wrapper


class TestGetTransitHits:
    def test_returns_list(
        self, analyzer: TransitAnalyzer, chart_no_birth_time: NatalChart
    ) -> None:
        # Transit Saturn at 221° — within 2° of natal Moon at 220° → should hit
        transit_planets = [
            _make_planet("Saturn", 221.0),
            _make_planet("Mars", 90.0),
            _make_planet("Rahu", 60.0),
            _make_planet("Ketu", 240.0),
            _make_planet("Sun", 10.0),
            _make_planet("Moon", 50.0),
            _make_planet("Venus", 150.0),
            _make_planet("Mercury", 80.0),
            _make_planet("Jupiter", 120.0),
        ]
        wrapper = _make_stub_wrapper(transit_planets)
        hits = analyzer.get_transit_hits(
            chart_no_birth_time, date(2025, 1, 1), date(2025, 1, 3), wrapper
        )
        assert isinstance(hits, list)

    def test_all_hits_are_transit_hit_instances(
        self, analyzer: TransitAnalyzer, chart_no_birth_time: NatalChart
    ) -> None:
        transit_planets = [
            _make_planet("Saturn", 221.0),
            _make_planet("Mars", 90.0),
            _make_planet("Rahu", 60.0),
            _make_planet("Ketu", 240.0),
            _make_planet("Sun", 10.0),
            _make_planet("Moon", 50.0),
            _make_planet("Venus", 150.0),
            _make_planet("Mercury", 80.0),
            _make_planet("Jupiter", 120.0),
        ]
        wrapper = _make_stub_wrapper(transit_planets)
        hits = analyzer.get_transit_hits(
            chart_no_birth_time, date(2025, 1, 1), date(2025, 1, 1), wrapper
        )
        for hit in hits:
            assert isinstance(hit, TransitHit)

    def test_stress_scores_are_non_negative(
        self, analyzer: TransitAnalyzer, chart_no_birth_time: NatalChart
    ) -> None:
        transit_planets = [
            _make_planet("Saturn", 221.0),
            _make_planet("Mars", 223.0),   # also close to Moon at 220°
            _make_planet("Rahu", 60.0),
            _make_planet("Ketu", 240.0),
            _make_planet("Sun", 10.0),
            _make_planet("Moon", 50.0),
            _make_planet("Venus", 150.0),
            _make_planet("Mercury", 80.0),
            _make_planet("Jupiter", 120.0),
        ]
        wrapper = _make_stub_wrapper(transit_planets)
        hits = analyzer.get_transit_hits(
            chart_no_birth_time, date(2025, 1, 1), date(2025, 1, 1), wrapper
        )
        for hit in hits:
            assert hit.stress_score >= 0, f"Negative stress_score: {hit.stress_score}"

    def test_aspect_type_is_valid(
        self, analyzer: TransitAnalyzer, chart_no_birth_time: NatalChart
    ) -> None:
        valid_aspect_types = {"conjunction", "sign_transit", "house_transit", "special"}
        transit_planets = [
            _make_planet("Saturn", 221.0),
            _make_planet("Mars", 90.0),
            _make_planet("Rahu", 60.0),
            _make_planet("Ketu", 240.0),
            _make_planet("Sun", 10.0),
            _make_planet("Moon", 50.0),
            _make_planet("Venus", 150.0),
            _make_planet("Mercury", 80.0),
            _make_planet("Jupiter", 120.0),
        ]
        wrapper = _make_stub_wrapper(transit_planets)
        hits = analyzer.get_transit_hits(
            chart_no_birth_time, date(2025, 1, 1), date(2025, 1, 3), wrapper
        )
        for hit in hits:
            assert hit.aspect_type in valid_aspect_types, (
                f"Unexpected aspect_type '{hit.aspect_type}'"
            )

    def test_saturn_conjunct_moon_fires(
        self, analyzer: TransitAnalyzer, chart_no_birth_time: NatalChart
    ) -> None:
        """Saturn at 221° is within 2° of natal Moon at 220° — must produce a hit."""
        transit_planets = [
            _make_planet("Saturn", 221.0),
            _make_planet("Mars", 90.0),
            _make_planet("Rahu", 60.0),
            _make_planet("Ketu", 240.0),
            _make_planet("Sun", 10.0),
            _make_planet("Moon", 50.0),
            _make_planet("Venus", 150.0),
            _make_planet("Mercury", 80.0),
            _make_planet("Jupiter", 120.0),
        ]
        wrapper = _make_stub_wrapper(transit_planets)
        hits = analyzer.get_transit_hits(
            chart_no_birth_time, date(2025, 1, 1), date(2025, 1, 1), wrapper
        )
        moon_hits = [h for h in hits if h.transiting_planet == "Saturn" and h.natal_point == "Moon"]
        assert any(h.aspect_type == "conjunction" for h in moon_hits), (
            "Expected a Saturn-Moon conjunction hit"
        )

    def test_no_hits_when_malefics_far_from_sensitive_points(
        self, analyzer: TransitAnalyzer, chart_no_birth_time: NatalChart
    ) -> None:
        """All malefics placed far from natal Moon (220°) and Venus (40°)."""
        transit_planets = [
            _make_planet("Saturn", 100.0),   # Gemini — far from Scorpio Moon
            _make_planet("Mars", 130.0),     # Leo — far from both
            _make_planet("Rahu", 160.0),     # Virgo — far
            _make_planet("Ketu", 340.0),     # Pisces — far
            _make_planet("Sun", 100.0),      # Gemini — far
            _make_planet("Moon", 50.0),
            _make_planet("Venus", 150.0),
            _make_planet("Mercury", 80.0),
            _make_planet("Jupiter", 120.0),
        ]
        wrapper = _make_stub_wrapper(transit_planets)
        hits = analyzer.get_transit_hits(
            chart_no_birth_time, date(2025, 6, 1), date(2025, 6, 1), wrapper
        )
        # Conjunction hits should be empty (no planet within 2° of Moon@220° or Venus@40°)
        conj_hits = [h for h in hits if h.aspect_type == "conjunction"]
        assert len(conj_hits) == 0, f"Unexpected conjunction hits: {conj_hits}"

    def test_birth_time_signals_skipped_when_not_provided(
        self, analyzer: TransitAnalyzer, chart_no_birth_time: NatalChart
    ) -> None:
        """7th-house transits must not appear when birth_time_provided=False."""
        transit_planets = [
            _make_planet("Saturn", 40.0),   # Taurus — 7th from Scorpio Moon
            _make_planet("Mars", 40.0),
            _make_planet("Rahu", 40.0),
            _make_planet("Ketu", 220.0),
            _make_planet("Sun", 40.0),
            _make_planet("Moon", 50.0),
            _make_planet("Venus", 150.0),
            _make_planet("Mercury", 80.0),
            _make_planet("Jupiter", 120.0),
        ]
        wrapper = _make_stub_wrapper(transit_planets)
        hits = analyzer.get_transit_hits(
            chart_no_birth_time, date(2025, 1, 1), date(2025, 1, 1), wrapper
        )
        house_transit_hits = [h for h in hits if h.aspect_type == "house_transit"]
        assert len(house_transit_hits) == 0, (
            "house_transit hits should not appear when birth_time_provided=False"
        )

    def test_transit_hits_have_dates_in_range(
        self, analyzer: TransitAnalyzer, chart_no_birth_time: NatalChart
    ) -> None:
        start = date(2025, 3, 1)
        end = date(2025, 3, 5)
        transit_planets = [
            _make_planet("Saturn", 221.0),
            _make_planet("Mars", 90.0),
            _make_planet("Rahu", 60.0),
            _make_planet("Ketu", 240.0),
            _make_planet("Sun", 10.0),
            _make_planet("Moon", 50.0),
            _make_planet("Venus", 150.0),
            _make_planet("Mercury", 80.0),
            _make_planet("Jupiter", 120.0),
        ]
        wrapper = _make_stub_wrapper(transit_planets)
        hits = analyzer.get_transit_hits(chart_no_birth_time, start, end, wrapper)
        for hit in hits:
            assert start <= hit.date <= end, (
                f"Hit date {hit.date} outside window [{start}, {end}]"
            )

    def test_wrapper_called_once_per_day(
        self, analyzer: TransitAnalyzer, chart_no_birth_time: NatalChart
    ) -> None:
        transit_planets = [
            _make_planet("Saturn", 90.0),
            _make_planet("Mars", 90.0),
            _make_planet("Rahu", 60.0),
            _make_planet("Ketu", 240.0),
            _make_planet("Sun", 10.0),
            _make_planet("Moon", 50.0),
            _make_planet("Venus", 150.0),
            _make_planet("Mercury", 80.0),
            _make_planet("Jupiter", 120.0),
        ]
        wrapper = _make_stub_wrapper(transit_planets)
        analyzer.get_transit_hits(
            chart_no_birth_time, date(2025, 1, 1), date(2025, 1, 5), wrapper
        )
        # 5 days → 5 calls
        assert wrapper.compute_planet_positions.call_count == 5

    def test_custom_weights_applied(
        self, chart_no_birth_time: NatalChart
    ) -> None:
        custom_weights = {"saturn_conjunct_natal_moon": 99.0}
        custom_analyzer = TransitAnalyzer(weights=custom_weights)
        transit_planets = [
            _make_planet("Saturn", 221.0),
            _make_planet("Mars", 90.0),
            _make_planet("Rahu", 60.0),
            _make_planet("Ketu", 240.0),
            _make_planet("Sun", 10.0),
            _make_planet("Moon", 50.0),
            _make_planet("Venus", 150.0),
            _make_planet("Mercury", 80.0),
            _make_planet("Jupiter", 120.0),
        ]
        wrapper = _make_stub_wrapper(transit_planets)
        hits = custom_analyzer.get_transit_hits(
            chart_no_birth_time, date(2025, 1, 1), date(2025, 1, 1), wrapper
        )
        sat_moon_conj = [
            h for h in hits
            if h.transiting_planet == "Saturn" and h.aspect_type == "conjunction"
            and h.natal_point == "Moon"
        ]
        assert len(sat_moon_conj) > 0
        assert sat_moon_conj[0].stress_score == 99.0
