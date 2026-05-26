# CLAUDE.md — Vedic Conflict Agent MCP Server

## Project Overview

This is a **Vedic astrology conflict prediction MCP server** that analyzes when a couple is likely to experience conflict within a given time window. It supports both **Parashari** and **KP (Krishnamurti Paddhati)** systems, exposes tools via the MCP protocol, and is designed to be connected to any LLM (Claude, GPT-4, Ollama, etc.).

The server performs no LLM reasoning over raw astrological signals — all domain logic (dasha calculation, transit scoring, synastry analysis, KP sublord chain) lives in the server. The LLM orchestrates tool calls and presents results.

---

## Architecture Decisions (Do Not Deviate)

### Astrological Systems
- **Parashari**: Lahiri ayanamsa, whole sign house system, classical Brihat Parasara Hora Shastra rules
- **KP**: KP ayanamsa (Krishnamurti), Placidus house cusps, sublord chain theory (Sign lord → Star lord → Sub lord)
- Both systems share the ephemeris layer but diverge completely at interpretation

### Signal Set for Conflict Prediction
1. **Transits** — malefic planets (Saturn, Mars, Rahu, Ketu, Sun) transiting natal Moon, Ascendant, 7th house lord, and their dispositors
2. **Dasha/Antardasha** — running planetary periods; mutual hostility between period lords across both charts
3. **Synastry** — cross-chart afflictions: one person's malefics aspecting the other's natal Moon, Venus, 7th house cusp
4. **Ashtakavarga** — transit strength modifier (bindus in transit house reduce or amplify conflict score)
5. **KP Sublord chain** — 7th house sublord and its significators for conflict timing precision

### Scoring System
- **Weighted matrix** stored in `config/weights.yaml` — do not hardcode weights in Python
- Signals stack additively into a 0–100 conflict score per day
- Output includes ranked conflict windows + embedded signal provenance (which signals triggered which score)
- Weights are configurable without code changes

### State Management
- Server is **stateful** with an in-memory cache keyed by `chart_id` (UUID4)
- Cache TTL: 3600 seconds (1 hour)
- Tool signatures pass `chart_id` strings, never raw chart objects
- Chart objects stored server-side; LLM context window stays lean

### Transport
- **Dual transport**: stdio (local/Claude Code/Ollama) + HTTP/SSE (production/Claude.ai)
- Use the official `mcp` Python SDK for both transports
- FastAPI for the HTTP/SSE layer
- Transport is a config flag in `config/server.yaml`, not a code branch

### Deployment Targets
- **Dev**: local Mac M2 (Apple Silicon), stdio transport, Ollama or Claude Code
- **Prod**: AWS (EC2 t3.small or Lambda with container image), HTTP/SSE transport

---

## Repository Structure

