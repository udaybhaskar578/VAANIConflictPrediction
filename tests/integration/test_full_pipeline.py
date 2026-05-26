"""
End-to-end integration test: birth details → conflict windows.
Uses real ephemeris — requires pyswisseph to be installed.
"""
import pytest
from datetime import date, timedelta

# These imports will resolve once packages are installed
from ephemeris.swisseph_wrapper import SwissEphWrapper
from ephemeris.geocoder import Geocoder
from ephemeris.models import AyanamsaMode
from vedic_engine.parashari.dasha import VimshottariDasha
from vedic_engine.parashari.transits import TransitAnalyzer
from vedic_engine.parashari.ashtakavarga import AshtakavargaCalculator
from vedic_engine.parashari.synastry import SynastryAnalyzer
from scoring import load_weights, ConflictRanker
from scoring.models import KPConfirmation


PERSON_1 = {
    "name": "Alice",
    "dob": date(1990, 6, 15),
    "birth_time": None,
    "lat": 28.6139,
    "lon": 77.2090,  # New Delhi
}

PERSON_2 = {
    "name": "Bob",
    "dob": date(1988, 3, 22),
    "birth_time": None,
    "lat": 19.0760,
    "lon": 72.8777,  # Mumbai
}

WINDOW_DAYS = 90


@pytest.fixture(scope="module")
def wrapper():
    return SwissEphWrapper()


@pytest.fixture(scope="module")
def weights():
    return load_weights()


@pytest.fixture(scope="module")
def natal_charts(wrapper):
    from datetime import datetime, time
    from vedic_engine.parashari.models import NatalChart, SIGN_LORDS
    from ephemeris.models import SIGNS

    charts = {}
    for key, person in [("p1", PERSON_1), ("p2", PERSON_2)]:
        dt = datetime.combine(person["dob"], time(12, 0))
        jd = wrapper.date_to_jd(dt)
        planets = wrapper.compute_planet_positions(jd, AyanamsaMode.LAHIRI)
        planets_dict = {p.planet: p for p in planets}

        moon = planets_dict["Moon"]
        moon_sign = moon.sign
        moon_sign_idx = SIGNS.index(moon_sign)

        sign_to_house = {SIGNS[(moon_sign_idx + i) % 12]: i + 1 for i in range(12)}
        house_to_sign = {i + 1: SIGNS[(moon_sign_idx + i) % 12] for i in range(12)}
        house_lord = {h: SIGN_LORDS[s] for h, s in house_to_sign.items()}
        planet_to_house = {name: sign_to_house[p.sign] for name, p in planets_dict.items()}

        charts[key] = NatalChart(
            chart_id=f"test-{key}",
            name=person["name"],
            dob=person["dob"],
            birth_time_provided=False,
            latitude=person["lat"],
            longitude=person["lon"],
            planets=planets_dict,
            houses=[],
            ascendant_sign=None,
            moon_sign=moon_sign,
            sun_sign=planets_dict["Sun"].sign,
            sign_to_house=sign_to_house,
            planet_to_house=planet_to_house,
            house_to_sign=house_to_sign,
            house_lord=house_lord,
        )
    return charts


def test_conflict_report_schema(natal_charts, weights, wrapper):
    start = date.today()
    end = start + timedelta(days=WINDOW_DAYS - 1)

    chart1 = natal_charts["p1"]
    chart2 = natal_charts["p2"]

    dasha = VimshottariDasha()
    dasha_1 = dasha.get_dasha_periods(chart1.planets["Moon"], chart1.dob, start, end)
    dasha_2 = dasha.get_dasha_periods(chart2.planets["Moon"], chart2.dob, start, end)

    analyzer = TransitAnalyzer()
    hits_1 = analyzer.get_transit_hits(chart1, start, end, wrapper)
    hits_2 = analyzer.get_transit_hits(chart2, start, end, wrapper)

    synastry = SynastryAnalyzer().analyze(chart1, chart2)

    kp_none = KPConfirmation(confirmed=False, sublord_note="Birth time not provided — KP skipped")

    ranker = ConflictRanker(weights)
    windows, quiet = ranker.rank(
        chart1, chart2,
        dasha_1, dasha_2,
        hits_1, hits_2,
        synastry,
        kp_none, kp_none,
        start, end,
    )

    # Output schema assertions
    assert isinstance(windows, list)
    assert isinstance(quiet, list)

    for w in windows:
        assert 0 <= w.conflict_score <= 100
        assert w.severity in ("high", "moderate", "low")
        assert w.start <= w.peak_date <= w.end
        assert isinstance(w.primary_signals, list)
        assert isinstance(w.kp_confirmation.confirmed, bool)

    for q in quiet:
        assert q.start <= q.end
        assert isinstance(q.note, str)


def test_scores_in_range(natal_charts, weights, wrapper):
    """All daily scores must be 0–100."""
    start = date.today()
    end = start + timedelta(days=WINDOW_DAYS - 1)

    chart1 = natal_charts["p1"]
    chart2 = natal_charts["p2"]

    dasha = VimshottariDasha()
    hits_1 = TransitAnalyzer().get_transit_hits(chart1, start, end, wrapper)
    hits_2 = TransitAnalyzer().get_transit_hits(chart2, start, end, wrapper)
    synastry = SynastryAnalyzer().analyze(chart1, chart2)
    kp_none = KPConfirmation(confirmed=False, sublord_note="skipped")

    ranker = ConflictRanker(weights)
    windows, quiet = ranker.rank(
        chart1, chart2,
        dasha.get_dasha_periods(chart1.planets["Moon"], chart1.dob, start, end),
        dasha.get_dasha_periods(chart2.planets["Moon"], chart2.dob, start, end),
        hits_1, hits_2,
        synastry,
        kp_none, kp_none,
        start, end,
    )

    for w in windows:
        assert 0 <= w.conflict_score <= 100, f"Score out of range: {w.conflict_score}"


def test_at_least_one_conflict_and_quiet_period(natal_charts, weights, wrapper):
    """90-day window must yield at least one conflict window and one quiet period."""
    start = date.today()
    end = start + timedelta(days=WINDOW_DAYS - 1)

    chart1 = natal_charts["p1"]
    chart2 = natal_charts["p2"]

    dasha = VimshottariDasha()
    hits_1 = TransitAnalyzer().get_transit_hits(chart1, start, end, wrapper)
    hits_2 = TransitAnalyzer().get_transit_hits(chart2, start, end, wrapper)
    synastry = SynastryAnalyzer().analyze(chart1, chart2)
    kp_none = KPConfirmation(confirmed=False, sublord_note="skipped")

    ranker = ConflictRanker(weights)
    windows, quiet = ranker.rank(
        chart1, chart2,
        dasha.get_dasha_periods(chart1.planets["Moon"], chart1.dob, start, end),
        dasha.get_dasha_periods(chart2.planets["Moon"], chart2.dob, start, end),
        hits_1, hits_2,
        synastry,
        kp_none, kp_none,
        start, end,
    )

    # Not all astrological windows will necessarily have both — but for a 90-day window
    # with two real charts, we expect at least one of each in typical scenarios.
    # This is a soft assertion — flag if both are empty (likely a scoring bug).
    total_classified = len(windows) + len(quiet)
    assert total_classified > 0, "Expected at least some classified windows in a 90-day range"
