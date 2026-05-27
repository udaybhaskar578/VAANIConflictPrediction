"""Tool: explain_window — drill into a specific date to reveal all active signals."""
from __future__ import annotations

from datetime import date
from typing import Any, Optional

from pydantic import BaseModel, field_validator

from ephemeris.swisseph_wrapper import SwissEphWrapper
from vedic_engine.parashari.ashtakavarga import AshtakavargaCalculator
from vedic_engine.parashari.dasha import VimshottariDasha
from vedic_engine.parashari.models import DashaPeriod, NatalChart, TransitHit
from vedic_engine.parashari.synastry import SynastryAnalyzer
from vedic_engine.parashari.transits import TransitAnalyzer

from mcp_server.cache import ChartCache, ChartNotFoundError

# Copied from conflict_ranker to avoid importing a private constant
_TENDENCY_SCORE: dict[str, float] = {
    "high": 25.0,
    "moderate": 15.0,
    "low": 8.0,
    "minimal": 3.0,
}


class ExplainWindowInput(BaseModel):
    chart_id_1: str
    chart_id_2: str
    target_date: str  # YYYY-MM-DD

    @field_validator("target_date")
    @classmethod
    def validate_date(cls, v: str) -> str:
        date.fromisoformat(v)
        return v


def _hit_to_dict(hit: TransitHit) -> dict[str, Any]:
    return {
        "transiting_planet": hit.transiting_planet,
        "natal_point": hit.natal_point,
        "transit_house": hit.transit_house,
        "aspect_type": hit.aspect_type,
        "ashtakavarga_bindus": hit.ashtakavarga_bindus,
        "stress_score": round(hit.stress_score, 2),
        "note": hit.note,
    }


def _period_to_dict(period: Optional[DashaPeriod]) -> Optional[dict[str, Any]]:
    if period is None:
        return None
    return {
        "dasha_lord": period.dasha_lord,
        "antardasha_lord": period.antardasha_lord,
        "start": period.start.isoformat(),
        "end": period.end.isoformat(),
        "conflict_tendency": period.conflict_tendency,
        "notes": period.notes,
    }


def _find_active_period(day: date, periods: list[DashaPeriod]) -> Optional[DashaPeriod]:
    for p in periods:
        if p.start <= day <= p.end:
            return p
    return None


def _get_transit_hits_on_date(
    natal: NatalChart,
    target: date,
    wrapper: SwissEphWrapper,
) -> list[TransitHit]:
    analyzer = TransitAnalyzer()
    ashtaka = AshtakavargaCalculator()
    hits = analyzer.get_transit_hits(natal, target, target, wrapper)
    for hit in hits:
        try:
            bav, _ = ashtaka.get_bindus_for_transit(natal, hit.transiting_planet, hit.transit_house)
        except Exception:
            bav = 0
        hit.ashtakavarga_bindus = bav
    return hits


async def handle_explain_window(
    chart_id_1: str,
    chart_id_2: str,
    target_date: str,
    cache: ChartCache,
    wrapper: SwissEphWrapper,
) -> dict[str, Any]:
    """MCP tool handler for explain_window."""
    try:
        inp = ExplainWindowInput(
            chart_id_1=chart_id_1,
            chart_id_2=chart_id_2,
            target_date=target_date,
        )
    except Exception as exc:
        return {"error": f"Invalid input: {exc}"}

    try:
        entry1 = cache.get(inp.chart_id_1)
    except ChartNotFoundError as exc:
        return {"error": str(exc), "chart_id": inp.chart_id_1}

    try:
        entry2 = cache.get(inp.chart_id_2)
    except ChartNotFoundError as exc:
        return {"error": str(exc), "chart_id": inp.chart_id_2}

    natal1: NatalChart = entry1["parashari"]
    natal2: NatalChart = entry2["parashari"]
    target = date.fromisoformat(inp.target_date)

    # Transit hits for each person on this specific date
    hits_1 = _get_transit_hits_on_date(natal1, target, wrapper)
    hits_2 = _get_transit_hits_on_date(natal2, target, wrapper)

    # Active dasha for each person on this date
    dasha = VimshottariDasha()
    moon1 = natal1.planets.get("Moon")
    moon2 = natal2.planets.get("Moon")

    periods_1 = dasha.get_dasha_periods(moon1, natal1.dob, target, target) if moon1 else []
    periods_2 = dasha.get_dasha_periods(moon2, natal2.dob, target, target) if moon2 else []

    active_dasha_1 = _find_active_period(target, periods_1)
    active_dasha_2 = _find_active_period(target, periods_2)

    # Synastry baseline
    synastry_report = SynastryAnalyzer().analyze(natal1, natal2)
    synastry_tension = synastry_report.overall_synastry_tension

    # Rough day-score breakdown (using default weights)
    w_transits = 0.35
    w_dasha = 0.30
    w_synastry = 0.20
    w_kp = 0.15

    transit_raw_1 = sum(h.stress_score for h in hits_1)
    transit_raw_2 = sum(h.stress_score for h in hits_2)
    transit_score = (transit_raw_1 + transit_raw_2) * w_transits

    dasha_raw_1 = _TENDENCY_SCORE.get(active_dasha_1.conflict_tendency, 6.0) if active_dasha_1 else 0.0
    dasha_raw_2 = _TENDENCY_SCORE.get(active_dasha_2.conflict_tendency, 6.0) if active_dasha_2 else 0.0
    dasha_score = (dasha_raw_1 + dasha_raw_2) * w_dasha

    synastry_score = synastry_tension * w_synastry

    kp1 = entry1.get("kp")
    kp2 = entry2.get("kp")
    kp_confirmed_count = sum(
        1 for kp in (kp1, kp2)
        if kp is not None and getattr(kp, "cusp_sublords", None) is not None
    )
    kp_score = kp_confirmed_count * 22.0 * w_kp

    day_score = round(min(transit_score + dasha_score + synastry_score + kp_score, 100.0), 2)

    return {
        "target_date": inp.target_date,
        "person_1": {
            "name": natal1.name,
            "transit_hits": [_hit_to_dict(h) for h in hits_1],
            "active_dasha": _period_to_dict(active_dasha_1),
        },
        "person_2": {
            "name": natal2.name,
            "transit_hits": [_hit_to_dict(h) for h in hits_2],
            "active_dasha": _period_to_dict(active_dasha_2),
        },
        "synastry_baseline": round(synastry_tension, 2),
        "score_breakdown": {
            "transit_score": round(transit_score, 2),
            "dasha_score": round(dasha_score, 2),
            "synastry_score": round(synastry_score, 2),
            "kp_score": round(kp_score, 2),
            "day_score": day_score,
        },
    }
