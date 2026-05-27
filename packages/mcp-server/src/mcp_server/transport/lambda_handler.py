"""AWS Lambda entry point for the MCP streamable-HTTP server.

StreamableHTTPSessionManager.run() can only be called once per instance, which
conflicts with Lambda warm-start reuse. We bypass the lifespan entirely by
injecting a fresh anyio task group directly around each request — the same
pattern used by the ProjectAssessmentAgent reference deployment.
"""
from __future__ import annotations

import anyio
from mangum import Mangum

from mcp_server.server import mcp

# Trigger lazy session_manager creation (sets mcp._session_manager).
_mcp_base_app = mcp.streamable_http_app()


class _MCPHandler:
    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            return
        async with anyio.create_task_group() as tg:
            mcp.session_manager._task_group = tg
            try:
                await _mcp_base_app(scope, receive, send)
            finally:
                mcp.session_manager._task_group = None


handler = Mangum(_MCPHandler(), lifespan="off")
