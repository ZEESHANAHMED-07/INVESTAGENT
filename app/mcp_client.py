"""Thin client the graph uses to call tools on the InvestAgent MCP server."""
import asyncio
import json
import logging

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.config import settings

logger = logging.getLogger("investagent.mcp_client")


class ToolCallError(Exception):
    """Raised when an MCP tool call fails for any reason."""


async def _call(name: str, arguments: dict) -> dict:
    http_client = httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {settings.mcp_api_key}"},
        timeout=httpx2.Timeout(30, read=60),
        follow_redirects=True,
    )
    async with http_client:
        transport = streamable_http_client(settings.mcp_server_url, http_client=http_client)
        async with Client(transport) as client:
            result = await client.call_tool(name, arguments)

    text = result.content[0].text if result.content else ""
    if result.is_error:
        raise ToolCallError(text or "tool returned an error")

    data = result.structured_content
    if isinstance(data, dict) and set(data.keys()) == {"result"} and isinstance(data["result"], dict):
        data = data["result"]
    if not data:
        data = json.loads(text)
    return data


def call_tool_sync(name: str, arguments: dict, timeout: float = 45.0) -> dict:
    """Sync wrapper: LangGraph nodes here are sync functions."""
    try:
        return asyncio.run(asyncio.wait_for(_call(name, arguments), timeout))
    except ToolCallError:
        raise
    except Exception as e:
        logger.error("mcp call failed tool=%s error=%r", name, e)
        raise ToolCallError(f"{type(e).__name__}: {e}") from e