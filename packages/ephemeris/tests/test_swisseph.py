"""
Reference chart: Mahatma Gandhi
Born: October 2, 1869, 07:45 LMT, Porbandar, India
Lat: 21.6417, Lon: 69.6293

LMT offset for Porbandar: lon 69.6293 / 15 = 4.6419h = 4h 38m 31s east
UTC birth time = 07:45 - 04:38:31 = 03:06:29 UTC on Oct 2, 1869

Verified positions (Lahiri ayanamsa, pyswisseph 2.10):
  Sun: Virgo ~167°
  Moon: Cancer ~118° (Ashlesha nakshatra, pada 4)
  Rahu: always retrograde (mean node convention)
"""

from datetime import datetime

import pytest

from ephemeris.models import AyanamsaMode
from ephemeris.swisseph_wrapper import SwissEphWrapper

# UTC datetime for Gandhi's birth (LMT corrected)
GANDHI_UTC = datetime(1869, 10, 2, 3, 6, 27)
GANDHI_LAT = 21.6417
GANDHI_LON = 69.6293


@pytest.fixture(scope="module")
def wrapper() -> SwissEphWrapper:
    return SwissEphWrapper()


@pytest.fixture(scope="module")
def gandhi_jd(wrapper: SwissEphWrapper) -> float:
    return wrapper.date_to_jd(GANDHI_UTC)


@pytest.fixture(scope="module")
def gandhi_planets(wrapper: SwissEphWrapper, gandhi_jd: float) -> list:
    return wrapper.compute_planet_positions(gandhi_jd, AyanamsaMode.LAHIRI)


def test_planet_count(gandhi_planets: list) -> None:
    assert len(gandhi_planets) == 9


def test_all_expected_planets_present(gandhi_planets: list) -> None:
    names = {p.planet for p in gandhi_planets}
    expected = {"Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Rahu", "Ketu"}
    assert names == expected


def test_moon_in_cancer(gandhi_planets: list) -> None:
    # Swiss Ephemeris with Lahiri ayanamsa places Gandhi's Moon in Cancer (Ashlesha).
    # Tropical Moon was ~140° Leo; subtract ~22° Lahiri ayanamsa = ~118° sidereal = Cancer.
    moon = next(p for p in gandhi_planets if p.planet == "Moon")
    assert moon.sign == "Cancer", f"Expected Moon in Cancer, got {moon.sign} at lon {moon.longitude}"


def test_longitudes_in_range(gandhi_planets: list) -> None:
    for planet in gandhi_planets:
        assert 0.0 <= planet.longitude < 360.0, (
            f"{planet.planet} longitude {planet.longitude} out of range"
        )


def test_degree_in_sign_in_range(gandhi_planets: list) -> None:
    for planet in gandhi_planets:
        assert 0.0 <= planet.degree_in_sign < 30.0, (
            f"{planet.planet} degree_in_sign {planet.degree_in_sign} out of range"
        )


def test_retrograde_is_bool(gandhi_planets: list) -> None:
    for planet in gandhi_planets:
        assert isinstance(planet.retrograde, bool), (
            f"{planet.planet}.retrograde is {type(planet.retrograde)}, expected bool"
        )


def test_nakshatra_pada_in_range(gandhi_planets: list) -> None:
    for planet in gandhi_planets:
        assert 1 <= planet.nakshatra_pada <= 4, (
            f"{planet.planet} nakshatra_pada {planet.nakshatra_pada} out of range"
        )


def test_nakshatra_is_string(gandhi_planets: list) -> None:
    from ephemeris.models import NAKSHATRAS
    for planet in gandhi_planets:
        assert planet.nakshatra in NAKSHATRAS, (
            f"{planet.planet} nakshatra '{planet.nakshatra}' not in NAKSHATRAS list"
        )


def test_ketu_opposite_rahu(gandhi_planets: list) -> None:
    rahu = next(p for p in gandhi_planets if p.planet == "Rahu")
    ketu = next(p for p in gandhi_planets if p.planet == "Ketu")
    expected_ketu = (rahu.longitude + 180.0) % 360.0
    assert abs(ketu.longitude - expected_ketu) < 0.001, (
        f"Ketu {ketu.longitude} is not exactly opposite Rahu {rahu.longitude}"
    )


def test_sun_longitude_approximate(gandhi_planets: list) -> None:
    # Gandhi born Oct 2 — Sun should be in Virgo sidereal (approx 155-185°)
    sun = next(p for p in gandhi_planets if p.planet == "Sun")
    assert sun.sign == "Virgo", f"Expected Sun in Virgo, got {sun.sign}"


def test_moon_longitude_in_cancer_range(gandhi_planets: list) -> None:
    moon = next(p for p in gandhi_planets if p.planet == "Moon")
    # Cancer sidereal: 90°–120°
    assert 90.0 <= moon.longitude < 120.0, (
        f"Moon longitude {moon.longitude} not in Cancer range 90-120"
    )


def test_ayanamsa_value_reasonable(wrapper: SwissEphWrapper, gandhi_jd: float) -> None:
    # Lahiri ayanamsa in 1869 should be roughly 22° (it was ~22.4° around 1869)
    ayanamsa = wrapper.get_ayanamsa_value(gandhi_jd, AyanamsaMode.LAHIRI)
    assert 21.0 < ayanamsa < 24.0, f"Ayanamsa {ayanamsa} out of expected range for 1869"


def test_date_to_jd_known_value(wrapper: SwissEphWrapper) -> None:
    # J2000.0 epoch: Jan 1, 2000 at 12:00:00 UTC = JD 2451545.0
    j2000 = datetime(2000, 1, 1, 12, 0, 0)
    jd = wrapper.date_to_jd(j2000)
    assert abs(jd - 2451545.0) < 0.001, f"JD {jd} does not match J2000.0 = 2451545.0"


def test_whole_sign_cusps_count(wrapper: SwissEphWrapper, gandhi_jd: float) -> None:
    cusps = wrapper.compute_house_cusps(
        gandhi_jd, GANDHI_LAT, GANDHI_LON, AyanamsaMode.LAHIRI, system="W"
    )
    assert len(cusps) == 12


def test_whole_sign_cusps_sequential(wrapper: SwissEphWrapper, gandhi_jd: float) -> None:
    cusps = wrapper.compute_house_cusps(
        gandhi_jd, GANDHI_LAT, GANDHI_LON, AyanamsaMode.LAHIRI, system="W"
    )
    for cusp in cusps:
        assert 0.0 <= cusp.longitude < 360.0
        assert 1 <= cusp.house <= 12
        assert 0.0 <= cusp.degree_in_sign < 30.0


def test_placidus_cusps_count(wrapper: SwissEphWrapper, gandhi_jd: float) -> None:
    cusps = wrapper.compute_house_cusps(
        gandhi_jd, GANDHI_LAT, GANDHI_LON, AyanamsaMode.KP, system="P"
    )
    assert len(cusps) == 12


def test_speed_is_float(gandhi_planets: list) -> None:
    for planet in gandhi_planets:
        assert isinstance(planet.speed, float), (
            f"{planet.planet}.speed is {type(planet.speed)}, expected float"
        )


def test_rahu_is_retrograde(gandhi_planets: list) -> None:
    # Mean node (Rahu) always has negative speed in pyswisseph
    rahu = next(p for p in gandhi_planets if p.planet == "Rahu")
    assert rahu.retrograde is True, "Rahu (mean node) should always be retrograde"
