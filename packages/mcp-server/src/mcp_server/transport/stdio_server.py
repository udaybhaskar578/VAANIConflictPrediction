"""stdio transport entrypoint."""
from __future__ import annotations

import asyncio
import logging

from mcp_server.server import mcp


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(mcp.run_stdio_async())


if __name__ == "__main__":
    main()
