"""Tool: score_conflict_probability — full couple conflict analysis over a date range."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any, Optional

from pydantic import BaseModel, field_validator

from ephemeris.swisseph_wrapper import SwissEphWrapper
from scoring.conflict_ranker import ConflictRanker
from scoring.models import (
    ConflictWindow,
    KPConfirmation,
    QuietPeriod,
)
from scoring.weights_loader import WeightsConfig
from vedic_engine.kp.models import KPChart
from vedic_engine.kp.significators import KPSignificatorBuilder
from vedic_engine.parashari.ashtakavarga import AshtakavargaCalculator
from vedic_engine.parashari.dasha import VimshottariDasha
from vedic_engine.parashari.models import DashaPeriod, NatalChart, TransitHit
from vedic_engine.parashari.synastry import SynastryAnalyzer, SynastryReport
from vedic_engine.parashari.transits import TransitAnalyzer

from mcp_server.cache import ChartCache, ChartNotFoundError


class ConflictScoreInput(BaseModel):
    chart_id_1: str
    chart_id_2: str
    start_date: str  # YYYY-MM-DD
    end_date: str  # YYYY-MM-DD

    @field_validator("start_date", "end_date")
    @classmethod
    def validate_date(cls, v: str) -> str:
        date.fromisoformat(v)
        return v


# ------------------------------------------------------------------
# KP confirmation builder
# ------------------------------------------------------------------

_CONFLICT_SIGNIFICATION_HOUSES: list[int] = [6, 8, 12]


def _build_kp_confirmation(
    kp_chart: Optional[KPChart],
    natal: NatalChart,
) -> KPConfirmation:
    """Check whether the 7th house sublord signifies conflict houses (6, 8, 12)."""
    if kp_chart is None:
        return KPConfirmation(
            confirmed=False,
            sublord_note="KP analysis unavailable — birth time not provided.",
        )

    sublord_7 = kp_chart.cusp_sublords.get(7)
    if sublord_7 is None:
        return KPConfirmation(
            confirmed=False,
            sublord_note="7th house sublord could not be determined from KP chart.",
        )

    try:
        builder = KPSignificatorBuilder()
        significators = builder.build(kp_chart, natal)
        conflict_planets = builder.get_conflict_significators(
            significators, _CONFLICT_SIGNIFICATION_HOUSES
        )
        confirmed = sublord_7 in conflict_planets

        if confirmed:
            houses_triggered = []
            for sig in significators:
                if sig.planet == sublord_7:
                    houses_triggered = [
                        h for h in sig.houses_signified
                        if h in _CONFLICT_SIGNIFICATION_HOUSES
                    ]
                    break
            note = (
                f"7th house sublord {sublord_7} signifies houses "
                f"{houses_triggered} — conflict promise confirmed (6/8/12 activated)."
            )
        else:
            note = (
                f"7th house sublord {sublord_7} does not signify houses 6, 8, or 12 "
                "— KP does not independently confirm conflict promise."
            )
    except Exception as exc:
        confirmed = False
        note = f"KP significator analysis failed: {exc}"

    return KPConfirmation(confirmed=confirmed, sublord_note=note)


# ------------------------------------------------------------------
# Transit hit resolver (with ashtakavarga bindus)
# ------------------------------------------------------------------

def _get_transit_hits_with_bindus(
    natal: NatalChart,
    start: date,
    end: date,
    wrapper: SwissEphWrapper,
) -> list[TransitHit]:
    analyzer = TransitAnalyzer()
    ashtaka = AshtakavargaCalculator()
    hits = analyzer.get_transit_hits(natal, start, end, wrapper)
    for hit in hits:
        try:
            bav, _ = ashtaka.get_bindus_for_transit(
                natal, hit.transiting_planet, hit.transit_house
            )
        except Exception:
            bav = 0
        hit.ashtakavarga_bindus = bav
    return hits


# ------------------------------------------------------------------
# Serializers
# ------------------------------------------------------------------

def _window_to_dict(w: ConflictWindow) -> dict[str, Any]:
    return {
        "start": w.start.isoformat(),
        "end": w.end.isoformat(),
        "peak_date": w.peak_date.isoformat(),
        "conflict_score": round(w.conflict_score, 2),
        "severity": w.severity,
        "primary_signals": w.primary_signals,
        "kp_confirmation": {
            "confirmed": w.kp_confirmation.confirmed,
            "sublord_note": w.kp_confirmation.sublord_note,
        },
        "explanation": w.explanation,
    }


def _quiet_to_dict(q: QuietPeriod) -> dict[str, Any]:
    return {
        "start": q.start.isoformat(),
        "end": q.end.isoformat(),
        "note": q.note,
    }


# ------------------------------------------------------------------
# Handler
# ------------------------------------------------------------------

async def handle_score_conflict_probability(
    chart_id_1: str,
    chart_id_2: str,
    start_date: str,
    end_date: str,
    cache: ChartCache,
    wrapper: SwissEphWrapper,
    weights: WeightsConfig,
) -> dict[str, Any]:
    """MCP tool handler for score_conflict_probability."""
    try:
        inp = ConflictScoreInput(
            chart_id_1=chart_id_1,
            chart_id_2=chart_id_2,
            start_date=start_date,
            end_date=end_date,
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
    kp1: Optional[KPChart] = entry1.get("kp")
    kp2: Optional[KPChart] = entry2.get("kp")

    start = date.fromisoformat(inp.start_date)
    end = date.fromisoformat(inp.end_date)

    # Dasha periods for both charts
    dasha = VimshottariDasha()
    moon1 = natal1.planets.get("Moon")
    moon2 = natal2.planets.get("Moon")

    periods_1: list[DashaPeriod] = (
        dasha.get_dasha_periods(moon1, natal1.dob, start, end)
        if moon1 else []
    )
    periods_2: list[DashaPeriod] = (
        dasha.get_dasha_periods(moon2, natal2.dob, start, end)
        if moon2 else []
    )

    # Transit hits for both charts — run concurrently in thread pool
    # (pyswisseph is C-level and releases the GIL, so threads actually parallelise)
    loop = asyncio.get_event_loop()
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = loop.run_in_executor(pool, _get_transit_hits_with_bindus, natal1, start, end, wrapper)
        f2 = loop.run_in_executor(pool, _get_transit_hits_with_bindus, natal2, start, end, wrapper)
        hits_1, hits_2 = await asyncio.gather(f1, f2)

    # Synastry
    synastry_analyzer = SynastryAnalyzer()
    synastry_report: SynastryReport = synastry_analyzer.analyze(natal1, natal2)

    # KP confirmation for each chart
    kp_conf_1 = _build_kp_confirmation(kp1, natal1)
    kp_conf_2 = _build_kp_confirmation(kp2, natal2)

    # Score and rank
    ranker = ConflictRanker(weights)
    conflict_windows, quiet_periods = ranker.rank(
        chart1=natal1,
        chart2=natal2,
        dasha_periods_1=periods_1,
        dasha_periods_2=periods_2,
        transit_hits_1=hits_1,
        transit_hits_2=hits_2,
        synastry_report=synastry_report,
        kp_confirmation_1=kp_conf_1,
        kp_confirmation_2=kp_conf_2,
        start_date=start,
        end_date=end,
    )

    # Determine confidence and caveat
    bt1 = natal1.birth_time_provided
    bt2 = natal2.birth_time_provided
    if bt1 and bt2:
        confidence = "high"
        birth_time_caveat = None
    else:
        confidence = "reduced"
        missing = []
        if not bt1:
            missing.append(natal1.name)
        if not bt2:
            missing.append(natal2.name)
        birth_time_caveat = (
            f"Birth time not provided for {', '.join(missing)}. "
            "Ascendant-dependent signals (Ascendant transits, 7th house transits, KP analysis) "
            "were skipped. Scores are based on Moon sign, dasha, and synastry only."
        )

    return {
        "couple": [natal1.name, natal2.name],
        "analysis_window": {
            "start": start.isoformat(),
            "end": end.isoformat(),
        },
        "conflict_windows": [_window_to_dict(w) for w in conflict_windows],
        "quiet_periods": [_quiet_to_dict(q) for q in quiet_periods],
        "confidence": confidence,
        "birth_time_caveat": birth_time_caveat,
    }
