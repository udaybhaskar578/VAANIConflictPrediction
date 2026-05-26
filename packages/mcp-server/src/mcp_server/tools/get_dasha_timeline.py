"""Tool: get_dasha_timeline — Vimshottari dasha/antardasha periods for a date range."""
from __future__ import annotations

from datetime import date
from typing import Any, Optional

from pydantic import BaseModel, field_validator

from vedic_engine.parashari.dasha import VimshottariDasha
from vedic_engine.parashari.models import DashaPeriod, NatalChart

from mcp_server.cache import ChartCache, ChartNotFoundError


class DashaTimelineInput(BaseModel):
    chart_id: str
    start_date: str  # YYYY-MM-DD
    end_date: str  # YYYY-MM-DD

    @field_validator("start_date", "end_date")
    @classmethod
    def validate_date(cls, v: str) -> str:
        date.fromisoformat(v)
        return v


def _period_to_dict(period: DashaPeriod) -> dict[str, Any]:
    return {
        "dasha_lord": period.dasha_lord,
        "antardasha_lord": period.antardasha_lord,
        "start": period.start.isoformat(),
        "end": period.end.isoformat(),
        "conflict_tendency": period.conflict_tendency,
        "notes": period.notes,
    }


async def handle_get_dasha_timeline(
    chart_id: str,
    start_date: str,
    end_date: str,
    cache: ChartCache,
) -> dict[str, Any]:
    """MCP tool handler for get_dasha_timeline."""
    try:
        inp = DashaTimelineInput(
            chart_id=chart_id, start_date=start_date, end_date=end_date
        )
    except Exception as exc:
        return {"error": f"Invalid input: {exc}"}

    try:
        entry = cache.get(inp.chart_id)
    except ChartNotFoundError as exc:
        return {"error": str(exc), "chart_id": inp.chart_id}

    natal: NatalChart = entry["parashari"]
    moon_pos = natal.planets.get("Moon")
    if moon_pos is None:
        return {"error": "Moon position unavailable in cached chart.", "chart_id": inp.chart_id}

    start = date.fromisoformat(inp.start_date)
    end = date.fromisoformat(inp.end_date)

    dasha = VimshottariDasha()
    periods = dasha.get_dasha_periods(moon_pos, natal.dob, start, end)

    return {
        "chart_id": inp.chart_id,
        "name": natal.name,
        "periods": [_period_to_dict(p) for p in periods],
    }
