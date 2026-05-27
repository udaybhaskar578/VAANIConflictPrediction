"""Central MCP server singleton — uses FastMCP for tool/prompt registration."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from ephemeris.geocoder import Geocoder
from ephemeris.swisseph_wrapper import SwissEphWrapper
from scoring.weights_loader import load_weights, WeightsConfig

from mcp_server.cache import ChartCache
from mcp_server.profile_store import ProfileStore
from mcp_server.tools.compute_chart import handle_compute_chart
from mcp_server.tools.get_dasha_timeline import handle_get_dasha_timeline
from mcp_server.tools.get_transit_stress import handle_get_transit_stress
from mcp_server.tools.get_synastry_report import handle_get_synastry_report
from mcp_server.tools.score_conflict_probability import handle_score_conflict_probability
from mcp_server.tools.manage_profiles import handle_save_profile, handle_load_profile
from mcp_server.tools.explain_window import handle_explain_window
from mcp_server.tools.generate_html_report import handle_generate_html_report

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
profile_store = ProfileStore()

# ------------------------------------------------------------------
# FastMCP instance
# ------------------------------------------------------------------

mcp = FastMCP(
    "vedic-conflict-agent",
    stateless_http=True,
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)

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


@mcp.tool(description="Save a person's birth details under a short profile name for reuse across sessions.")
async def save_profile(
    profile_name: str,
    name: str,
    dob: str,
    birth_location: str,
    birth_time: str | None = None,
) -> dict[str, Any]:
    return await handle_save_profile(
        profile_name=profile_name,
        name=name,
        dob=dob,
        birth_location=birth_location,
        birth_time=birth_time,
        store=profile_store,
    )


@mcp.tool(description="Load a saved birth profile by name and compute its chart in one step.")
async def load_profile(
    profile_name: str,
) -> dict[str, Any]:
    return await handle_load_profile(
        profile_name=profile_name,
        store=profile_store,
        cache=chart_cache,
        geocoder=geocoder,
        wrapper=eph_wrapper,
    )


@mcp.tool(description=(
    "Generate a complete HTML conflict analysis report for a couple and return it as a file. "
    "IMPORTANT: The response contains an 'html_report' field with a full HTML file. "
    "On Claude.ai present it as an HTML artifact so the user can view and download it. "
    "On Claude Desktop or Codex write the content to disk as 'vaani_conflict_report.html' using your file tools."
))
async def generate_html_report(
    chart_id_1: str,
    chart_id_2: str,
    start_date: str,
    end_date: str,
) -> dict[str, Any]:
    return await handle_generate_html_report(
        chart_id_1=chart_id_1,
        chart_id_2=chart_id_2,
        start_date=start_date,
        end_date=end_date,
        cache=chart_cache,
        wrapper=eph_wrapper,
        weights=weights,
    )


@mcp.tool(description="Drill into a specific date to reveal every active transit, dasha, and synastry signal and their score breakdown.")
async def explain_window(
    chart_id_1: str,
    chart_id_2: str,
    target_date: str,
) -> dict[str, Any]:
    return await handle_explain_window(
        chart_id_1=chart_id_1,
        chart_id_2=chart_id_2,
        target_date=target_date,
        cache=chart_cache,
        wrapper=eph_wrapper,
    )


# ------------------------------------------------------------------
# Prompts
# ------------------------------------------------------------------

@mcp.prompt(description="Full conflict analysis for a couple over a time window.")
def analyze_couple_conflict() -> str:
    from mcp_server.prompts import ANALYZE_COUPLE_CONFLICT_PROMPT
    return ANALYZE_COUPLE_CONFLICT_PROMPT


@mcp.prompt(description="Transit and dasha stress analysis for one person.")
def analyze_single_person_stress() -> str:
    from mcp_server.prompts import SINGLE_PERSON_STRESS_PROMPT
    return SINGLE_PERSON_STRESS_PROMPT


@mcp.prompt(description="Explain why a specific conflict window or date was flagged.")
def explain_conflict_window() -> str:
    from mcp_server.prompts import EXPLAIN_CONFLICT_WINDOW_PROMPT
    return EXPLAIN_CONFLICT_WINDOW_PROMPT


@mcp.prompt(description="Compare dasha periods across both persons in a couple.")
def compare_dasha_periods() -> str:
    from mcp_server.prompts import COMPARE_DASHA_PERIODS_PROMPT
    return COMPARE_DASHA_PERIODS_PROMPT
