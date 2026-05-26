"""
Reference chart: Mahatma Gandhi
Born: October 2, 1869, 07:45 LMT, Porbandar, India
Moon longitude (Lahiri sidereal): ~118° = Cancer, Ashlesha nakshatra
Ashlesha nakshatra lord = Mercury → starting dasha lord is Mercury
"""

from datetime import date, timedelta

import pytest

from ephemeris.models import AyanamsaMode, PlanetPosition
from ephemeris.swisseph_wrapper import SwissEphWrapper

from vedic_engine.parashari.dasha import (
    DASHA_SEQUENCE,
    DASHA_YEARS,
    VimshottariDasha,
    get_dasha_start,
    get_dasha_periods,
)
from vedic_engine.parashari.models import DashaPeriod

GANDHI_DOB = date(1869, 10, 2)

# Gandhi's Moon at ~118° sidereal (Cancer/Ashlesha) from ephemeris tests
GANDHI_MOON = PlanetPosition(
    planet="Moon",
    longitude=118.0,
    sign="Cancer",
    degree_in_sign=28.0,
    nakshatra="Ashlesha",
    nakshatra_pada=4,
    retrograde=False,
    speed=13.5,
)


@pytest.fixture(scope="module")
def calculator() -> VimshottariDasha:
    return VimshottariDasha()


@pytest.fixture(scope="module")
def gandhi_moon_live() -> PlanetPosition:
    wrapper = SwissEphWrapper()
    from datetime import datetime
    jd = wrapper.date_to_jd(datetime(1869, 10, 2, 3, 6, 27))
    planets = wrapper.compute_planet_positions(jd, AyanamsaMode.LAHIRI)
    return next(p for p in planets if p.planet == "Moon")


def test_dasha_start_lord_for_ashlesha(calculator: VimshottariDasha) -> None:
    lord, _, _ = calculator.get_dasha_start(GANDHI_MOON, GANDHI_DOB)
    assert lord == "Mercury", f"Expected Mercury for Ashlesha Moon, got {lord}"


def test_dasha_start_lord_live_chart(
    calculator: VimshottariDasha, gandhi_moon_live: PlanetPosition
) -> None:
    lord, _, _ = calculator.get_dasha_start(gandhi_moon_live, GANDHI_DOB)
    assert lord == "Mercury"


def test_balance_fraction_is_between_0_and_1(calculator: VimshottariDasha) -> None:
    _, _, balance = calculator.get_dasha_start(GANDHI_MOON, GANDHI_DOB)
    assert 0.0 <= balance <= 1.0, f"Balance fraction {balance} out of [0, 1]"


def test_dasha_start_date_before_dob(calculator: VimshottariDasha) -> None:
    # The birth dasha always started before or on the birth date
    _, dasha_start, _ = calculator.get_dasha_start(GANDHI_MOON, GANDHI_DOB)
    assert dasha_start <= GANDHI_DOB


def test_periods_nonempty_for_one_year_window(calculator: VimshottariDasha) -> None:
    start = date(1870, 1, 1)
    end = date(1871, 1, 1)
    periods = calculator.get_dasha_periods(GANDHI_MOON, GANDHI_DOB, start, end)
    assert len(periods) > 0


def test_period_start_lte_end(calculator: VimshottariDasha) -> None:
    start = date(1870, 1, 1)
    end = date(1880, 1, 1)
    periods = calculator.get_dasha_periods(GANDHI_MOON, GANDHI_DOB, start, end)
    for p in periods:
        assert p.start <= p.end, f"Period start {p.start} > end {p.end}"


def test_all_periods_overlap_window(calculator: VimshottariDasha) -> None:
    start = date(1870, 1, 1)
    end = date(1880, 1, 1)
    periods = calculator.get_dasha_periods(GANDHI_MOON, GANDHI_DOB, start, end)
    for p in periods:
        assert p.end > start and p.start <= end, (
            f"Period [{p.start}, {p.end}] does not overlap window [{start}, {end}]"
        )


