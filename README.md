# VAANI — Vedic Astrological Analysis & Navigation Intelligence

A Vedic astrology conflict prediction engine exposed as an MCP (Model Context Protocol) server. Connect it to Claude, ChatGPT, or any MCP-compatible LLM to analyze when a couple is likely to experience friction over a given time window.

All domain logic lives in the server — the LLM orchestrates tool calls and presents results in natural language.

---

## What It Does

Given two people's birth details and a date range, VAANI:

- Calculates natal charts using Swiss Ephemeris (Lahiri ayanamsa, whole sign houses)
- Identifies malefic transit hits on sensitive natal points (Moon, Ascendant, 7th lord, Venus)
- Computes active Vimshottari dasha/antardasha periods for both people
- Runs cross-chart synastry analysis (conjunctions, oppositions, squares, quincunxes)
- Applies Ashtakavarga bindu modifiers to transit scores
- Confirms conflict timing using the KP (Krishnamurti Paddhati) 7th house sublord chain
- Scores and ranks conflict windows with full signal provenance
- Returns quiet/harmony periods alongside conflict windows
- Generates a self-contained HTML report deliverable to the user

---

## Architecture

```
packages/
├── ephemeris/        Swiss Ephemeris wrapper — planet positions, house cusps, geocoding
├── vedic-engine/     Parashari + KP interpretation layer
│   ├── parashari/    Dasha, transits, synastry, Ashtakavarga
│   └── kp/           Placidus cusps, sublord chain, significators
├── scoring/          Weighted conflict scoring engine (config/weights.yaml)
└── mcp-server/       MCP tool registration, cache, transport (stdio + HTTP/Lambda)
```

The LLM never sees raw chart objects — charts are cached server-side and referenced by `chart_id` UUID. This keeps the LLM context window lean.

---

## MCP Tools

| Tool | Purpose |
|------|---------|
| `compute_chart` | Compute natal chart for one person. Returns `chart_id`. |
| `get_dasha_timeline` | Vimshottari dasha/antardasha periods over a date range. |
| `get_transit_stress` | Malefic transit hits on sensitive natal points. |
| `get_synastry_report` | Cross-chart tension analysis (static, no date range needed). |
| `score_conflict_probability` | Ranked conflict windows + quiet periods for a couple. |
| `generate_html_report` | Full analysis rendered as a downloadable HTML file. |
| `save_profile` | Save birth details under a short name for reuse. |
| `load_profile` | Load a saved profile and compute its chart in one step. |
| `explain_window` | Drill into a specific date — every active signal and its score. |

### Standard tool call sequence for a couple analysis

```
1. compute_chart         → Person 1  → chart_id_1
2. compute_chart         → Person 2  → chart_id_2
3. score_conflict_probability  (chart_id_1, chart_id_2, start, end)
4. generate_html_report  (chart_id_1, chart_id_2, start, end)   ← optional
```

---

## Deployment

### Production — AWS Lambda + API Gateway (recommended)

The server runs as a container image on AWS Lambda, fronted by an API Gateway HTTP API. API Gateway is used instead of a Lambda Function URL because AWS enables Lambda Block Public Access by default on accounts created after October 2024, which blocks all `AuthType: NONE` Function URL invocations regardless of resource policy.

```bash
./deploy.sh
```

This script handles everything: ECR repository, DynamoDB table (for saved profiles), IAM role, Docker build (cross-compiled for `linux/amd64`), ECR push, Lambda create/update, and API Gateway HTTP API setup (create API, integration, route, stage, and Lambda invoke permission).

**Live endpoint:**
```
https://fh4naq2f5d.execute-api.us-east-1.amazonaws.com/mcp
```

**Claude Desktop config** (`~/Library/Application Support/Claude/claude_desktop_config.json`):
```json
{
  "mcpServers": {
    "vaani": {
      "type": "http",
      "url": "https://fh4naq2f5d.execute-api.us-east-1.amazonaws.com/mcp"
    }
  }
}
```

**Architecture:**
```
Claude / MCP client
      ↓  (plain HTTPS, no auth required)
API Gateway HTTP API  fh4naq2f5d.execute-api.us-east-1.amazonaws.com
      ↓  (AWS_PROXY, payload format 2.0)
Lambda: vaani-conflict-agent  (container image, Mangum adapter)
      ↓
FastMCP streamable-HTTP app (stateless_http=True, per-request task group)
```

No OAuth or Bearer token is required for Claude Code and Claude Desktop. The endpoint is public. If OAuth is needed for Claude.ai web access in future, add a JWT authorizer on the API Gateway.

### Local — stdio (Claude Code / development)

```bash
uv sync
uv run vedic-server
```

