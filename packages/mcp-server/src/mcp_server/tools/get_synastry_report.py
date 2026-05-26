"""Tool: get_synastry_report — cross-chart tension analysis for two natal charts."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from vedic_engine.parashari.models import NatalChart
from vedic_engine.parashari.synastry import SynastryAnalyzer, SynastryReport, SynastryTension

from mcp_server.cache import ChartCache, ChartNotFoundError


class SynastryInput(BaseModel):
    chart_id_1: str
    chart_id_2: str


def _tension_to_dict(t: SynastryTension) -> dict[str, Any]:
    return {
        "person_1_planet": t.person_1_planet,
        "person_2_point": t.person_2_point,
        "aspect": t.aspect,
        "orb_degrees": t.orb_degrees,
        "tension_score": t.tension_score,
        "note": t.note,
    }


def _report_to_dict(report: SynastryReport) -> dict[str, Any]:
    return {
        "synastry_tensions": [_tension_to_dict(t) for t in report.synastry_tensions],
        "overall_synastry_tension": report.overall_synastry_tension,
        "dominant_theme": report.dominant_theme,
    }


async def handle_get_synastry_report(
    chart_id_1: str,
    chart_id_2: str,
    cache: ChartCache,
) -> dict[str, Any]:
    """MCP tool handler for get_synastry_report."""
    try:
        inp = SynastryInput(chart_id_1=chart_id_1, chart_id_2=chart_id_2)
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

    analyzer = SynastryAnalyzer()
    report = analyzer.analyze(natal1, natal2)

    return _report_to_dict(report)
