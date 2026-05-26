from __future__ import annotations

from datetime import date

import pytest

from ephemeris.models import HouseCusp, PlanetPosition
from vedic_engine.parashari.models import NatalChart
from vedic_engine.parashari.synastry import (
    SynastryAnalyzer,
    SynastryReport,
    SynastryTension,
)

analyzer = SynastryAnalyzer()


def _planet(name: str, lon: float, sign: str = "Aries") -> PlanetPosition:
    return PlanetPosition(
        planet=name,
        longitude=lon % 360.0,
        sign=sign,
        degree_in_sign=lon % 30.0,
        nakshatra="Ashwini",
        nakshatra_pada=1,
        retrograde=False,
        speed=1.0,
    )


def _cusp(house: int, lon: float) -> HouseCusp:
    sign_index = int((lon % 360.0) // 30)
    signs = [
        "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
        "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
    ]
    return HouseCusp(
        house=house,
        longitude=lon % 360.0,
        sign=signs[sign_index],
        degree_in_sign=lon % 30.0,
    )


def _make_chart(
    chart_id: str,
    name: str,
    planets: dict[str, float],
    birth_time_provided: bool = True,
    moon_sign: str = "Aries",
    sun_sign: str = "Leo",
    house_lord: dict[int, str] | None = None,
) -> NatalChart:
    planet_positions: dict[str, PlanetPosition] = {
        k: _planet(k, v) for k, v in planets.items()
    }
    houses = [_cusp(h, (h - 1) * 30.0) for h in range(1, 13)]
    sign_to_house = {
        "Aries": 1, "Taurus": 2, "Gemini": 3, "Cancer": 4,
        "Leo": 5, "Virgo": 6, "Libra": 7, "Scorpio": 8,
        "Sagittarius": 9, "Capricorn": 10, "Aquarius": 11, "Pisces": 12,
    }
    planet_to_house = {k: sign_to_house.get(planet_positions[k].sign, 1) for k in planet_positions}
    house_to_sign = {v: k for k, v in sign_to_house.items()}
    default_lords = {
        1: "Mars", 2: "Venus", 3: "Mercury", 4: "Moon", 5: "Sun",
        6: "Mercury", 7: "Venus", 8: "Mars", 9: "Jupiter",
        10: "Saturn", 11: "Saturn", 12: "Jupiter",
    }
    return NatalChart(
        chart_id=chart_id,
        name=name,
        dob=date(1990, 1, 1),
        birth_time_provided=birth_time_provided,
        latitude=0.0,
        longitude=0.0,
        planets=planet_positions,
        houses=houses,
        ascendant_sign="Aries" if birth_time_provided else None,
        moon_sign=moon_sign,
        sun_sign=sun_sign,
        sign_to_house=sign_to_house,
        planet_to_house=planet_to_house,
        house_to_sign=house_to_sign,
        house_lord=house_lord or default_lords,
    )


# ─── angular distance tests ────────────────────────────────────────────────────

def test_angular_distance_symmetric() -> None:
    assert SynastryAnalyzer._angular_distance(30.0, 200.0) == pytest.approx(
        SynastryAnalyzer._angular_distance(200.0, 30.0)
    )


def test_angular_distance_max_180() -> None:
    for a in range(0, 360, 15):
        for b in range(0, 360, 15):
            d = SynastryAnalyzer._angular_distance(float(a), float(b))
            assert 0.0 <= d <= 180.0


def test_angular_distance_same_point_is_zero() -> None:
    assert SynastryAnalyzer._angular_distance(45.0, 45.0) == pytest.approx(0.0)


def test_angular_distance_opposition_is_180() -> None:
    assert SynastryAnalyzer._angular_distance(0.0, 180.0) == pytest.approx(180.0)


# ─── detect_aspect tests ───────────────────────────────────────────────────────

def test_detect_aspect_no_aspect_at_45_degrees() -> None:
    result = SynastryAnalyzer._detect_aspect(0.0, 45.0)
    assert result is None


def test_detect_aspect_conjunction_at_zero() -> None:
    result = SynastryAnalyzer._detect_aspect(10.0, 12.0)
    assert result is not None
    assert result[0] == "conjunction"
    assert result[1] == pytest.approx(2.0)


def test_detect_aspect_square_exact() -> None:
    result = SynastryAnalyzer._detect_aspect(0.0, 90.0)
    assert result is not None
    assert result[0] == "square"
    assert result[1] == pytest.approx(0.0)


def test_detect_aspect_square_within_orb() -> None:
    result = SynastryAnalyzer._detect_aspect(0.0, 93.5)
    assert result is not None
    assert result[0] == "square"


def test_detect_aspect_square_outside_orb() -> None:
    result = SynastryAnalyzer._detect_aspect(0.0, 95.0)
    assert result is None


def test_detect_aspect_opposition() -> None:
    result = SynastryAnalyzer._detect_aspect(0.0, 183.0)
    assert result is not None
    assert result[0] == "opposition"
    assert result[1] == pytest.approx(3.0)


def test_detect_aspect_quincunx() -> None:
    result = SynastryAnalyzer._detect_aspect(0.0, 151.0)
    assert result is not None
    assert result[0] == "quincunx"
    assert result[1] == pytest.approx(1.0)


def test_detect_aspect_quincunx_outside_orb() -> None:
    result = SynastryAnalyzer._detect_aspect(0.0, 154.0)
    assert result is None


# ─── analyze returns valid SynastryReport ──────────────────────────────────────

def _charts_with_mars_opposing_moon() -> tuple[NatalChart, NatalChart]:
    chart1 = _make_chart(
        "c1", "Alice",
        {"Mars": 10.0, "Sun": 50.0, "Saturn": 120.0, "Rahu": 200.0, "Ketu": 20.0,
         "Moon": 80.0, "Venus": 60.0, "Mercury": 70.0, "Jupiter": 100.0},
    )
    # P2 Moon at 190° — 180° from P1 Mars at 10°
    chart2 = _make_chart(
        "c2", "Bob",
        {"Moon": 190.0, "Venus": 300.0, "Mars": 250.0, "Sun": 310.0,
         "Saturn": 330.0, "Rahu": 350.0, "Ketu": 170.0,
         "Mercury": 20.0, "Jupiter": 40.0},
    )
    return chart1, chart2


def test_analyze_returns_synastry_report() -> None:
    chart1, chart2 = _charts_with_mars_opposing_moon()
    report = analyzer.analyze(chart1, chart2)
    assert isinstance(report, SynastryReport)


def test_analyze_tensions_is_list_of_synastry_tension() -> None:
    chart1, chart2 = _charts_with_mars_opposing_moon()
    report = analyzer.analyze(chart1, chart2)
    for t in report.synastry_tensions:
        assert isinstance(t, SynastryTension)


def test_analyze_detects_mars_opposition_moon() -> None:
    chart1, chart2 = _charts_with_mars_opposing_moon()
    report = analyzer.analyze(chart1, chart2)
    hits = [
        t for t in report.synastry_tensions
        if "Mars" in t.person_1_planet and "Moon" in t.person_2_point and t.aspect == "opposition"
    ]
    assert len(hits) >= 1
    assert hits[0].tension_score == 24.0


# ─── overall tension is capped at 100 ─────────────────────────────────────────

def test_overall_synastry_tension_capped_at_100() -> None:
    chart1 = _make_chart(
        "c1", "Alice",
        {
            "Mars": 0.0, "Saturn": 180.0, "Rahu": 90.0, "Ketu": 270.0, "Sun": 0.5,
            "Moon": 45.0, "Venus": 135.0, "Mercury": 60.0, "Jupiter": 100.0,
        },
    )
    chart2 = _make_chart(
        "c2", "Bob",
        {
            "Moon": 0.0, "Venus": 180.0, "Mars": 45.0, "Saturn": 90.0,
            "Sun": 270.0, "Rahu": 135.0, "Ketu": 315.0,
            "Mercury": 30.0, "Jupiter": 60.0,
        },
        moon_sign="Aries",
    )
    report = analyzer.analyze(chart1, chart2)
    assert report.overall_synastry_tension <= 100.0


# ─── dominant_theme is a non-empty string ─────────────────────────────────────

def test_dominant_theme_is_nonempty_string() -> None:
    chart1, chart2 = _charts_with_mars_opposing_moon()
    report = analyzer.analyze(chart1, chart2)
    assert isinstance(report.dominant_theme, str)
    assert len(report.dominant_theme) > 0


def test_dominant_theme_mentions_top_signal() -> None:
    chart1, chart2 = _charts_with_mars_opposing_moon()
    report = analyzer.analyze(chart1, chart2)
    # Mars-Moon opposition scores 24 and is the known top signal
    assert "Mars" in report.dominant_theme or "Moon" in report.dominant_theme


# ─── bidirectional deduplication ──────────────────────────────────────────────

def test_same_aspect_not_duplicated_in_both_directions() -> None:
    chart1, chart2 = _charts_with_mars_opposing_moon()
    report = analyzer.analyze(chart1, chart2)
    # Collect (planet, point, aspect) tuples — each should appear once
    seen: set[tuple[str, str, str]] = set()
    for t in report.synastry_tensions:
        key = (t.person_1_planet, t.person_2_point, t.aspect)
        assert key not in seen, f"Duplicate tension entry: {key}"
        seen.add(key)


# ─── no-aspect chart produces empty tensions ──────────────────────────────────

def test_no_tensions_when_no_aspects() -> None:
    chart1 = _make_chart(
        "c1", "Alice",
        {"Mars": 0.0, "Saturn": 0.0, "Rahu": 0.0, "Ketu": 0.0, "Sun": 0.0,
         "Moon": 0.0, "Venus": 0.0, "Mercury": 0.0, "Jupiter": 0.0},
        birth_time_provided=False,
    )
    # P2 sensitive points (Moon, Venus) at 45° from all P1 malefics — no aspect should fire
    chart2 = _make_chart(
        "c2", "Bob",
        {"Moon": 45.0, "Venus": 45.0, "Mars": 45.0, "Saturn": 45.0,
         "Sun": 45.0, "Rahu": 45.0, "Ketu": 45.0,
         "Mercury": 45.0, "Jupiter": 45.0},
        birth_time_provided=False,
    )
    report = analyzer.analyze(chart1, chart2)
    # Moon-Moon shad-ashtak: Moons both at 0° and 45° — same sign so distance=0, not 5 or 7
    malefic_tensions = [
        t for t in report.synastry_tensions
        if t.aspect not in ("6/8-shad-ashtak",)
        and not t.person_1_planet.startswith("7th")
        and not t.person_1_planet.startswith("Moon")
    ]
    assert len(malefic_tensions) == 0


# ─── birth_time_provided=False skips Ascendant and 7th cusp ──────────────────

def test_ascendant_not_checked_when_birth_time_missing() -> None:
    chart1 = _make_chart(
        "c1", "Alice",
        {"Mars": 0.0, "Saturn": 1.0, "Rahu": 2.0, "Ketu": 3.0, "Sun": 4.0,
         "Moon": 50.0, "Venus": 80.0, "Mercury": 90.0, "Jupiter": 100.0},
        birth_time_provided=True,
    )
    chart2 = _make_chart(
        "c2", "Bob",
        {"Moon": 100.0, "Venus": 150.0, "Mars": 200.0, "Saturn": 250.0,
         "Sun": 300.0, "Rahu": 350.0, "Ketu": 170.0,
         "Mercury": 30.0, "Jupiter": 60.0},
        birth_time_provided=False,
    )
    report = analyzer.analyze(chart1, chart2)
    for t in report.synastry_tensions:
        assert t.person_2_point not in ("Ascendant", "7th_lord")


# ─── tension scores are positive ──────────────────────────────────────────────

def test_all_tension_scores_positive() -> None:
    chart1, chart2 = _charts_with_mars_opposing_moon()
    report = analyzer.analyze(chart1, chart2)
    for t in report.synastry_tensions:
        assert t.tension_score > 0


# ─── shad-ashtak detection ────────────────────────────────────────────────────

def test_shad_ashtak_detected_when_moons_in_6_8() -> None:
    # Moon1 in Aries (lon 10), Moon2 in Virgo (lon ~160) — 6 signs apart
    chart1 = _make_chart(
        "c1", "Alice",
        {"Moon": 10.0, "Mars": 300.0, "Saturn": 300.0, "Rahu": 300.0,
         "Ketu": 300.0, "Sun": 300.0, "Venus": 300.0,
         "Mercury": 300.0, "Jupiter": 300.0},
        moon_sign="Aries",
    )
    chart2 = _make_chart(
        "c2", "Bob",
        {"Moon": 160.0, "Mars": 120.0, "Saturn": 120.0, "Rahu": 120.0,
         "Ketu": 120.0, "Sun": 120.0, "Venus": 120.0,
         "Mercury": 120.0, "Jupiter": 120.0},
        moon_sign="Virgo",
    )
    report = analyzer.analyze(chart1, chart2)
    shad = [t for t in report.synastry_tensions if t.aspect == "6/8-shad-ashtak"]
    assert len(shad) == 1
    assert shad[0].tension_score == 16.0
