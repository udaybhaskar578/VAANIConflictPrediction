"""Central MCP server singleton — uses FastMCP for tool/prompt registration."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml
from mcp.server.fastmcp import FastMCP

from ephemeris.geocoder import Geocoder
from ephemeris.swisseph_wrapper import SwissEphWrapper
from scoring.weights_loader import load_weights, WeightsConfig

from mcp_server.cache import ChartCache
from mcp_server.tools.compute_chart import handle_compute_chart
from mcp_server.tools.get_dasha_timeline import handle_get_dasha_timeline
from mcp_server.tools.get_transit_stress import handle_get_transit_stress
from mcp_server.tools.get_synastry_report import handle_get_synastry_report
from mcp_server.tools.score_conflict_probability import handle_score_conflict_probability

log = logging.getLogger(__name__)


def _find_server_yaml() -> Path:
    current = Path(__file__).resolve()
    for parent in current.parents:
        candidate = parent / "config" / "server.yaml"
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"config/server.yaml not found walking up from {__file__}")


def _load_server_config() -> dict[str, Any]:
    try:
        with _find_server_yaml().open("r") as fh:
            return yaml.safe_load(fh) or {}
    except FileNotFoundError:
        log.warning("config/server.yaml not found; using defaults.")
        return {}


# ------------------------------------------------------------------
# Shared resources (initialised once at import)
# ------------------------------------------------------------------

_cfg = _load_server_config()
_cache_cfg: dict[str, Any] = _cfg.get("cache", {})

chart_cache = ChartCache(
    ttl_seconds=int(_cache_cfg.get("ttl_seconds", 3600)),
    max_entries=int(_cache_cfg.get("max_entries", 500)),
)
eph_wrapper = SwissEphWrapper()
geocoder = Geocoder()
weights: WeightsConfig = load_weights()

# ------------------------------------------------------------------
# FastMCP instance
# ------------------------------------------------------------------

mcp = FastMCP("vedic-conflict-agent")

# Keep a reference to the underlying low-level server for transport wiring
server = mcp._mcp_server


# ------------------------------------------------------------------
# Tools
# ------------------------------------------------------------------

@mcp.tool(description="Compute a Vedic natal chart for one person and cache it. Returns chart_id.")
async def compute_chart(
    name: str,
    dob: str,
    birth_location: str,
    birth_time: str | None = None,
) -> dict[str, Any]:
    return await handle_compute_chart(
        name=name,
        dob=dob,
        birth_time=birth_time,
        birth_location=birth_location,
        cache=chart_cache,
        geocoder=geocoder,
        wrapper=eph_wrapper,
    )


@mcp.tool(description="Return Vimshottari dasha/antardasha periods for a chart over a date range.")
async def get_dasha_timeline(
    chart_id: str,
    start_date: str,
    end_date: str,
) -> dict[str, Any]:
    return await handle_get_dasha_timeline(
        chart_id=chart_id,
        start_date=start_date,
        end_date=end_date,
        cache=chart_cache,
    )


@mcp.tool(description="Identify malefic transit hits on sensitive natal points for a date range.")
async def get_transit_stress(
    chart_id: str,
    start_date: str,
    end_date: str,
) -> dict[str, Any]:
    return await handle_get_transit_stress(
        chart_id=chart_id,
        start_date=start_date,
        end_date=end_date,
        cache=chart_cache,
        wrapper=eph_wrapper,
    )


@mcp.tool(description="Analyze cross-chart tension between two natal charts (static, no date range needed).")
async def get_synastry_report(
    chart_id_1: str,
    chart_id_2: str,
) -> dict[str, Any]:
    return await handle_get_synastry_report(
        chart_id_1=chart_id_1,
        chart_id_2=chart_id_2,
        cache=chart_cache,
    )


@mcp.tool(description="Combine all signals and return ranked conflict windows for a couple over a date range.")
async def score_conflict_probability(
    chart_id_1: str,
    chart_id_2: str,
    start_date: str,
    end_date: str,
) -> dict[str, Any]:
    return await handle_score_conflict_probability(
        chart_id_1=chart_id_1,
        chart_id_2=chart_id_2,
        start_date=start_date,
        end_date=end_date,
        cache=chart_cache,
        wrapper=eph_wrapper,
        weights=weights,
    )


# ------------------------------------------------------------------
# Prompts
# ------------------------------------------------------------------

@mcp.prompt(description="Full conflict analysis for a couple over a time window.")
def analyze_couple_conflict() -> str:
    return (
        "You are a Vedic astrology conflict timing analyst with expertise in both Parashari and KP systems.\n\n"
        "To analyze conflict windows for a couple, always follow this sequence:\n"
        "1. Call compute_chart for Person 1\n"
        "2. Call compute_chart for Person 2\n"
        "3. Call get_synastry_report with both chart_ids\n"
        "4. Call score_conflict_probability with both chart_ids and the requested date range\n"
        "5. Present results leading with the highest-scored conflict windows\n\n"
        "Required: name, DOB (YYYY-MM-DD), birth time (HH:MM), birth city/country for each person, "
        "and the analysis date range."
    )


@mcp.prompt(description="Transit and dasha stress analysis for one person.")
def analyze_single_person_stress() -> str:
    return (
        "You are a Vedic astrology transit and dasha analyst.\n\n"
        "To analyze stress periods for one person:\n"
        "1. Call compute_chart\n"
        "2. Call get_dasha_timeline for the requested date range\n"
        "3. Call get_transit_stress for the same date range\n"
        "4. Synthesize both — highlight dates where dasha and transit signals are simultaneously active.\n\n"
        "Required: name, DOB, birth time, birth location, date range."
    )


@mcp.prompt(description="Explain why a specific conflict window was flagged.")
def explain_conflict_window() -> str:
    return (
        "You are a Vedic astrology analyst. The user wants to understand why a specific date was flagged.\n\n"
        "1. Identify which signals were active on the peak date\n"
        "2. Explain each signal in plain language — planet, what it transits, why that creates friction\n"
        "3. Explain the dasha context\n"
        "4. If KP confirmed, explain what the 7th cusp sublord signifies\n\n"
        "Required: chart_ids for both persons and the specific date or window to explain."
    )


@mcp.prompt(description="Compare dasha periods across both persons in a couple.")
def compare_dasha_periods() -> str:
    return (
        "You are a Vedic astrology dasha analyst comparing planetary period timelines for two people.\n\n"
        "1. Run compute_chart for both persons if chart_ids not available\n"
        "2. Run get_dasha_timeline for both persons over the requested date range\n"
        "3. Identify windows where both persons simultaneously run difficult dasha combinations\n"
        "4. Flag overlapping stress periods as highest-risk windows\n\n"
        "Required: both persons' details and the date range."
    )