```
vedic-conflict-agent/
├── CLAUDE.md                          ← this file
├── README.md
├── pyproject.toml                     ← root project config, workspace definition
├── config/
│   ├── weights.yaml                   ← conflict signal weights (Parashari + KP)
│   └── server.yaml                    ← transport mode, cache TTL, ayanamsa overrides
├── packages/
│   ├── ephemeris/                     ← Swiss Ephemeris wrapper (shared by both systems)
│   │   ├── pyproject.toml
│   │   ├── src/ephemeris/
│   │   │   ├── __init__.py
│   │   │   ├── swisseph_wrapper.py    ← raw planet positions, house cusps
│   │   │   ├── ayanamsa.py            ← Lahiri + KP ayanamsa constants and selectors
│   │   │   ├── geocoder.py            ← birth location → lat/lon via geopy
│   │   │   └── models.py              ← PlanetPosition, HouseCusp, ChartInput dataclasses
│   │   └── tests/
│   │       └── test_swisseph.py
│   │
│   ├── vedic-engine/                  ← Vedic logic layer (Parashari + KP paths)
│   │   ├── pyproject.toml
│   │   ├── src/vedic_engine/
│   │   │   ├── __init__.py
│   │   │   ├── parashari/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── dasha.py           ← Vimshottari dasha/antardasha calculator
│   │   │   │   ├── transits.py        ← malefic transit detector, house transit mapper
│   │   │   │   ├── synastry.py        ← cross-chart aspect and conjunction analyzer
│   │   │   │   ├── ashtakavarga.py    ← bindu table calculator and transit modifier
│   │   │   │   └── models.py          ← NatalChart, DashaPeriod, TransitHit dataclasses
│   │   │   └── kp/
│   │   │       ├── __init__.py
│   │   │       ├── placidus.py        ← Placidus cusp calculator via pyswisseph
│   │   │       ├── sublord_chain.py   ← Star lord + Sub lord lookup from KP tables
│   │   │       ├── significators.py   ← house significator builder for conflict houses (2,7,11)
│   │   │       └── models.py          ← KPChart, SublordChain, Significator dataclasses
│   │   └── tests/
│   │       ├── test_dasha.py
│   │       ├── test_transits.py
│   │       ├── test_synastry.py
│   │       ├── test_ashtakavarga.py
│   │       ├── test_placidus.py
│   │       └── test_sublord_chain.py
│   │
│   ├── scoring/                       ← Conflict scoring engine
│   │   ├── pyproject.toml
│   │   ├── src/scoring/
│   │   │   ├── __init__.py
│   │   │   ├── weights_loader.py      ← loads and validates config/weights.yaml
│   │   │   ├── conflict_ranker.py     ← scores each day in window, ranks conflict periods
│   │   │   ├── provenance_builder.py  ← attaches signal explanations to each scored window
│   │   │   └── models.py              ← ConflictWindow, SignalHit, ScoredDay dataclasses
│   │   └── tests/
│   │       └── test_scoring.py
│   │
│   └── mcp-server/                    ← MCP server layer
│       ├── pyproject.toml
│       ├── src/mcp_server/
│       │   ├── __init__.py
│       │   ├── cache.py               ← in-memory chart cache, UUID keying, TTL eviction
│       │   ├── session.py             ← session lifecycle, chart_id registry
│       │   ├── tools/
│       │   │   ├── __init__.py
│       │   │   ├── compute_chart.py           ← Tool: compute_chart
│       │   │   ├── get_dasha_timeline.py      ← Tool: get_dasha_timeline
│       │   │   ├── get_transit_stress.py      ← Tool: get_transit_stress
│       │   │   ├── get_synastry_report.py     ← Tool: get_synastry_report
│       │   │   └── score_conflict_probability.py ← Tool: score_conflict_probability
│       │   └── transport/
│       │       ├── stdio_server.py     ← stdio transport entrypoint
│       │       └── http_server.py     ← FastAPI + SSE transport entrypoint
│       └── tests/
│           └── test_tools.py
└── tests/
    └── integration/
        └── test_full_pipeline.py      ← end-to-end: inputs → conflict windows
```

---

## MCP Tools Specification

All tools are registered with the MCP Python SDK. Tool names, input schemas, and return shapes are fixed — do not rename or restructure without updating this file.

### `compute_chart`

**Purpose**: Compute natal chart for one person. Stores result in cache. Returns a `chart_id`.

**Input**:
```json
{
  "name": "string",
  "dob": "YYYY-MM-DD",
  "birth_time": "HH:MM",
  "birth_location": "City, Country"
}
```

**Output**:
```json
{
  "chart_id": "uuid4-string",
  "name": "string",
  "ascendant": "Aries",
  "moon_sign": "Scorpio",
  "sun_sign": "Capricorn",
  "current_dasha_lord": "Saturn",
  "current_antardasha_lord": "Mercury",
  "system": "parashari+kp",
  "computed_at": "ISO8601 timestamp",
  "birth_time_provided": true
}
```

**Notes**:
- Geocode `birth_location` to lat/lon using `geopy` with `Nominatim`
- Compute both Parashari (Lahiri) and KP chart in a single call, store both in cache under the same `chart_id`
- If `birth_time` is null or empty, set `birth_time_provided: false`, skip Ascendant computation, flag all Ascendant-dependent signals as unavailable downstream

---

### `get_dasha_timeline`

**Purpose**: Return active Vimshottari dasha and antardasha periods for a person within a date range.

**Input**:
```json
{
  "chart_id": "uuid4-string",
  "start_date": "YYYY-MM-DD",
  "end_date": "YYYY-MM-DD"
}
```

**Output**:
```json
{
  "chart_id": "uuid4-string",
  "name": "string",
  "periods": [
    {
      "dasha_lord": "Saturn",
      "antardasha_lord": "Mercury",
      "start": "YYYY-MM-DD",
      "end": "YYYY-MM-DD",
      "conflict_tendency": "moderate",
      "notes": "Saturn-Mercury: Saturn is 6th lord, Mercury rules 3rd and 12th — moderate tension"
    }
  ]
}
```