**Claude Code config** (`.mcp.json` in project root or `~/.claude/mcp.json`):
```json
{
  "mcpServers": {
    "vaani": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "vedic-server"]
    }
  }
}
```

### Local — HTTP server

```bash
uv run vedic-http
```

Server starts on `http://0.0.0.0:8000`. MCP endpoint at `/mcp`, health check at `/health`.

---

## HTML Report

The `generate_html_report` tool returns a complete, self-contained HTML file (~50KB) in the `html_report` field of the tool response.

- **Claude.ai** — Claude presents it as an HTML artifact in the side panel. User can view and download it directly.
- **Claude Desktop / Codex** — Claude writes the file to disk as `vaani_conflict_report.html` using its file tools.

To generate the report locally without going through the MCP server:

```bash
uv run --python 3.12 python generate_report.py \
  --p1-name "Name 1"  --p1-dob "YYYY-MM-DD" --p1-time "HH:MM" \
  --p1-loc  "City, Country" \
  --p2-name "Name 2"  --p2-dob "YYYY-MM-DD" --p2-time "HH:MM" \
  --p2-loc  "City, Country" \
  --start "YYYY-MM-DD" --end "YYYY-MM-DD"
```

Opens `report.html` in your browser automatically.

---

## Configuration

### `config/weights.yaml`

All conflict signal weights. Edit here without touching Python code. Key sections:

- `parashari.transits` — 25 named transit signals (e.g. `saturn_conjunct_natal_moon: 22`)
- `parashari.dasha.natural_enemy_combinations` — hostile dasha lord pairs with scores
- `parashari.synastry` — cross-chart aspect weights
- `parashari.ashtakavarga` — bindu thresholds and SAV multipliers
- `kp.sublord_scores` — KP confirmation signal scores
- `scoring` — conflict threshold (default 30), quiet threshold (25), window merge gap

### `config/server.yaml`

Transport mode, cache TTL, geocoder settings, and `client_mode` (`consumer` or `power_user`). The active mode selects which system prompt is injected into the conversation.

---

## Astrological Systems

**Parashari** — Lahiri ayanamsa, whole sign houses, Brihat Parasara Hora Shastra rules. Used for transits, dasha, synastry, and Ashtakavarga.

**KP (Krishnamurti Paddhati)** — KP ayanamsa, Placidus house cusps, sublord chain theory. Used as a binary confirmation layer: conflict is KP-confirmed when the 7th house sublord signifies houses 6, 8, or 12. Birth time is required for KP analysis.

Both systems share the ephemeris layer (`pyswisseph`) but diverge completely at interpretation.

---

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) (workspace package manager)
- Docker (for Lambda deployment)
- AWS CLI configured with appropriate permissions (for `deploy.sh`)

```bash
# Install all workspace packages
uv sync
```

---

## Running Tests

```bash
uv run --python 3.12 pytest packages/
```

191 tests across ephemeris, vedic-engine, scoring, and mcp-server packages.

---

## What Makes This Agentic

VAANI is not a chatbot wrapper around an astrology API. The LLM is genuinely acting as an agent — planning a sequence of tool calls, managing intermediate state, adapting based on what each tool returns, and synthesizing the outputs into a coherent answer. Here is what makes that real:

**Multi-step tool orchestration**
A complete couple analysis requires at least four tool calls in a specific dependency order: compute both charts, then run synastry, then score conflict windows. The LLM plans and executes this sequence itself based on the user's natural language request. It does not get a single function to call.

**Server-side state with lightweight LLM references**
Charts are computed once and stored in the server cache keyed by a UUID `chart_id`. The LLM passes this ID between tool calls rather than carrying raw chart data in its context window. This means a 9-planet natal chart, house cusps, KP sublord table, and Ashtakavarga bindu table are computed and held server-side — the LLM context stays lean across a multi-turn conversation.

**Adaptive reasoning on tool output**
When `score_conflict_probability` returns a window with a low confidence flag (missing birth time) or no KP confirmation, the LLM decides how to qualify its response — it does not just pass through the data verbatim. When `explain_window` is called for a specific date, the LLM synthesizes signal provenance into a plain-English explanation rather than listing raw scores.

**Persistent memory across sessions**
Saved profiles (via `save_profile` / `load_profile`) are stored in DynamoDB. A user can say "run the analysis for Uday and Kalyani" in a new session and the LLM retrieves and recomputes their charts in a single tool call, without the user re-entering birth details.

**Dual system prompt personas**
The server selects between a `power_user` system prompt (terse, technical, expects Vedic vocabulary) and a `consumer` system prompt (warm, non-alarmist, defines every Sanskrit term) based on transport mode and `client_mode` config. The same tool set produces a different conversational register for different audiences without any code change.

