"""Tool: generate_html_report — full couple conflict analysis rendered as a downloadable HTML file.

Returns the complete HTML as a string under 'html_report'. The LLM client should:
  - On Claude.ai: present it as an HTML artifact (user can download from the artifact panel)
  - On Claude Desktop / Codex: write it to disk as 'vaani_conflict_report.html'
"""
from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, field_validator

from ephemeris.swisseph_wrapper import SwissEphWrapper
from scoring.conflict_ranker import ConflictRanker
from scoring.models import KPConfirmation
from scoring.weights_loader import WeightsConfig
from vedic_engine.kp.models import KPChart
from vedic_engine.parashari.dasha import VimshottariDasha
from vedic_engine.parashari.models import NatalChart, DashaPeriod
from vedic_engine.parashari.synastry import SynastryAnalyzer

from mcp_server.cache import ChartCache, ChartNotFoundError
from mcp_server.tools.score_conflict_probability import (
    _build_kp_confirmation,
    _get_transit_hits_with_bindus,
)

_TEMPLATE_PATH = Path(__file__).parent.parent / "report_template.html"


class HtmlReportInput(BaseModel):
    chart_id_1: str
    chart_id_2: str
    start_date: str
    end_date: str

    @field_validator("start_date", "end_date")
    @classmethod
    def validate_date(cls, v: str) -> str:
        date.fromisoformat(v)
        return v


def _planet_data(natal: NatalChart) -> dict[str, Any]:
    result = {}
    for name, pos in natal.planets.items():
        result[name] = {
            "longitude": round(pos.longitude, 2),
            "sign": pos.sign,
            "degree": round(pos.degree_in_sign, 2),
            "nakshatra": pos.nakshatra,
            "pada": pos.nakshatra_pada,
            "retrograde": pos.retrograde,
            "house": natal.planet_to_house.get(name, 0),
        }
    return result


def _natal_to_dict(
    natal: NatalChart,
    kp_conf: KPConfirmation,
    dasha_lord: str,
    antardasha_lord: str,
) -> dict[str, Any]:
    return {
        "name": natal.name,
        "dob": natal.dob.isoformat(),
        "ascendant_sign": natal.ascendant_sign,
        "moon_sign": natal.moon_sign,
        "sun_sign": natal.sun_sign,
        "current_dasha_lord": dasha_lord,
        "current_antardasha_lord": antardasha_lord,
        "planets": _planet_data(natal),
        "houses": {
            c.house: {"sign": c.sign, "longitude": round(c.longitude, 2)}
            for c in natal.houses
        },
        "house_lord": {str(k): v for k, v in natal.house_lord.items()},
        "kp_confirmed": kp_conf.confirmed,
        "kp_note": kp_conf.sublord_note,
    }


def _get_dasha_today(natal: NatalChart) -> tuple[str, str]:
    dasha = VimshottariDasha()
    moon = natal.planets.get("Moon")
    if not moon:
        return "Unknown", "Unknown"
    today = date.today()
    periods = dasha.get_dasha_periods(moon, natal.dob, today, today)
    if periods:
        return periods[0].dasha_lord, periods[0].antardasha_lord
    return "Unknown", "Unknown"


async def handle_generate_html_report(
    chart_id_1: str,
    chart_id_2: str,
    start_date: str,
    end_date: str,
    cache: ChartCache,
    wrapper: SwissEphWrapper,
    weights: WeightsConfig,
) -> dict[str, Any]:
    try:
        inp = HtmlReportInput(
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

    # Dasha periods for the analysis window
    dasha = VimshottariDasha()
    moon1 = natal1.planets.get("Moon")
    moon2 = natal2.planets.get("Moon")

    periods_1: list[DashaPeriod] = (
        dasha.get_dasha_periods(moon1, natal1.dob, start, end) if moon1 else []
    )
    periods_2: list[DashaPeriod] = (
        dasha.get_dasha_periods(moon2, natal2.dob, start, end) if moon2 else []
    )

    # Current dasha lords for the report header
    dasha_lord1, antardasha_lord1 = _get_dasha_today(natal1)
    dasha_lord2, antardasha_lord2 = _get_dasha_today(natal2)

    # Transit hits — run both charts concurrently
    loop = asyncio.get_event_loop()
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = loop.run_in_executor(pool, _get_transit_hits_with_bindus, natal1, start, end, wrapper)
        f2 = loop.run_in_executor(pool, _get_transit_hits_with_bindus, natal2, start, end, wrapper)
        hits_1, hits_2 = await asyncio.gather(f1, f2)

    # Synastry (static, date-independent)
    synastry_report = SynastryAnalyzer().analyze(natal1, natal2)

    # KP confirmations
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

    # Build the full DATA dict that the report template expects
    output = {
        "person1": _natal_to_dict(natal1, kp_conf_1, dasha_lord1, antardasha_lord1),
        "person2": _natal_to_dict(natal2, kp_conf_2, dasha_lord2, antardasha_lord2),
        "analysis_window": {"start": start.isoformat(), "end": end.isoformat()},
        "synastry": {
            "overall_tension": round(synastry_report.overall_synastry_tension, 2),
            "dominant_theme": synastry_report.dominant_theme,
            "tensions": [
                {
                    "p1_planet": t.person_1_planet,
                    "p2_point": t.person_2_point,
                    "aspect": t.aspect,
                    "orb": round(t.orb_degrees, 2),
                    "score": round(t.tension_score, 2),
                    "note": t.note,
                }
                for t in sorted(
                    synastry_report.synastry_tensions,
                    key=lambda x: -x.tension_score,
                )[:6]
            ],
        },
        "conflict_windows": [
            {
                "start": w.start.isoformat(),
                "end": w.end.isoformat(),
                "peak_date": w.peak_date.isoformat(),
                "score": round(w.conflict_score, 2),
                "severity": w.severity,
                "signals": w.primary_signals[:4],
                "kp_confirmed": w.kp_confirmation.confirmed,
                "explanation": w.explanation,
            }
            for w in conflict_windows
        ],
        "quiet_periods": [
            {"start": q.start.isoformat(), "end": q.end.isoformat(), "note": q.note}
            for q in quiet_periods
        ],
    }

    # Load the bundled template and inject the data
    if not _TEMPLATE_PATH.exists():
        return {"error": "Report template (report_template.html) not found in server package."}

    template = _TEMPLATE_PATH.read_text(encoding="utf-8")
    report_json = json.dumps(output, indent=2, ensure_ascii=False)
    html = template.replace("%%REPORT_DATA%%", report_json)

    return {
        "filename": "vaani_conflict_report.html",
        "html_report": html,
        "summary": {
            "couple": [natal1.name, natal2.name],
            "conflict_windows": len(conflict_windows),
            "quiet_periods": len(quiet_periods),
            "synastry_tension": round(synastry_report.overall_synastry_tension, 2),
        },
        "instruction": (
            "The 'html_report' field contains a complete self-contained HTML file. "
            "Save it as 'vaani_conflict_report.html' so the user can open it in their browser. "
            "On Claude.ai present it as an HTML artifact — the user can then download it from the artifact panel. "
            "On Claude Desktop or Codex write it to disk using your file tools."
        ),
    }