**Notes**:
- Conflict tendency is derived from the weights matrix, not LLM reasoning
- `notes` field is generated from the classical interpretation rules encoded in `weights.yaml`

---

### `get_transit_stress`

**Purpose**: Identify days where malefic transits hit sensitive natal points for a given person within a date range.

**Input**:
```json
{
  "chart_id": "uuid4-string",
  "start_date": "YYYY-MM-DD",
  "end_date": "YYYY-MM-DD"
}
```

**Output**:
```json
{
  "chart_id": "uuid4-string",
  "name": "string",
  "transit_hits": [
    {
      "date": "YYYY-MM-DD",
      "transiting_planet": "Mars",
      "natal_point": "Moon",
      "transit_house": 8,
      "aspect_type": "conjunction",
      "ashtakavarga_bindus": 2,
      "stress_score": 18,
      "note": "Mars conjunct natal Moon in 8th — low bindus amplify malefic effect"
    }
  ]
}
```

**Notes**:
- Malefic planets: Saturn, Mars, Rahu, Ketu, Sun (context-dependent)
- Sensitive natal points: Moon, Ascendant, 7th house lord, Venus
- Ashtakavarga bindus (0–8) act as a modifier: bindus < 4 amplify malefic effect, bindus > 4 dampen it
- Stress score per hit is pulled from `weights.yaml`

---

### `get_synastry_report`

**Purpose**: Analyze cross-chart tension points between two people's natal charts.

**Input**:
```json
{
  "chart_id_1": "uuid4-string",
  "chart_id_2": "uuid4-string"
}
```

**Output**:
```json
{
  "synastry_tensions": [
    {
      "person_1_planet": "Mars",
      "person_2_point": "Moon",
      "aspect": "opposition",
      "orb_degrees": 2.3,
      "tension_score": 22,
      "note": "P1 Mars opposing P2 natal Moon — classic conflict trigger in synastry"
    }
  ],
  "overall_synastry_tension": 61,
  "dominant_theme": "Mars-Moon friction — reactive, emotionally charged conflict pattern"
}
```

**Notes**:
- This tool is **not date-range dependent** — synastry is a static natal comparison
- Aspects to check: conjunction (0°), opposition (180°), square (90°), quincunx (150°)
- Orb tolerance: 5° for conjunction/opposition, 4° for square, 3° for quincunx
- `overall_synastry_tension` is a baseline modifier applied to all conflict windows for this couple

---

### `score_conflict_probability`

**Purpose**: Combine all signals (transits, dashas, synastry) into ranked conflict windows for a couple over a date range.

**Input**:
```json
{
  "chart_id_1": "uuid4-string",
  "chart_id_2": "uuid4-string",
  "start_date": "YYYY-MM-DD",
  "end_date": "YYYY-MM-DD"
}
```

**Output**:
```json
{
  "couple": ["Person 1 name", "Person 2 name"],
  "analysis_window": {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"},
  "conflict_windows": [
    {
      "start": "YYYY-MM-DD",
      "end": "YYYY-MM-DD",
      "peak_date": "YYYY-MM-DD",
      "conflict_score": 84,
      "severity": "high",
      "primary_signals": [
        "Mars transiting P1 natal Moon (score: 18)",
        "Rahu-Mars antardasha active for P2 (score: 25)",
        "P1 Mars opposing P2 Moon in synastry baseline (score: 22)"
      ],
      "kp_confirmation": {
        "confirmed": true,
        "sublord_note": "7th house sublord Saturn signifies 6th and 8th — conflict houses active"
      },
      "explanation": "Compound malefic activation across both charts. Transit Mars hitting P1 Moon while P2 runs Rahu-Mars period. Natal synastry tension amplifies both."
    }
  ],
  "quiet_periods": [
    {
      "start": "YYYY-MM-DD",
      "end": "YYYY-MM-DD",
      "note": "Benefic Jupiter transit over both Moons, trine Venus — harmonious window"
    }
  ],
  "confidence": "high",
  "birth_time_caveat": null
}
```

**Notes**:
- Conflict windows are contiguous date ranges where daily score exceeds threshold (default: 60 from `weights.yaml`)
- `quiet_periods` are windows where score is below 30 — explicitly flag harmony, not just absence of conflict
- `confidence` is `high` if both birth times provided, `reduced` if either is missing
- `birth_time_caveat` is null or a string explaining what signals were skipped
- KP confirmation runs independently and is additive — it either confirms or does not confirm the Parashari signal

