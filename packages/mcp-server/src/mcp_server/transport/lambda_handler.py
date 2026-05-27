"""AWS Lambda entry point — wraps the MCP streamable-HTTP app with Mangum."""
from __future__ import annotations

from mangum import Mangum

from mcp_server.server import mcp

# Streamable HTTP transport: regular POST request/response, no SSE needed.
# Works with Lambda BUFFERED invoke mode.
_app = mcp.streamable_http_app()

handler = Mangum(_app, lifespan="off")