def test_antardasha_lords_cycle_all_nine_within_one_mahadasha(
    calculator: VimshottariDasha,
) -> None:
    # Gandhi's first full mahadasha after Mercury balance was Venus (20 years).
    # We know Mercury dasha started before birth; after Mercury ends the full
    # Venus mahadasha (20 years) runs. Use a wide window that comfortably spans
    # Venus mahadasha and ask for Venus antardasha lords — should be 9 unique ones.
    # Easier approach: get all periods over 120 years, find any mahadasha that has
    # exactly 9 antardasha entries (a complete cycle), and assert their lords are
    # the full DASHA_SEQUENCE set.
    start = GANDHI_DOB
    end = GANDHI_DOB + timedelta(days=int(121 * 365.25))
    periods = calculator.get_dasha_periods(GANDHI_MOON, GANDHI_DOB, start, end)

    # Find antardasha counts per dasha_lord using consecutive-run grouping
    current_lord: str | None = None
    current_antars: list[str] = []
    complete_groups: list[tuple[str, list[str]]] = []

    for p in sorted(periods, key=lambda x: x.start):
        if p.dasha_lord != current_lord:
            if current_lord is not None:
                complete_groups.append((current_lord, current_antars))
            current_lord = p.dasha_lord
            current_antars = [p.antardasha_lord]
        else:
            current_antars.append(p.antardasha_lord)
    if current_lord is not None:
        complete_groups.append((current_lord, current_antars))

    # At least one group should have all 9 antardashas (a fully-captured mahadasha)
    fully_captured = [
        (lord, antars)
        for lord, antars in complete_groups
        if len(antars) == len(DASHA_SEQUENCE)
    ]
    assert len(fully_captured) > 0, "No complete mahadasha (9 antardashas) found in 120-year window"
    for maha_lord, antars in fully_captured:
        assert set(antars) == set(DASHA_SEQUENCE), (
            f"Mahadasha {maha_lord}: antardasha lords {set(antars)} != expected {set(DASHA_SEQUENCE)}"
        )


def test_conflict_tendency_valid_values(calculator: VimshottariDasha) -> None:
    valid = {"high", "moderate", "low", "minimal"}
    start = date(1870, 1, 1)
    end = date(1900, 1, 1)
    periods = calculator.get_dasha_periods(GANDHI_MOON, GANDHI_DOB, start, end)
    for p in periods:
        assert p.conflict_tendency in valid, (
            f"Invalid conflict_tendency '{p.conflict_tendency}' for "
            f"{p.dasha_lord}-{p.antardasha_lord}"
        )


def test_total_dasha_cycle_covers_all_nine_lords() -> None:
    # Over a 120-year window starting from birth, all 9 mahadasha lords must appear
    start = GANDHI_DOB
    end = GANDHI_DOB + timedelta(days=int(120 * 365.25))
    periods = get_dasha_periods(GANDHI_MOON, GANDHI_DOB, start, end)
    maha_lords = {p.dasha_lord for p in periods}
    assert maha_lords == set(DASHA_SEQUENCE), (
        f"Missing mahadasha lords: {set(DASHA_SEQUENCE) - maha_lords}"
    )


def test_dasha_years_sum_to_120() -> None:
    assert sum(DASHA_YEARS.values()) == 120


def test_periods_are_dasha_period_instances(calculator: VimshottariDasha) -> None:
    start = date(1870, 1, 1)
    end = date(1872, 1, 1)
    periods = calculator.get_dasha_periods(GANDHI_MOON, GANDHI_DOB, start, end)
    for p in periods:
        assert isinstance(p, DashaPeriod)


def test_notes_field_is_nonempty_string(calculator: VimshottariDasha) -> None:
    start = date(1870, 1, 1)
    end = date(1872, 1, 1)
    periods = calculator.get_dasha_periods(GANDHI_MOON, GANDHI_DOB, start, end)
    for p in periods:
        assert isinstance(p.notes, str) and len(p.notes) > 0