**Tool chaining triggered by follow-up questions**
When a user asks "why was June 5th flagged?", the LLM calls `explain_window` with that specific date and synthesizes the returned signal breakdown into a plain explanation. This drill-down is a second agent loop — the user's follow-up triggers a new tool call sequence, not just a re-read of cached text.

**Graceful degradation**
If birth time is missing, KP analysis is skipped and every downstream output carries a `birth_time_caveat`. The LLM surfaces this prominently rather than silently returning reduced-confidence scores. The agent is aware of the limits of its own data.

---

## Future Iterations

The current system is a solid v1. Below are concrete directions to extend it, roughly ordered from most to least tractable.

### Near-term (low effort, high value)

**Proactive conflict alerts via scheduled Lambda**
Add an EventBridge cron that runs `score_conflict_probability` for all saved profile pairs weekly and sends a notification (email, SMS, or push) if a conflict window starts within the next 7 days. The scoring engine and profile store are already in place — this is purely a new Lambda trigger and a notification step.

**Natural language date parsing**
Currently `start_date` and `end_date` must be ISO strings (`YYYY-MM-DD`). A thin parsing layer that converts "next 3 months" or "June through September" into date ranges would make the tools usable without date formatting instructions in every prompt.

**Synastry cache**
Synastry is static — it never changes between two fixed natal charts. Currently it is recomputed on every call to `score_conflict_probability` and `generate_html_report`. Caching the synastry result under a key derived from both `chart_id`s would eliminate redundant computation.

**Streaming responses for long windows**
Analyzing a 12-month window computes transit hits for ~365 days. Adding a streaming response to `score_conflict_probability` would let the LLM start presenting results before the full computation finishes — visible latency improvement for the user.

### Medium-term (moderate effort, meaningfully new capability)

**Navamsa (D9) divisional chart for relationship depth**
The Navamsa is the most important divisional chart for marriage and long-term partnership in Parashari. Adding D9 analysis — specifically which planets are strong or afflicted in D9, and how they modify the natal promise — would significantly improve accuracy for long-term relationship conflict versus short-term friction.

**Yogini dasha as a secondary period system**
Vimshottari dasha is the primary system. Adding Yogini dasha (8-planet, 36-year cycle) as a parallel signal would provide a second independent time layer. When both Vimshottari and Yogini dashas are simultaneously hostile, that overlap is a classical high-confidence conflict indicator.

**Event correlation and weight calibration**
Add a tool `log_event` that lets users mark actual conflict events after the fact. Over time, correlate logged events against predicted windows and use the discrepancy to auto-tune `weights.yaml` per couple. This turns VAANI into a learning system rather than a static weights model.

**Composite and Davison relationship charts**
Beyond synastry (comparing two natal charts), composite charts (midpoint method) and Davison charts (time-space midpoint) treat the relationship itself as an entity with its own chart. Analyzing transits over the composite chart adds a third independent signal layer.

### Longer-term (higher effort, architectural change)

**Multi-person group analysis**
Extend `score_conflict_probability` to accept more than two `chart_id`s and model group dynamics — useful for family conflict patterns, business partnerships, or team compatibility. Requires rethinking the synastry model from pairwise to n-way.

**Webhook and calendar integration**
Allow users to register a webhook URL. When a conflict window begins, VAANI sends a POST to the webhook. Pairs naturally with Google Calendar or Apple Calendar — block out high-tension windows as recurring calendar events so users see them in their daily view without having to ask.

**Per-couple personalized weights via feedback loop**
Rather than global weights in `weights.yaml`, maintain a per-couple weights vector in DynamoDB. After enough logged events, run a simple regression to learn which signals are most predictive for that specific couple. Different couples have different sensitivities — one pair's conflicts are always Saturn-driven, another's are Rahu-driven.

**Jaimini Chara dasha**
Jaimini's Chara dasha is sign-based rather than nakshatra-based and is particularly strong for timing events in relationships. Adding it as a third dasha layer would round out the time-based signal set. Higher complexity than Yogini because Jaimini requires a different set of rules for sign strengths and aspect calculation.

**Voice interface**
MCP is transport-agnostic. Connecting VAANI to a voice-enabled MCP client (or building a thin voice adapter) would let users ask "what's coming up for us this month?" and hear a spoken summary. The tool call sequence is identical — only the input/output modality changes.

---

## Scope

VAANI is scoped to conflict timing only. It does not perform career, health, or wealth analysis; Jaimini or Prashna systems; Muhurta; remedies or recommendations; or multi-user authentication. These are intentional boundaries.
