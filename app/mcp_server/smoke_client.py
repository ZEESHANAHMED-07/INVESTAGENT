"""Standalone check: connect to the MCP server, list tools, call one, test auth."""
import asyncio

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.config import settings


async def main():
    # 1. No key -> must be rejected
    r = httpx2.post(settings.mcp_server_url, json={})
    print("no-key request status:", r.status_code, "(expected 401)")

    # 2. With key -> discover and call tools
    http_client = httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {settings.mcp_api_key}"},
        timeout=httpx2.Timeout(30, read=300),
        follow_redirects=True,
    )
    async with http_client:
        transport = streamable_http_client(settings.mcp_server_url, http_client=http_client)
        async with Client(transport) as client:
            tools = await client.list_tools()
            print("\nDiscovered tools:")
            for t in tools.tools:
                print(" -", t.name, ":", (t.description or "").splitlines()[0])

            ok = await client.call_tool("get_historical_prices", {"ticker": "INFY.NS", "period": "1mo"})
            print("\nValid call is_error:", ok.is_error)
            print(ok.content[0].text[:300], "...")

            bad = await client.call_tool("get_historical_prices", {"ticker": "bad ticker!"})
            print("\nInvalid ticker is_error:", bad.is_error)
            print(bad.content[0].text)


asyncio.run(main())