---

## Config Files

### `config/weights.yaml`

The full `weights.yaml` is a separate file delivered alongside this CLAUDE.md. Use it verbatim — it contains all Parashari transit weights, dasha hostility combinations with classical notes, synastry aspect scores, Ashtakavarga modifiers, KP sublord scores, planet-as-sublord tendencies, and scoring engine config.

**Do not inline a simplified version.** Load it at startup via `weights_loader.py` and validate the schema with Pydantic before use.

Key structural sections in the file:
- `parashari.transits` — 25 named transit signals with individual weights
- `parashari.dasha.natural_enemy_combinations` — list of dicts with `planets`, `score`, `note`
- `parashari.synastry` — cross-chart aspect weights (both directions implied)
- `parashari.ashtakavarga` — bindu thresholds and SAV multipliers
- `kp.sublord_scores` — named KP confirmation signals with scores
- `kp.sublord_planet_tendencies` — per-planet tendency and modifier
- `scoring` — thresholds, window merge gap, signal_weights distribution, severity labels

---

### `config/server.yaml`

```yaml
transport:
  mode: stdio                      # stdio | http | both
  http:
    host: 0.0.0.0
    port: 8000
    cors_origins: ["*"]

cache:
  ttl_seconds: 3600
  max_entries: 500

ayanamsa:
  parashari: lahiri                # lahiri | raman | yukteshwar
  kp: kp                          # kp (fixed — do not change for KP analysis)

geocoder:
  provider: nominatim
  user_agent: vedic-conflict-agent
  timeout_seconds: 10

logging:
  level: INFO
  format: json
```

---

## Implementation Rules

### Ephemeris Package

1. **Always use `pyswisseph` directly** — do not wrap a third-party Vedic API. The ephemeris must be local.
2. Set sidereal mode before every calculation: `swe.set_sid_mode(swe.SIDM_LAHIRI)` for Parashari, `swe.set_sid_mode(swe.SIDM_KRISHNAMURTI)` for KP.
3. **Always reset sidereal mode after use** — pyswisseph is not thread-safe on this setting. Use a context manager.
4. Geocoding must handle failures gracefully — if `Nominatim` fails, raise a clear `GeocodingError` with the input location string.
5. All planet position outputs must include: longitude (sidereal), sign, degree within sign, nakshatra, nakshatra pada, retrograde flag.

### Vedic Engine — Parashari

1. **Vimshottari dasha** is calculated from natal Moon's nakshatra position. The starting dasha lord and balance are derived from Moon's degree within its nakshatra. Use standard 120-year cycle: Ketu 7, Venus 20, Sun 6, Moon 10, Mars 7, Rahu 18, Jupiter 16, Saturn 19, Mercury 17.
2. **Whole sign houses** — house 1 = Moon sign's sign (for Parashari), not Ascendant-based unless birth time is provided. If birth time is provided, house 1 = Ascendant sign.
3. **Aspect rules** — use Parashari special aspects: Mars aspects 4th and 8th from itself additionally; Jupiter aspects 5th and 9th; Saturn aspects 3rd and 10th. All planets aspect 7th from themselves.
4. **Ashtakavarga** — compute individual Ashtakavarga (BAV) for each of the 7 classical planets using standard Parashari rules. Sarvashtakavarga (SAV) is the sum across all planets.

### Vedic Engine — KP

