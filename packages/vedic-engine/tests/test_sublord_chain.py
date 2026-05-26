from __future__ import annotations

import pytest

from vedic_engine.kp.sublord_chain import (
    KPSublordChain,
    _SUB_TABLE,
    _NAKSHATRA_SPAN,
)


def test_validate_table_passes() -> None:
    # Must not raise; called at import time too, but verify explicitly.
    KPSublordChain.validate_table()


def test_total_span_equals_360() -> None:
    total = _SUB_TABLE[-1]["end"] - _SUB_TABLE[0]["start"]
    assert abs(total - 360.0) < 1e-9, f"Total span is {total}, expected 360.0"


def test_table_entry_count() -> None:
    # 27 nakshatras × 9 sub-lords = 243 entries exactly.
    assert len(_SUB_TABLE) == 243


def test_longitude_0_ketu_ketu() -> None:
    chain = KPSublordChain.get_sublord_chain(0.0)
    assert chain.star_lord == "Ketu", f"Expected Ketu star lord at 0°, got {chain.star_lord}"
    assert chain.sub_lord == "Ketu", f"Expected Ketu sub lord at 0°, got {chain.sub_lord}"


def test_longitude_0_7778_sub_lord_venus() -> None:
    # Ketu sub within Ashwini ends at (7/120) × (360/27) = 0.77778° exactly.
    # Just past that boundary the sub lord should be Venus.
    chain = KPSublordChain.get_sublord_chain(0.7778)
    assert chain.sub_lord == "Venus", (
        f"Expected Venus sub lord at 0.7778°, got {chain.sub_lord}"
    )


def test_longitude_13_333_bharani_start() -> None:
    # Bharani starts at nakshatra index 1: 1 × (360/27) = 13.3333°
    bharani_start = _NAKSHATRA_SPAN  # 13.3333...
    chain = KPSublordChain.get_sublord_chain(bharani_start)
    assert chain.star_lord == "Venus", (
        f"Expected Venus star lord at start of Bharani ({bharani_start:.4f}°), got {chain.star_lord}"
    )


def test_longitude_26_667_krittika_start() -> None:
    # Krittika starts at nakshatra index 2: 2 × (360/27) = 26.6667°
    krittika_start = 2 * _NAKSHATRA_SPAN
    chain = KPSublordChain.get_sublord_chain(krittika_start)
    assert chain.star_lord == "Sun", (
        f"Expected Sun star lord at start of Krittika ({krittika_start:.4f}°), got {chain.star_lord}"
    )


def test_determinism() -> None:
    lon = 123.456
    chain1 = KPSublordChain.get_sublord_chain(lon)
    chain2 = KPSublordChain.get_sublord_chain(lon)
    assert chain1 == chain2


def test_360_wraps_to_0() -> None:
    chain_0 = KPSublordChain.get_sublord_chain(0.0)
    chain_360 = KPSublordChain.get_sublord_chain(360.0)
    assert chain_0.star_lord == chain_360.star_lord
    assert chain_0.sub_lord == chain_360.sub_lord


def test_spot_check_every_30_degrees() -> None:
    valid_planets = {
        "Ketu", "Venus", "Sun", "Moon", "Mars",
        "Rahu", "Jupiter", "Saturn", "Mercury",
    }
    for deg in range(0, 360, 30):
        chain = KPSublordChain.get_sublord_chain(float(deg))
        assert chain.star_lord in valid_planets, (
            f"Invalid star lord '{chain.star_lord}' at {deg}°"
        )
        assert chain.sub_lord in valid_planets, (
            f"Invalid sub lord '{chain.sub_lord}' at {deg}°"
        )
        assert chain.sign_lord in valid_planets, (
            f"Invalid sign lord '{chain.sign_lord}' at {deg}°"
        )


def test_no_gaps_or_overlaps() -> None:
    tol = 1e-9
    for i in range(1, len(_SUB_TABLE)):
        gap = _SUB_TABLE[i]["start"] - _SUB_TABLE[i - 1]["end"]
        assert abs(gap) < tol, (
            f"Gap/overlap at index {i}: end={_SUB_TABLE[i-1]['end']}, "
            f"start={_SUB_TABLE[i]['start']}, diff={gap}"
        )


def test_ketu_sub_width_within_ashwini() -> None:
    # Ketu sub in Ashwini (nakshatra 0, lord Ketu) spans 0 → (7/120)×(360/27).
    expected_end = (7 / 120) * _NAKSHATRA_SPAN
    entry = _SUB_TABLE[0]
    assert abs(entry["end"] - expected_end) < 1e-9, (
        f"Ketu sub end expected {expected_end}, got {entry['end']}"
    )


def test_get_house_sublord_returns_string() -> None:
    result = KPSublordChain.get_house_sublord(45.0)
    assert isinstance(result, str)
    assert len(result) > 0


@pytest.mark.parametrize("lon,expected_sign_lord", [
    (0.0, "Mars"),        # 0° Aries → Mars
    (30.0, "Venus"),      # 30° Taurus → Venus
    (60.0, "Mercury"),    # 60° Gemini → Mercury
    (90.0, "Moon"),       # 90° Cancer → Moon
    (120.0, "Sun"),       # 120° Leo → Sun
    (150.0, "Mercury"),   # 150° Virgo → Mercury
    (180.0, "Venus"),     # 180° Libra → Venus
    (210.0, "Mars"),      # 210° Scorpio → Mars
    (240.0, "Jupiter"),   # 240° Sagittarius → Jupiter
    (270.0, "Saturn"),    # 270° Capricorn → Saturn
    (300.0, "Saturn"),    # 300° Aquarius → Saturn
    (330.0, "Jupiter"),   # 330° Pisces → Jupiter
])
def test_sign_lords_by_longitude(lon: float, expected_sign_lord: str) -> None:
    chain = KPSublordChain.get_sublord_chain(lon)
    assert chain.sign_lord == expected_sign_lord, (
        f"At {lon}°: expected sign lord {expected_sign_lord}, got {chain.sign_lord}"
    )
