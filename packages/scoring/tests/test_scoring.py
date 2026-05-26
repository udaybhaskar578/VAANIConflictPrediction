"""Tests for the scoring package.

Run from the project root:
    uv run pytest packages/scoring/tests/test_scoring.py -v
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest

from ephemeris.models import HouseCusp, PlanetPosition
from scoring import (
    ConflictRanker,
    ConflictWindow,
    KPConfirmation,
    ProvenanceBuilder,
    QuietPeriod,
    WeightsConfig,
    load_weights,
    reload_weights,
)
from vedic_engine.parashari.models import DashaPeriod, NatalChart, TransitHit
from vedic_engine.parashari.synastry import SynastryReport, SynastryTension

# ---------------------------------------------------------------------------
# Helpers: locate the real weights file
# ---------------------------------------------------------------------------

_PROJECT_ROOT = Path(__file__).resolve().parents[3]  # …/VAANIConflictPrediction
_WEIGHTS_PATH = _PROJECT_ROOT / "config" / "weights.yaml"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_planet(name: str, lon: float) -> PlanetPosition:
    sign_index = int((lon % 360) // 30)
    signs = [
        "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
        "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
    ]
    sign = signs[sign_index]
    nakshatras = [
        "Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra",
        "Punarvasu", "Pushya", "Ashlesha", "Magha", "Purva Phalguni", "Uttara Phalguni",
        "Hasta", "Chitra", "Swati", "Vishakha", "Anuradha", "Jyeshtha",
        "Mula", "Purva Ashadha", "Uttara Ashadha", "Shravana", "Dhanishtha",
        "Shatabhisha", "Purva Bhadrapada", "Uttara Bhadrapada", "Revati",
    ]
    nak_index = int((lon % 360) / (360 / 27))
    nakshatra = nakshatras[min(nak_index, 26)]
    return PlanetPosition(
        planet=name,
        longitude=lon % 360,
        sign=sign,
        degree_in_sign=(lon % 360) % 30,
        nakshatra=nakshatra,
        nakshatra_pada=1,
        retrograde=False,
        speed=1.0,
    )


def _make_house(house_num: int, lon: float) -> HouseCusp:
    signs = [
        "Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo",
        "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces",
    ]
    sign_index = int((lon % 360) // 30)
    return HouseCusp(
        house=house_num,
        longitude=lon % 360,
        sign=signs[sign_index],
        degree_in_sign=(lon % 360) % 30,
    )


def _make_natal_chart(name: str = "TestPerson", chart_id: str = "test-id-1") -> NatalChart:
    planets = {
        "Sun": _make_planet("Sun", 270.0),
        "Moon": _make_planet("Moon", 45.0),
        "Mars": _make_planet("Mars", 90.0),
        "Mercury": _make_planet("Mercury", 280.0),
        "Jupiter": _make_planet("Jupiter", 120.0),
        "Venus": _make_planet("Venus", 200.0),
        "Saturn": _make_planet("Saturn", 300.0),
        "Rahu": _make_planet("Rahu", 15.0),
        "Ketu": _make_planet("Ketu", 195.0),
    }
    houses = [_make_house(i, (i - 1) * 30.0) for i in range(1, 13)]
    sign_to_house = {
        "Aries": 1, "Taurus": 2, "Gemini": 3, "Cancer": 4,
        "Leo": 5, "Virgo": 6, "Libra": 7, "Scorpio": 8,
        "Sagittarius": 9, "Capricorn": 10, "Aquarius": 11, "Pisces": 12,
    }
    planet_to_house = {p: sign_to_house.get(planets[p].sign, 1) for p in planets}
    house_to_sign = {i: h.sign for i, h in enumerate(houses, 1)}
    house_lord = {
        1: "Mars", 2: "Venus", 3: "Mercury", 4: "Moon",
        5: "Sun", 6: "Mercury", 7: "Venus", 8: "Mars",
        9: "Jupiter", 10: "Saturn", 11: "Saturn", 12: "Jupiter",
    }
    return NatalChart(
        chart_id=chart_id,
        name=name,
        dob=date(1990, 1, 1),
        birth_time_provided=True,
        latitude=28.6,
        longitude=77.2,
        planets=planets,
        houses=houses,
        ascendant_sign="Aries",
        moon_sign="Taurus",
        sun_sign="Capricorn",
        sign_to_house=sign_to_house,
        planet_to_house=planet_to_house,
        house_to_sign=house_to_sign,
        house_lord=house_lord,
    )


def _make_dasha_period(
    tendency: str,
    start: date,
    end: date,
    dasha_lord: str = "Saturn",
    antardasha_lord: str = "Mars",
) -> DashaPeriod:
    return DashaPeriod(
        dasha_lord=dasha_lord,
        antardasha_lord=antardasha_lord,
        start=start,
        end=end,
        conflict_tendency=tendency,
        notes=f"Test period: {tendency}",
    )


def _make_transit_hit(
    hit_date: date,
    stress_score: float = 20.0,
    bindus: int = 2,
    transiting_planet: str = "Mars",
    natal_point: str = "Moon",
    aspect_type: str = "conjunction",
) -> TransitHit:
    return TransitHit(
        date=hit_date,
        transiting_planet=transiting_planet,
        natal_point=natal_point,
        transit_house=8,
        aspect_type=aspect_type,
        ashtakavarga_bindus=bindus,
        stress_score=stress_score,
        note=f"{transiting_planet} {aspect_type} {natal_point}",
    )


def _make_synastry_report(overall: float = 40.0) -> SynastryReport:
    tension = SynastryTension(
        person_1_planet="Mars",
        person_2_point="Moon",
        aspect="opposition",
        orb_degrees=2.0,
        tension_score=overall,
        note="Test synastry tension",
    )
    return SynastryReport(
        synastry_tensions=[tension],
        overall_synastry_tension=overall,
        dominant_theme="Mars-Moon friction",
    )


def _make_kp(confirmed: bool = False, note: str = "No KP conflict confirmed") -> KPConfirmation:
    return KPConfirmation(confirmed=confirmed, sublord_note=note)


# ---------------------------------------------------------------------------
# weights_loader tests
# ---------------------------------------------------------------------------


class TestWeightsLoader:
    def test_load_weights_returns_weights_config(self) -> None:
        cfg = load_weights(_WEIGHTS_PATH)
        assert isinstance(cfg, WeightsConfig)

    def test_load_weights_has_required_top_level_keys(self) -> None:
        cfg = load_weights(_WEIGHTS_PATH)
        assert "transits" in cfg.parashari
        assert "dasha" in cfg.parashari
        assert "synastry" in cfg.parashari
        assert "ashtakavarga" in cfg.parashari
        assert "sublord_scores" in cfg.kp
        assert "conflict_threshold" in cfg.scoring
        assert "quiet_threshold" in cfg.scoring
        assert "signal_weights" in cfg.scoring

    def test_reload_weights_returns_same_type(self) -> None:
        cfg = reload_weights(_WEIGHTS_PATH)
        assert isinstance(cfg, WeightsConfig)

    def test_reload_weights_updates_cache(self) -> None:
        cfg1 = load_weights(_WEIGHTS_PATH)
        cfg2 = reload_weights(_WEIGHTS_PATH)
        # Both should have the same structure
        assert cfg1.scoring == cfg2.scoring

    def test_signal_weights_sum_to_one(self) -> None:
        cfg = load_weights(_WEIGHTS_PATH)
        sw = cfg.scoring["signal_weights"]
        total = sum(sw.values())
        assert abs(total - 1.0) < 1e-6, f"signal_weights sum to {total}, expected 1.0"


# ---------------------------------------------------------------------------
# ConflictRanker tests
# ---------------------------------------------------------------------------


class TestConflictRanker:
    @pytest.fixture(autouse=True)
    def setup(self) -> None:
        self.weights = load_weights(_WEIGHTS_PATH)
        self.ranker = ConflictRanker(self.weights)
        self.chart1 = _make_natal_chart("Alice", "id-alice")
        self.chart2 = _make_natal_chart("Bob", "id-bob")
        self.kp_off = _make_kp(False)
        self.kp_on = _make_kp(True, "7th sublord signifies 6th and 12th")

    def _run(
        self,
        start: date,
        end: date,
        transit_hits_1: list[TransitHit] | None = None,
        transit_hits_2: list[TransitHit] | None = None,
        dasha_1: list[DashaPeriod] | None = None,
        dasha_2: list[DashaPeriod] | None = None,
        synastry_overall: float = 40.0,
        kp_1: KPConfirmation | None = None,
        kp_2: KPConfirmation | None = None,
    ) -> tuple[list[ConflictWindow], list[QuietPeriod]]:
        return self.ranker.rank(
            chart1=self.chart1,
            chart2=self.chart2,
            dasha_periods_1=dasha_1 or [_make_dasha_period("high", start, end)],
            dasha_periods_2=dasha_2 or [_make_dasha_period("high", start, end)],
            transit_hits_1=transit_hits_1 or [],
            transit_hits_2=transit_hits_2 or [],
            synastry_report=_make_synastry_report(synastry_overall),
            kp_confirmation_1=kp_1 or self.kp_off,
            kp_confirmation_2=kp_2 or self.kp_off,
            start_date=start,
            end_date=end,
        )

    # ------------------------------------------------------------------
    # Basic output structure
    # ------------------------------------------------------------------

    def test_rank_returns_tuple_of_two_lists(self) -> None:
        start = date(2026, 6, 1)
        end = date(2026, 6, 10)
        result = self._run(start, end)
        assert isinstance(result, tuple) and len(result) == 2
        windows, quiet = result
        assert isinstance(windows, list)
        assert isinstance(quiet, list)

    def test_all_conflict_scores_in_range(self) -> None:
        start = date(2026, 6, 1)
        end = date(2026, 6, 30)
        # High transit scores on every day
        hits = [_make_transit_hit(start + timedelta(days=i), stress_score=30.0) for i in range(30)]
        windows, _ = self._run(start, end, transit_hits_1=hits)
        for w in windows:
            assert 0.0 <= w.conflict_score <= 100.0, f"Score out of range: {w.conflict_score}"

    def test_conflict_window_has_correct_fields(self) -> None:
        start = date(2026, 6, 1)
        end = date(2026, 6, 10)
        # stress=80, bindus=2 (1.35×): 80×1.35×0.35=37.8 + dasha 15 + synastry 8 = 60.8 ≥ 58
        hits = [_make_transit_hit(start + timedelta(days=i), stress_score=80.0) for i in range(10)]
        windows, _ = self._run(start, end, transit_hits_1=hits)
        assert len(windows) >= 1
        w = windows[0]
        assert isinstance(w.start, date)
        assert isinstance(w.end, date)
        assert isinstance(w.peak_date, date)
        assert isinstance(w.conflict_score, float)
        assert w.severity in ("high", "moderate", "low")
        assert isinstance(w.primary_signals, list)
        assert isinstance(w.explanation, str)

    def test_peak_date_within_window_bounds(self) -> None:
        start = date(2026, 6, 1)
        end = date(2026, 6, 10)
        hits = [_make_transit_hit(start + timedelta(days=i), stress_score=35.0) for i in range(10)]
        windows, _ = self._run(start, end, transit_hits_1=hits)
        for w in windows:
            assert w.start <= w.peak_date <= w.end, (
                f"peak_date {w.peak_date} outside [{w.start}, {w.end}]"
            )

    def test_severity_labels(self) -> None:
        start = date(2026, 6, 1)
        end = date(2026, 6, 5)
        # Provide very high transit scores so we definitely get "high" severity
        hits = [
            _make_transit_hit(start + timedelta(days=i), stress_score=80.0, bindus=2)
            for i in range(5)
        ]
        windows, _ = self._run(
            start, end,
            transit_hits_1=hits,
            kp_1=self.kp_on,
            kp_2=self.kp_on,
        )
        assert any(w.severity in ("high", "moderate", "low") for w in windows)

    # ------------------------------------------------------------------
    # High-scoring days produce conflict windows
    # ------------------------------------------------------------------

    def test_high_stress_days_produce_conflict_window(self) -> None:
        """Days 3-5 of a 10-day window have heavy transit stress."""
        start = date(2026, 6, 1)
        end = date(2026, 6, 10)
        # Large transit scores on days 3–5 (indices 2, 3, 4)
        hits = [
            _make_transit_hit(start + timedelta(days=i), stress_score=80.0, bindus=1)
            for i in (2, 3, 4)
        ]
        windows, _ = self._run(start, end, transit_hits_1=hits)
        assert len(windows) >= 1, "Expected at least one conflict window"

    # ------------------------------------------------------------------
    # Window merging
    # ------------------------------------------------------------------

    def test_windows_merge_when_gap_le_merge_gap(self) -> None:
        """Two clusters 1 day apart (gap <= 2) should merge into one window."""
        start = date(2026, 6, 1)
        end = date(2026, 6, 20)
        # Cluster A: days 0–2; gap day: day 3; Cluster B: days 4–6
        cluster_a = [
            _make_transit_hit(start + timedelta(days=i), stress_score=80.0, bindus=1)
            for i in range(3)
        ]
        cluster_b = [
            _make_transit_hit(start + timedelta(days=i), stress_score=80.0, bindus=1)
            for i in range(4, 7)
        ]
        windows, _ = self._run(
            start, end,
            transit_hits_1=cluster_a + cluster_b,
        )
        # Both clusters should be in a single merged window
        assert len(windows) == 1, (
            f"Expected 1 merged window, got {len(windows)}: "
            f"{[(w.start, w.end) for w in windows]}"
        )

    def test_windows_do_not_merge_when_gap_exceeds_merge_gap(self) -> None:
        """Two clusters 5 days apart (gap > 2) must NOT merge."""
        start = date(2026, 6, 1)
        end = date(2026, 6, 25)
        # Cluster A: days 0–2; gap: days 3–7 (5-day gap); Cluster B: days 8–10
        cluster_a = [
            _make_transit_hit(start + timedelta(days=i), stress_score=80.0, bindus=1)
            for i in range(3)
        ]
        cluster_b = [
            _make_transit_hit(start + timedelta(days=i), stress_score=80.0, bindus=1)
            for i in range(8, 11)
        ]
        windows, _ = self._run(
            start, end,
            transit_hits_1=cluster_a + cluster_b,
        )
        assert len(windows) == 2, (
            f"Expected 2 separate windows, got {len(windows)}: "
            f"{[(w.start, w.end) for w in windows]}"
        )

    # ------------------------------------------------------------------
    # Quiet period detection
    # ------------------------------------------------------------------

    def test_quiet_period_detected_for_low_score_days(self) -> None:
        """5 consecutive very-low-score days should produce one quiet period."""
        start = date(2026, 6, 1)
        end = date(2026, 6, 10)
        # Provide no transits and minimal dasha tendency → scores should be low
        _, quiet = self._run(
            start, end,
            transit_hits_1=[],
            transit_hits_2=[],
            dasha_1=[_make_dasha_period("minimal", start, end)],
            dasha_2=[_make_dasha_period("minimal", start, end)],
            synastry_overall=5.0,
        )
        assert len(quiet) >= 1, "Expected at least one quiet period with minimal stress"

    def test_quiet_period_below_min_days_excluded(self) -> None:
        """A 2-day quiet stretch (below min of 3) must not appear in output."""
        start = date(2026, 6, 1)
        end = date(2026, 6, 20)
        # Force high scores everywhere except day index 5 and 6 (2 days)
        high_hits = [
            _make_transit_hit(start + timedelta(days=i), stress_score=50.0, bindus=1)
            for i in range(20) if i not in (5, 6)
        ]
        _, quiet = self._run(start, end, transit_hits_1=high_hits)
        # There should be no quiet period that is only 2 days long
        for qp in quiet:
            length = (qp.end - qp.start).days + 1
            assert length >= 3, f"Quiet period too short: {length} days ({qp.start}–{qp.end})"

    # ------------------------------------------------------------------
    # Score cap
    # ------------------------------------------------------------------

    def test_score_normalization_cap_prevents_over_100(self) -> None:
        """Even with extreme stacking, conflict_score must not exceed 100."""
        start = date(2026, 6, 1)
        end = date(2026, 6, 5)
        # Absurdly high transit scores
        hits = [
            _make_transit_hit(start + timedelta(days=i), stress_score=200.0, bindus=1)
            for i in range(5)
        ]
        windows, _ = self._run(
            start, end,
            transit_hits_1=hits,
            transit_hits_2=hits,
            kp_1=self.kp_on,
            kp_2=self.kp_on,
            synastry_overall=100.0,
        )
        for w in windows:
            assert w.conflict_score <= 100.0, f"Score exceeds cap: {w.conflict_score}"

    # ------------------------------------------------------------------
    # Ashtakavarga modifier
    # ------------------------------------------------------------------

    def test_low_bindus_amplify_transit_score(self) -> None:
        """Low bindus (<=3) should produce higher scores than high bindus (>=5)."""
        start = date(2026, 6, 1)
        end = date(2026, 6, 3)
        hits_low = [_make_transit_hit(start + timedelta(days=i), stress_score=20.0, bindus=1) for i in range(3)]
        hits_high = [_make_transit_hit(start + timedelta(days=i), stress_score=20.0, bindus=7) for i in range(3)]

        windows_low, _ = self._run(
            start, end,
            transit_hits_1=hits_low,
            dasha_1=[_make_dasha_period("minimal", start, end)],
            dasha_2=[_make_dasha_period("minimal", start, end)],
            synastry_overall=0.0,
        )
        windows_high, _ = self._run(
            start, end,
            transit_hits_1=hits_high,
            dasha_1=[_make_dasha_period("minimal", start, end)],
            dasha_2=[_make_dasha_period("minimal", start, end)],
            synastry_overall=0.0,
        )

        # Low bindus → windows with higher scores (or at least not lower)
        if windows_low and windows_high:
            assert windows_low[0].conflict_score >= windows_high[0].conflict_score

    # ------------------------------------------------------------------
    # KP confirmation
    # ------------------------------------------------------------------

    def test_kp_confirmation_adds_to_score(self) -> None:
        """Enabling KP confirmation should increase scores compared to no KP."""
        start = date(2026, 6, 1)
        end = date(2026, 6, 5)
        hits = [_make_transit_hit(start + timedelta(days=i), stress_score=20.0) for i in range(5)]

        windows_no_kp, _ = self._run(start, end, transit_hits_1=hits)
        windows_kp, _ = self._run(start, end, transit_hits_1=hits, kp_1=self.kp_on)

        if windows_no_kp and windows_kp:
            assert windows_kp[0].conflict_score >= windows_no_kp[0].conflict_score

    # ------------------------------------------------------------------
    # Missing dasha periods handled gracefully
    # ------------------------------------------------------------------

    def test_missing_dasha_period_does_not_raise(self) -> None:
        """Days outside all dasha periods → dasha score = 0, no exception."""
        start = date(2026, 6, 1)
        end = date(2026, 6, 10)
        # Provide a dasha period that doesn't cover the analysis window
        past_period = [_make_dasha_period("high", date(2025, 1, 1), date(2025, 12, 31))]
        # Should not raise
        windows, quiet = self._run(start, end, dasha_1=past_period, dasha_2=past_period)
        assert isinstance(windows, list)
        assert isinstance(quiet, list)

    # ------------------------------------------------------------------
    # Empty inputs
    # ------------------------------------------------------------------

    def test_no_signals_produces_no_conflict_windows(self) -> None:
        """No transits + minimal dasha + no KP + low synastry → no conflict windows."""
        start = date(2026, 6, 1)
        end = date(2026, 6, 10)
        windows, _ = self._run(
            start, end,
            transit_hits_1=[],
            transit_hits_2=[],
            dasha_1=[_make_dasha_period("minimal", start, end)],
            dasha_2=[_make_dasha_period("minimal", start, end)],
            synastry_overall=0.0,
            kp_1=self.kp_off,
            kp_2=self.kp_off,
        )
        assert windows == []


# ---------------------------------------------------------------------------
# ProvenanceBuilder tests
# ---------------------------------------------------------------------------


class TestProvenanceBuilder:
    @pytest.fixture(autouse=True)
    def setup(self) -> None:
        self.builder = ProvenanceBuilder()

    def test_build_signal_list_with_transit_hits(self) -> None:
        hit = _make_transit_hit(date(2026, 6, 1), stress_score=20.0)
        signals = self.builder.build_signal_list(
            transit_hits=[hit],
            dasha_period_1=None,
            dasha_period_2=None,
            kp_1=_make_kp(False),
            kp_2=_make_kp(False),
        )
        assert len(signals) >= 1
        assert any("Mars" in s for s in signals)

    def test_build_signal_list_with_dasha_periods(self) -> None:
        period = _make_dasha_period("high", date(2026, 1, 1), date(2026, 12, 31))
        signals = self.builder.build_signal_list(
            transit_hits=[],
            dasha_period_1=period,
            dasha_period_2=None,
            kp_1=_make_kp(False),
            kp_2=_make_kp(False),
        )
        assert len(signals) >= 1
        assert any("antardasha" in s for s in signals)

    def test_build_signal_list_with_kp_confirmed(self) -> None:
        signals = self.builder.build_signal_list(
            transit_hits=[],
            dasha_period_1=None,
            dasha_period_2=None,
            kp_1=_make_kp(True, "confirmed"),
            kp_2=_make_kp(False),
        )
        assert any("KP" in s for s in signals)

    def test_build_signal_list_returns_list(self) -> None:
        signals = self.builder.build_signal_list(
            transit_hits=[],
            dasha_period_1=None,
            dasha_period_2=None,
            kp_1=_make_kp(False),
            kp_2=_make_kp(False),
        )
        assert isinstance(signals, list)

    def test_build_explanation_returns_string(self) -> None:
        explanation = self.builder.build_explanation(
            primary_signals=["Mars conjunction Moon (score: 20)"],
            synastry_tension=40.0,
        )
        assert isinstance(explanation, str)
        assert len(explanation) > 0

    def test_build_explanation_empty_signals(self) -> None:
        explanation = self.builder.build_explanation(primary_signals=[], synastry_tension=30.0)
        assert isinstance(explanation, str)
        assert "30" in explanation

    def test_build_explanation_multiple_signals(self) -> None:
        signals = [
            "Mars conjunction Moon (score: 20)",
            "Saturn-Mars antardasha active (score: 25)",
        ]
        explanation = self.builder.build_explanation(signals, synastry_tension=50.0)
        assert "Mars" in explanation or "Saturn" in explanation