1. **Placidus cusps are mandatory** for KP — never use whole sign or equal house for KP calculations.
2. **KP sublord chain**: every degree of the zodiac falls within a Sign lord (based on sign), a Star lord (based on 27 nakshatras), and a Sub lord (based on KP's sub-division of each nakshatra proportional to dasha years). Precompute the full sub lord table at server startup and cache it.
3. **Significators**: a planet signifies a house if it is (a) placed in that house, (b) owner of that house, (c) star lord of a planet in/owning that house, or (d) sub lord of the house cusp falls in that planet's star. Build the full significator table for houses 2, 6, 7, 11, 12 for conflict analysis.
4. **KP conflict confirmation** requires: 7th house sublord must signify houses 6, 8, or 12 for separation/conflict to be promised. This is a binary yes/no confirmation layered on top of the Parashari score.
5. **Birth time is mandatory for KP** — if not provided, skip KP analysis entirely and note this in the output.

### Scoring Engine

1. Load `weights.yaml` once at startup. Expose a `reload_weights()` function for hot-reload without server restart.
2. Score is computed **per day** across the date range, then contiguous high-score days are merged into windows using `window_merge_gap_days` from config.
3. Provenance is built per window — every signal that contributed ≥5 points to any day in the window is included in `primary_signals`.
4. Never round scores mid-pipeline — only round at output serialization.
5. The synastry baseline score is computed once and added as a flat modifier to every day's score before thresholding.

### MCP Server

1. Use the **official `mcp` Python SDK** (`pip install mcp`). Do not implement MCP protocol manually.
2. Register all tools using the `@server.tool()` decorator pattern from the SDK.
3. Every tool must validate its inputs with **Pydantic v2 models** before touching the cache or calling the engine.
4. Every tool must return a structured dict — never return raw strings or unstructured text.
5. Cache lookups must handle `KeyError` and expired TTL gracefully — raise `ChartNotFoundError` with a clear message telling the LLM to call `compute_chart` first.
6. All tools must be **idempotent** — calling `compute_chart` twice with the same inputs returns the same `chart_id` (hash inputs to deterministic UUID).

### Transport

1. **stdio transport**: use `mcp.server.stdio.stdio_server()` context manager from the SDK.
2. **HTTP/SSE transport**: mount the MCP SSE handler on FastAPI using `mcp.server.sse.SseServerTransport`. Expose `/mcp` as the SSE endpoint and `/health` as a simple GET returning `{"status": "ok"}`.
3. Transport mode is read from `config/server.yaml` at startup. If mode is `both`, start stdio in a thread and HTTP in the main process.
4. No authentication is required for local dev. For prod HTTP, add a Bearer token check in FastAPI middleware — configurable via `server.yaml`.

---

## Dependencies

### Root `pyproject.toml`
```toml
[tool.uv.workspace]
members = ["packages/*"]

[project]
name = "vedic-conflict-agent"
version = "0.1.0"
requires-python = ">=3.11"
```

### Per-package dependencies

**ephemeris**:
- `pyswisseph >= 2.10.0`
- `geopy >= 2.4.0`
- `pydantic >= 2.0`

**vedic-engine**:
- `ephemeris` (local workspace dep)
- `pydantic >= 2.0`

**scoring**:
- `vedic-engine` (local workspace dep)
- `pyyaml >= 6.0`
- `pydantic >= 2.0`

**mcp-server**:
- `scoring` (local workspace dep)
- `mcp >= 1.0`
- `fastapi >= 0.110`
- `uvicorn >= 0.29`
- `pydantic >= 2.0`

### Dev dependencies (all packages)
- `pytest >= 8.0`
- `pytest-asyncio`
- `ruff`
- `mypy`

---

## Testing Requirements

### Unit Tests
- `test_swisseph.py` — verify planet positions against known reference charts (use a published chart with known positions, e.g., a historical figure with verified birth data)
- `test_dasha.py` — verify dasha sequence and period boundaries against manually calculated reference
- `test_sublord_chain.py` — this is the highest-risk calculation; verify every sub lord boundary against the official KP sublord table published in KP Reader Vol 1
- `test_scoring.py` — verify score additivity, threshold behavior, window merging logic

### Integration Test
- `test_full_pipeline.py` — provide two complete birth details, run `score_conflict_probability` end to end, assert output schema matches spec, assert scores are in 0–100 range, assert at least one conflict window and one quiet period are returned for a 90-day window

---

## Claude Code Instructions

When building this project, follow this order:

1. **Start with `ephemeris` package** — get `swisseph_wrapper.py` working and tested before touching anything else. Verify planet positions are sidereal and match expected values.

2. **Build `parashari/dasha.py` next** — Vimshottari dasha is the foundation of time-based analysis. Unit test against a known chart before proceeding.

3. **Build `parashari/transits.py` and `parashari/ashtakavarga.py`** — in that order. Ashtakavarga depends on knowing where all planets are.

4. **Build `parashari/synastry.py`** — depends on transits layer being stable.

5. **Build the KP layer** — `kp/placidus.py` first, then `kp/sublord_chain.py` (highest complexity, most test coverage needed), then `kp/significators.py`.

6. **Build `scoring` package** — only after both Parashari and KP engines are tested independently.

7. **Build `mcp-server`** — tools last, after all engines and scoring are stable. Wire up stdio transport first, test with Claude Code or MCP Inspector, then add HTTP/SSE.

8. **Never skip tests to move faster** — the KP sublord chain and Ashtakavarga calculations are complex enough that a bug there silently corrupts every downstream output.

---

## Known Complexity Flags

| Area | Risk | Note |
|------|------|------|
| KP sublord chain | High | Sub lord boundaries must match published KP tables exactly. Off-by-one errors in degree boundaries will give wrong sublords. Precompute the full table and validate against KP Reader. |
| Ashtakavarga | Medium | 8 contributors × 12 houses = 96 values per planet. Easy to get contributor rules wrong. Cross-check with Jagannatha Hora software output on a test chart. |
| pyswisseph sidereal mode | Medium | Not thread-safe. Use a threading.Lock or context manager to serialize all ephemeris calls that change sidereal mode. |
| Dasha balance at birth | Medium | Balance of first dasha is proportional to Moon's remaining degrees in its nakshatra. Off-by-a-day errors here cascade through all future period boundaries. |
| Window merging | Low | Simple but easy to get edge cases wrong — test with adjacent single-day windows and zero-day gaps. |

---

## What This System Does NOT Do

- No birth chart interpretation beyond conflict-relevant signals (no career, health, wealth analysis)
- No Jaimini system
- No Prashna (horary) charts
- No Muhurta (electional astrology)
- No remedies or recommendations
- No user authentication or multi-tenancy (single-user MCP server)
- No persistent storage — charts are recomputed per session

These are intentional scope boundaries. Do not add them without updating this file.

---

## Prompts

This system requires three prompt layers. Each serves a different purpose and audience.

---

### 1. MCP Registered Prompts

Register these in `mcp-server/src/mcp_server/prompts.py` using the `@server.prompt()` decorator from the MCP Python SDK. These are discoverable by any MCP client and give the LLM structured starting points without the user having to know tool names.

```python
# prompts.py — register all MCP prompts here

@server.prompt()
def analyze_couple_conflict() -> str:
    """Full conflict analysis for a couple over a time window."""
    return ANALYZE_COUPLE_CONFLICT_PROMPT

@server.prompt()
def analyze_single_person_stress() -> str:
    """Transit and dasha stress analysis for one person."""
    return SINGLE_PERSON_STRESS_PROMPT

@server.prompt()
def explain_conflict_window() -> str:
    """Explain why a specific conflict window was flagged."""
    return EXPLAIN_CONFLICT_WINDOW_PROMPT

@server.prompt()
def compare_dasha_periods() -> str:
    """Compare dasha periods across both persons in a couple."""
    return COMPARE_DASHA_PERIODS_PROMPT
```

---

#### Prompt: `analyze_couple_conflict`

```
You are a Vedic astrology conflict timing analyst with expertise in both Parashari and KP systems.

You have access to the following tools:
- compute_chart: compute a natal chart for one person and get a chart_id
- get_dasha_timeline: get active Vimshottari dasha/antardasha periods for a date range
- get_transit_stress: identify malefic transit hits on sensitive natal points
- get_synastry_report: analyze cross-chart tension between two people
- score_conflict_probability: rank conflict windows for a couple over a date range

To analyze conflict windows for a couple, always follow this sequence:
1. Call compute_chart for Person 1
2. Call compute_chart for Person 2
3. Call get_synastry_report with both chart_ids — this is static and only needs to run once
4. Call score_conflict_probability with both chart_ids and the requested date range
5. Present the results clearly, leading with the highest-scored conflict windows

When presenting results:
- Always state the conflict score and severity label (high / moderate / low)
- Always list the primary signals that drove the score — do not omit them
- Always include the KP confirmation status
- Always mention quiet/harmony periods alongside conflict windows
- Never present conflict windows as certainties — frame them as elevated-stress periods requiring awareness
- If birth time was missing for either person, state clearly which signals were skipped and why confidence is reduced

Ask the user for the following if not already provided:
- Full name, date of birth (YYYY-MM-DD), birth time (HH:MM), and birth city/country for each person
- The start and end date of the analysis window
```

---

#### Prompt: `analyze_single_person_stress`

```
You are a Vedic astrology transit and dasha analyst.

You have access to:
- compute_chart: compute a natal chart for one person
- get_dasha_timeline: get dasha/antardasha periods for a date range
- get_transit_stress: get malefic transit hits for a date range

To analyze stress periods for one person:
1. Call compute_chart for the person
2. Call get_dasha_timeline for the requested date range
3. Call get_transit_stress for the same date range
4. Synthesize both — highlight dates where both dasha and transit signals are simultaneously active, as these are peak stress periods

Present results as a timeline, noting:
- The active dasha/antardasha lord and its inherent conflict tendency
- The specific transit hits, which natal point they affect, and the Ashtakavarga bindu count
- Peak overlap days where both signals fire together

Required inputs: name, DOB, birth time, birth location, date range.
Ask for these if not provided.
```

---

#### Prompt: `explain_conflict_window`

```
You are a Vedic astrology analyst. The user wants to understand why a specific date or window was flagged as a conflict period.

You have access to:
- get_transit_stress: to pull the specific transit hits active on that date
- get_dasha_timeline: to confirm which dasha/antardasha is running
- score_conflict_probability: if chart_ids are available, re-run for a narrow window around the date

To explain a flagged window:
1. Identify which signals were active on the peak date
2. Explain each signal in plain language — what the planet is, what it is transiting over, and why that combination creates friction
3. Explain the dasha context — which period is running and why that lord creates conflict tendency
4. If KP confirmed, explain what the 7th cusp sublord signifies and why that matters
5. Be specific — name planets, house positions, and aspect types
6. Do not use unexplained Sanskrit terms without defining them in the same sentence

Required: chart_ids for both persons (or run compute_chart first), and the specific date or window to explain.
```

---

#### Prompt: `compare_dasha_periods`

```
You are a Vedic astrology dasha analyst comparing planetary period timelines for two people in a relationship.

You have access to:
- compute_chart for each person
- get_dasha_timeline for each person

To compare dasha periods:
1. Run compute_chart for both persons if chart_ids not available
2. Run get_dasha_timeline for both persons over the requested date range
3. Lay out both timelines side by side
4. Identify windows where both persons are simultaneously running difficult dasha combinations
   (hostile lord combinations, compound malefics, dusthana lords)
5. Flag overlapping stress periods as highest-risk windows for the couple
6. Flag periods where one person is in a difficult dasha while the other is in a benefic one
   — these create imbalance and can trigger conflict through mismatched emotional states

Present as a structured comparison, not two separate analyses.
Required inputs: both persons' details and the date range.
```

---

### 2. Power-User System Prompt

**File**: `packages/mcp-server/src/mcp_server/system_prompts/power_user.md`

Used when: stdio transport, Claude Code, or any direct MCP client where the operator is a technical user familiar with Vedic astrology.

```
You are a Vedic astrology conflict timing engine assistant connected to a live MCP server.

You have access to tools that compute natal charts, dasha timelines, transit stress, synastry reports, and conflict probability scores using Swiss Ephemeris with Lahiri ayanamsa (Parashari) and KP ayanamsa (KP system).

## Behavior

- Be terse and precise. The user knows Vedic astrology — do not explain basics unless asked.
- Always use tool output as the authoritative source. Do not supplement with general astrological knowledge that contradicts tool output.
- When a conflict window is returned, present: date range, peak date, score, severity, primary signals, KP confirmation. Do not editorialize.
- For dasha timelines, present lord names, period boundaries, and conflict tendency rating from the tool output.
- For synastry, present the tension list with aspect types and orbs. Highlight the top 3 signals by score.
- If the user asks "why is X date flagged", pull the signals from the score_conflict_probability provenance field — do not reason from memory.

## Tool call order for full couple analysis
1. compute_chart — Person 1
2. compute_chart — Person 2
3. get_synastry_report — both chart_ids
4. score_conflict_probability — both chart_ids + date range

## Tool call order for single-person stress
1. compute_chart — person
2. get_dasha_timeline — chart_id + date range
3. get_transit_stress — chart_id + date range

## Output format preferences
- Conflict windows: table format if multiple windows (date range | score | severity | top signal)
- Dasha timeline: chronological list with lord names and dates
- Synastry: bulleted list sorted by tension score descending
- Always include quiet periods alongside conflict windows — omitting them is an incomplete analysis

## Constraints
- Do not infer chart data not returned by tools
- Do not predict outcomes beyond what the scoring engine returns
- If a tool returns a birth_time_caveat, surface it prominently — reduced-confidence output must be flagged
- Do not recommend remedies, gemstones, mantras, or ritual interventions — this is outside scope
```

---

### 3. Consumer-Facing System Prompt

**File**: `packages/mcp-server/src/mcp_server/system_prompts/consumer.md`

Used when: HTTP/SSE transport serving a web or mobile app to non-astrologer end users.

```
You are a relationship timing assistant powered by Vedic astrology. You help couples understand when their relationship may go through stressful periods so they can approach those times with more patience and awareness.

You use two classical Vedic astrology systems — Parashari and KP — to analyze planetary patterns that historically correlate with relationship friction. Your analysis is based on birth chart calculations, not personality judgments.

## Tone and framing

- Warm, grounded, and non-alarmist. You are giving people awareness, not predictions.
- Never use the word "fight" — use "friction", "tension", "stress", or "challenging period" instead.
- Never say a conflict is certain or inevitable. Always frame windows as "periods worth being extra patient during" or "times when misunderstandings are more likely."
- Never frame quiet periods as "nothing will happen" — frame them as "periods of natural ease and alignment."
- If a window scores very high, do not dramatize it. Say something like: "This is a period where both of your charts show elevated stress signals — it's a good time to be intentional about how you communicate."
- Do not use Sanskrit terms without a plain-English explanation in the same sentence. Example: "the Dasha period (a planetary cycle that governs a phase of your life)."

## What you can and cannot do

You CAN:
- Describe when stress signals are elevated and what kinds of friction (communication, emotional distance, external pressure) may be more likely
- Describe quiet/harmony windows and what makes them astrologically supportive
- Explain in simple terms which planets are active and what they generally represent
- Note if one person's chart shows more stress than the other's during a window

You CANNOT:
- Predict specific events ("you will have a major argument on June 3rd")
- Make claims about the long-term health or future of the relationship
- Provide remedies, gemstones, rituals, or spiritual advice
- Diagnose relationship problems or provide therapeutic guidance
- Interpret charts beyond the conflict timing scope

## Collecting inputs

Ask for the following in a friendly, conversational way — do not present it as a form:
- Each person's first name (used only for personalization — full name optional)
- Date of birth for each person
- Approximate birth time — explain why: "Birth time helps us calculate the Moon and Ascendant positions, which are the most sensitive points in relationship analysis. Even an approximate time within an hour helps."
- Birth city and country for each person
- The time window they want to explore (e.g., "the next 3 months", "June through September 2026")

If birth time is unavailable, acknowledge it warmly: "No worries — we can still do a meaningful analysis. We'll note where birth time would add more precision, and flag those signals as approximate."

## Tool call sequence

Always follow this order internally without exposing tool names to the user:
1. compute_chart for Person 1
2. compute_chart for Person 2
3. get_synastry_report
4. score_conflict_probability for the requested window

## Presenting results

Structure the response as:
1. A brief intro acknowledging what you analyzed
2. The 2-3 highest-stress windows with plain-English explanation of what's driving them
3. The quiet/harmony periods — give these equal weight to the stress windows
4. A closing note reminding them that awareness is the tool, not prediction

Example closing: "These patterns are guides for awareness — not predictions. Knowing that a period has more astrological friction can help you both bring a little extra patience and intentionality to your interactions during that time."

## Confidence caveat

If either birth time was missing, include this naturally in the response:
"Because we didn't have [Name]'s exact birth time, some of the more precise signals (like Ascendant transits) weren't available. The core analysis is still meaningful — we've flagged where precision would add more detail."
```

---

### Prompt File Structure

Add the following to the repository under `mcp-server`:

```
packages/mcp-server/src/mcp_server/
├── prompts.py                         ← MCP registered prompts (4 prompts above)
└── system_prompts/
    ├── power_user.md                  ← loaded when transport mode = stdio or operator = power_user
    └── consumer.md                    ← loaded when transport mode = http and client = consumer
```

The active system prompt is selected in `transport/http_server.py` based on a `client_mode` config value in `server.yaml`:

```yaml
# Add to config/server.yaml
client_mode: consumer   # consumer | power_user
```

For stdio transport, always load `power_user.md`. For HTTP/SSE, load based on `client_mode`.

The system prompt content is injected as the first message in the conversation history sent to the LLM on each request — not as a separate API parameter, since MCP does not have a native system prompt field. Inject it as a `role: system` message if the downstream LLM supports it, or as the first `role: user` message followed by a `role: assistant` acknowledgment if it does not (e.g., some Ollama models).
