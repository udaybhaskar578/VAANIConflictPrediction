"""Tool: get_transit_stress — malefic transit hits for a given date range."""
from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, field_validator

from ephemeris.swisseph_wrapper import SwissEphWrapper
from vedic_engine.parashari.ashtakavarga import AshtakavargaCalculator
from vedic_engine.parashari.models import NatalChart, TransitHit
from vedic_engine.parashari.transits import TransitAnalyzer

from mcp_server.cache import ChartCache, ChartNotFoundError


class TransitStressInput(BaseModel):
    chart_id: str
    start_date: str  # YYYY-MM-DD
    end_date: str  # YYYY-MM-DD

    @field_validator("start_date", "end_date")
    @classmethod
    def validate_date(cls, v: str) -> str:
        date.fromisoformat(v)
        return v


def _hit_to_dict(hit: TransitHit, bav_bindus: int) -> dict[str, Any]:
    return {
        "date": hit.date.isoformat(),
        "transiting_planet": hit.transiting_planet,
        "natal_point": hit.natal_point,
        "transit_house": hit.transit_house,
        "aspect_type": hit.aspect_type,
        "ashtakavarga_bindus": bav_bindus,
        "stress_score": round(hit.stress_score, 2),
        "note": hit.note,
    }


async def handle_get_transit_stress(
    chart_id: str,
    start_date: str,
    end_date: str,
    cache: ChartCache,
    wrapper: SwissEphWrapper,
) -> dict[str, Any]:
    """MCP tool handler for get_transit_stress."""
    try:
        inp = TransitStressInput(
            chart_id=chart_id, start_date=start_date, end_date=end_date
        )
    except Exception as exc:
        return {"error": f"Invalid input: {exc}"}

    try:
        entry = cache.get(inp.chart_id)
    except ChartNotFoundError as exc:
        return {"error": str(exc), "chart_id": inp.chart_id}

    natal: NatalChart = entry["parashari"]
    start = date.fromisoformat(inp.start_date)
    end = date.fromisoformat(inp.end_date)

    analyzer = TransitAnalyzer()
    ashtaka = AshtakavargaCalculator()

    hits = analyzer.get_transit_hits(natal, start, end, wrapper)

    hit_dicts: list[dict[str, Any]] = []
    for hit in hits:
        try:
            bav_bindus, _ = ashtaka.get_bindus_for_transit(
                natal, hit.transiting_planet, hit.transit_house
            )
        except Exception:
            bav_bindus = 0
        # Mutate the hit model to carry the resolved bindus back to the ranker
        hit.ashtakavarga_bindus = bav_bindus
        hit_dicts.append(_hit_to_dict(hit, bav_bindus))

    return {
        "chart_id": inp.chart_id,
        "name": natal.name,
        "transit_hits": hit_dicts,
    }
