from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import uuid

import pytest

from ephemeris.models import AyanamsaMode, HouseCusp, PlanetPosition
from ephemeris.swisseph_wrapper import SwissEphWrapper
from vedic_engine.kp.models import KPChart
from vedic_engine.kp.placidus import PlacidusCalculator

# Gandhi birth data: 1869-10-02 07:45 IST (UTC+5:30 → UTC 02:15)
# Porbandar: lat=21.6417, lon=69.6293
# JD for 1869-10-02 02:15 UT
_GANDHI_LAT = 21.6417
_GANDHI_LON = 69.6293
_GANDHI_JD = 2404418.59375  # 1869-10-02 02:15 UT


def _make_fake_cusps() -> list[HouseCusp]:
    """Return 12 synthetic Placidus-style cusps spaced 30° apart."""
    cusps = []
    for i in range(12):
        lon = (i * 30.0) % 360.0
        from ephemeris.models import longitude_to_sign_degree
        sign, deg = longitude_to_sign_degree(lon)
        cusps.append(HouseCusp(house=i + 1, longitude=lon, sign=sign, degree_in_sign=deg))
    return cusps


def _make_fake_planets() -> list[PlanetPosition]:
    planets_data = [
        ("Sun", 185.0), ("Moon", 220.0), ("Mars", 45.0), ("Mercury", 175.0),
        ("Jupiter", 300.0), ("Venus", 160.0), ("Saturn", 90.0),
        ("Rahu", 130.0), ("Ketu", 310.0),
    ]
    positions = []
    from ephemeris.models import longitude_to_sign_degree, longitude_to_nakshatra
    for name, lon in planets_data:
        sign, deg = longitude_to_sign_degree(lon)
        nak, pada = longitude_to_nakshatra(lon)
        positions.append(
            PlanetPosition(
                planet=name,
                longitude=lon,
                sign=sign,
                degree_in_sign=deg,
                nakshatra=nak,
                nakshatra_pada=pada,
                retrograde=False,
                speed=1.0,
            )
        )
    return positions


@pytest.fixture
def mock_wrapper() -> MagicMock:
    wrapper = MagicMock(spec=SwissEphWrapper)
    wrapper.compute_house_cusps.return_value = _make_fake_cusps()
    wrapper.compute_planet_positions.return_value = _make_fake_planets()
    return wrapper


@pytest.fixture
def natal_input() -> SimpleNamespace:
    return SimpleNamespace(chart_id=str(uuid.uuid4()), name="Mahatma Gandhi")


def test_compute_kp_chart_returns_kpchart(mock_wrapper, natal_input) -> None:
    calc = PlacidusCalculator()
    chart = calc.compute_kp_chart(
        natal_input, _GANDHI_JD, _GANDHI_LAT, _GANDHI_LON, mock_wrapper
    )
    assert isinstance(chart, KPChart)


def test_compute_kp_chart_has_12_cusps(mock_wrapper, natal_input) -> None:
    calc = PlacidusCalculator()
    chart = calc.compute_kp_chart(
        natal_input, _GANDHI_JD, _GANDHI_LAT, _GANDHI_LON, mock_wrapper
    )
    assert len(chart.house_cusps) == 12


def test_cusp_sublords_keys_1_through_12(mock_wrapper, natal_input) -> None:
    calc = PlacidusCalculator()
    chart = calc.compute_kp_chart(
        natal_input, _GANDHI_JD, _GANDHI_LAT, _GANDHI_LON, mock_wrapper
    )
    assert set(chart.cusp_sublords.keys()) == set(range(1, 13))


def test_cusp_sublords_are_valid_planets(mock_wrapper, natal_input) -> None:
    valid_planets = {
        "Ketu", "Venus", "Sun", "Moon", "Mars",
        "Rahu", "Jupiter", "Saturn", "Mercury",
    }
    calc = PlacidusCalculator()
    chart = calc.compute_kp_chart(
        natal_input, _GANDHI_JD, _GANDHI_LAT, _GANDHI_LON, mock_wrapper
    )
    for house, sublord in chart.cusp_sublords.items():
        assert sublord in valid_planets, (
            f"House {house} sublord '{sublord}' is not a valid planet"
        )


def test_chart_id_matches_input(mock_wrapper, natal_input) -> None:
    calc = PlacidusCalculator()
    chart = calc.compute_kp_chart(
        natal_input, _GANDHI_JD, _GANDHI_LAT, _GANDHI_LON, mock_wrapper
    )
    assert chart.chart_id == natal_input.chart_id


def test_name_matches_input(mock_wrapper, natal_input) -> None:
    calc = PlacidusCalculator()
    chart = calc.compute_kp_chart(
        natal_input, _GANDHI_JD, _GANDHI_LAT, _GANDHI_LON, mock_wrapper
    )
    assert chart.name == natal_input.name


def test_birth_time_provided_flag_true(mock_wrapper, natal_input) -> None:
    calc = PlacidusCalculator()
    chart = calc.compute_kp_chart(
        natal_input, _GANDHI_JD, _GANDHI_LAT, _GANDHI_LON, mock_wrapper,
        birth_time_provided=True,
    )
    assert chart.birth_time_provided is True


def test_birth_time_provided_flag_false(mock_wrapper, natal_input) -> None:
    calc = PlacidusCalculator()
    chart = calc.compute_kp_chart(
        natal_input, _GANDHI_JD, _GANDHI_LAT, _GANDHI_LON, mock_wrapper,
        birth_time_provided=False,
    )
    assert chart.birth_time_provided is False


def test_planets_dict_contains_expected_planets(mock_wrapper, natal_input) -> None:
    expected = {"Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Rahu", "Ketu"}
    calc = PlacidusCalculator()
    chart = calc.compute_kp_chart(
        natal_input, _GANDHI_JD, _GANDHI_LAT, _GANDHI_LON, mock_wrapper
    )
    assert set(chart.planets.keys()) == expected


def test_wrapper_called_with_placidus_system(mock_wrapper, natal_input) -> None:
    calc = PlacidusCalculator()
    calc.compute_kp_chart(
        natal_input, _GANDHI_JD, _GANDHI_LAT, _GANDHI_LON, mock_wrapper
    )
    mock_wrapper.compute_house_cusps.assert_called_once_with(
        _GANDHI_JD, _GANDHI_LAT, _GANDHI_LON, AyanamsaMode.KP, system="P"
    )


def test_wrapper_called_with_kp_ayanamsa_for_planets(mock_wrapper, natal_input) -> None:
    calc = PlacidusCalculator()
    calc.compute_kp_chart(
        natal_input, _GANDHI_JD, _GANDHI_LAT, _GANDHI_LON, mock_wrapper
    )
    mock_wrapper.compute_planet_positions.assert_called_once_with(
        _GANDHI_JD, AyanamsaMode.KP
    )
