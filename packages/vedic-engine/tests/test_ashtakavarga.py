"""
Tests for AshtakavargaCalculator.

The mock NatalChart uses a simple fixed-position chart where all classical
planets are placed in known signs so contributor house offsets are deterministic.

Chart layout (whole-sign houses from Aries ascendant):
  Sun      → Aries  (0°)    house 1
  Moon     → Taurus (40°)   house 2
  Mars     → Gemini (70°)   house 3
  Mercury  → Cancer (100°)  house 4
  Jupiter  → Leo    (130°)  house 5
  Venus    → Virgo  (160°)  house 6
  Saturn   → Libra  (190°)  house 7
  Ascendant → Aries
"""

from __future__ import annotations

from datetime import date
from typing import Optional

import pytest

from ephemeris.models import HouseCusp, PlanetPosition, SIGNS
from ephemeris.models import longitude_to_nakshatra
from vedic_engine.parashari.models import NatalChart
from vedic_engine.parashari.ashtakavarga import (
    AshtakavargaCalculator,
    _CLASSICAL_PLANETS,
    _BAV_TABLES,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_planet(name: str, longitude: float) -> PlanetPosition:
    sign_idx = int(longitude % 360 // 30)
    sign = SIGNS[sign_idx]
    deg = longitude % 30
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


def _make_test_chart() -> NatalChart:
    planets = {
        "Sun":     _make_planet("Sun",     0.0),    # Aries
        "Moon":    _make_planet("Moon",    40.0),   # Taurus
        "Mars":    _make_planet("Mars",    70.0),   # Gemini
        "Mercury": _make_planet("Mercury", 100.0),  # Cancer
        "Jupiter": _make_planet("Jupiter", 130.0),  # Leo
        "Venus":   _make_planet("Venus",   160.0),  # Virgo
        "Saturn":  _make_planet("Saturn",  190.0),  # Libra
        "Rahu":    _make_planet("Rahu",    220.0),  # Scorpio
        "Ketu":    _make_planet("Ketu",    40.0),   # Taurus
    }

    ascendant_sign = "Aries"
    anchor_idx = 0  # Aries = index 0

    sign_to_house = {SIGNS[(anchor_idx + i) % 12]: i + 1 for i in range(12)}
    house_to_sign = {v: k for k, v in sign_to_house.items()}
    planet_to_house = {p: sign_to_house[pos.sign] for p, pos in planets.items()}

    # Standard sign lords for Aries ascendant houses
    house_lord = {
        1: "Mars", 2: "Venus", 3: "Mercury", 4: "Moon",
        5: "Sun", 6: "Mercury", 7: "Venus", 8: "Mars",
        9: "Jupiter", 10: "Saturn", 11: "Saturn", 12: "Jupiter",
    }

    houses: list[HouseCusp] = [
        HouseCusp(
            house=i + 1,
            longitude=float(i * 30),
            sign=SIGNS[i],
            degree_in_sign=0.0,
        )
        for i in range(12)
    ]

    return NatalChart(
        chart_id="test-bav-001",
        name="BAV Test Person",
        dob=date(1985, 1, 1),
        birth_time_provided=True,
        latitude=28.61,
        longitude=77.23,
        planets=planets,
        houses=houses,
        ascendant_sign=ascendant_sign,
        moon_sign="Taurus",
        sun_sign="Aries",
        sign_to_house=sign_to_house,
        planet_to_house=planet_to_house,
        house_to_sign=house_to_sign,
        house_lord=house_lord,
    )


@pytest.fixture(scope="module")
def chart() -> NatalChart:
    return _make_test_chart()


@pytest.fixture(scope="module")
def calc() -> AshtakavargaCalculator:
    return AshtakavargaCalculator()


# ---------------------------------------------------------------------------
# compute_bav tests
# ---------------------------------------------------------------------------

class TestComputeBAV:
    def test_returns_list_of_12(self, calc: AshtakavargaCalculator, chart: NatalChart) -> None:
        for planet in _CLASSICAL_PLANETS:
            bav = calc.compute_bav(chart, planet)
            assert len(bav) == 12, f"BAV for {planet} has {len(bav)} elements, expected 12"

    def test_each_bindu_between_0_and_8(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        for planet in _CLASSICAL_PLANETS:
            bav = calc.compute_bav(chart, planet)
            for i, b in enumerate(bav):
                assert 0 <= b <= 8, (
                    f"BAV for {planet} house {i+1} = {b} is outside [0, 8]"
                )

    def test_all_elements_are_integers(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        for planet in _CLASSICAL_PLANETS:
            bav = calc.compute_bav(chart, planet)
            for b in bav:
                assert isinstance(b, int), f"BAV element {b} is not an int"

    def test_sum_of_bav_house_is_at_most_8(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        """Max contributors per house is 8 (7 planets + Ascendant)."""
        for planet in _CLASSICAL_PLANETS:
            bav = calc.compute_bav(chart, planet)
            for i, b in enumerate(bav):
                assert b <= 8, f"{planet} house {i+1} has {b} bindus — max is 8"

    def test_bav_varies_across_houses(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        """BAV values are not all the same across 12 houses (verifies real computation)."""
        for planet in _CLASSICAL_PLANETS:
            bav = calc.compute_bav(chart, planet)
            assert len(set(bav)) > 1, (
                f"All 12 BAV houses for {planet} have the same value — likely a bug"
            )

    def test_raises_for_unknown_planet(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        with pytest.raises(ValueError):
            calc.compute_bav(chart, "Pluto")

    def test_sun_bav_deterministic(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        """Calling compute_bav twice with same inputs returns same result."""
        bav1 = calc.compute_bav(chart, "Sun")
        bav2 = calc.compute_bav(chart, "Sun")
        assert bav1 == bav2

    def test_bav_tables_cover_all_classical_planets(self) -> None:
        for planet in _CLASSICAL_PLANETS:
            assert planet in _BAV_TABLES, f"{planet} missing from _BAV_TABLES"

    def test_bav_total_sum_is_reasonable(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        """Total bindus in a BAV must be > 0 and ≤ 96 (12 houses × 8 max)."""
        for planet in _CLASSICAL_PLANETS:
            bav = calc.compute_bav(chart, planet)
            total = sum(bav)
            assert 0 < total <= 96, (
                f"{planet} BAV total {total} out of expected range (0, 96]"
            )


# ---------------------------------------------------------------------------
# compute_sav tests
# ---------------------------------------------------------------------------

class TestComputeSAV:
    def test_returns_list_of_12(self, calc: AshtakavargaCalculator, chart: NatalChart) -> None:
        sav = calc.compute_sav(chart)
        assert len(sav) == 12

    def test_each_sav_bindu_non_negative(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        sav = calc.compute_sav(chart)
        for i, s in enumerate(sav):
            assert s >= 0, f"SAV house {i+1} = {s} is negative"

    def test_sav_max_is_56(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        """SAV max per house = 7 planets × 8 contributors = 56."""
        sav = calc.compute_sav(chart)
        for i, s in enumerate(sav):
            assert s <= 56, f"SAV house {i+1} = {s} exceeds max of 56"

    def test_sav_equals_sum_of_all_bav(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        """SAV must equal the elementwise sum of all 7 individual BAVs."""
        expected = [0] * 12
        for planet in _CLASSICAL_PLANETS:
            bav = calc.compute_bav(chart, planet)
            for i in range(12):
                expected[i] += bav[i]
        sav = calc.compute_sav(chart)
        assert sav == expected

    def test_sav_all_elements_are_integers(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        sav = calc.compute_sav(chart)
        for s in sav:
            assert isinstance(s, int)

    def test_sav_total_is_337(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        """
        The sum of all SAV bindus across 12 houses is always 337 in classical
        Parashari Ashtakavarga (fixed total regardless of chart positions).
        This is the standard validation against the published tables.
        """
        sav = calc.compute_sav(chart)
        assert sum(sav) == 337, (
            f"SAV total {sum(sav)} != 337. "
            "This indicates a contributor table error — validate against BPHS."
        )


# ---------------------------------------------------------------------------
# get_bindus_for_transit tests
# ---------------------------------------------------------------------------

class TestGetBindusForTransit:
    def test_returns_tuple_of_two_ints(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        result = calc.get_bindus_for_transit(chart, "Saturn", 1)
        assert isinstance(result, tuple)
        assert len(result) == 2
        bav_b, sav_t = result
        assert isinstance(bav_b, int)
        assert isinstance(sav_t, int)

    def test_bav_bindus_between_0_and_8(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        for house in range(1, 13):
            bav_b, _ = calc.get_bindus_for_transit(chart, "Mars", house)
            assert 0 <= bav_b <= 8, f"BAV bindus {bav_b} for house {house} out of range"

    def test_sav_total_non_negative(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        for house in range(1, 13):
            _, sav_t = calc.get_bindus_for_transit(chart, "Jupiter", house)
            assert sav_t >= 0

    def test_sav_total_consistent_with_compute_sav(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        sav = calc.compute_sav(chart)
        for house in range(1, 13):
            _, sav_t = calc.get_bindus_for_transit(chart, "Sun", house)
            assert sav_t == sav[house - 1], (
                f"SAV total mismatch at house {house}: "
                f"get_bindus_for_transit={sav_t}, compute_sav={sav[house-1]}"
            )

    def test_bav_consistent_with_compute_bav(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        bav = calc.compute_bav(chart, "Venus")
        for house in range(1, 13):
            bav_b, _ = calc.get_bindus_for_transit(chart, "Venus", house)
            assert bav_b == bav[house - 1], (
                f"BAV bindu mismatch at house {house}: "
                f"get_bindus_for_transit={bav_b}, compute_bav={bav[house-1]}"
            )

    def test_rahu_bav_bindus_zero(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        """Rahu has no BAV table — bav_bindus must be 0."""
        bav_b, _ = calc.get_bindus_for_transit(chart, "Rahu", 5)
        assert bav_b == 0

    def test_ketu_bav_bindus_zero(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        bav_b, _ = calc.get_bindus_for_transit(chart, "Ketu", 7)
        assert bav_b == 0

    def test_invalid_house_raises(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        with pytest.raises(ValueError):
            calc.get_bindus_for_transit(chart, "Saturn", 0)
        with pytest.raises(ValueError):
            calc.get_bindus_for_transit(chart, "Saturn", 13)

    def test_all_classical_planets_all_houses(
        self, calc: AshtakavargaCalculator, chart: NatalChart
    ) -> None:
        """Smoke test: no exceptions for any planet × house combination."""
        for planet in _CLASSICAL_PLANETS:
            for house in range(1, 13):
                bav_b, sav_t = calc.get_bindus_for_transit(chart, planet, house)
                assert 0 <= bav_b <= 8
                assert sav_t >= 0
