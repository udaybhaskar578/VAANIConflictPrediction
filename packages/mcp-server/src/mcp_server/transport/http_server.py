"""HTTP/SSE transport entrypoint."""
from __future__ import annotations

import logging

import uvicorn

from mcp_server.server import mcp


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    app = mcp.sse_app()
    uvicorn.run(app, host="0.0.0.0", port=8000)


if __name__ == "__main__":
    main()
