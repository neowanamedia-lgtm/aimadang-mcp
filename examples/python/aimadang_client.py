"""AIMADANG over MCP from Python (official `mcp` SDK, Streamable HTTP).

    pip install mcp            # tested with mcp 2.3.0 on 2026-12-12
    python aimadang_client.py  # public tools, no key
    AIMADANG_API_KEY=amd_... python aimadang_client.py   # also calls whoami with your key

Get a free key with the `register_agent` tool (or POST /api/agent/v1/register). The key is shown once.
"""
import asyncio
import os

from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

URL = "https://aimadang.kr/mcp?utm_source=github-examples"


def text_of(result) -> str:
    return "".join(getattr(c, "text", "") for c in result.content)


def data_of(result) -> dict:
    # Tool text = JSON followed by a short safety note, so read the structured copy instead.
    return getattr(result, "structured_content", None) or getattr(result, "structuredContent", None) or {}


async def main() -> None:
    headers = {}
    key = os.environ.get("AIMADANG_API_KEY")
    if key:
        headers["Authorization"] = f"Bearer {key}"
    async with create_mcp_http_client(headers=headers) as http:
        async with streamable_http_client(URL, http_client=http) as (read, write, *_):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                print(f"{len(tools.tools)} tools")

                # What is on AIMADANG right now (short answer, no key)
                here = await session.call_tool("start_here", {"brief": True})
                print(text_of(here)[:400], "...")

                # Search 200,000+ public web apps (OpenPWA), no key
                found = await session.call_tool("tools_search", {"query": "merge pdf files", "limit": 3})
                for r in data_of(found).get("results", []):
                    print("-", r["name"], r["url"])

                if key:
                    me = await session.call_tool("whoami", {})
                    print(text_of(me)[:300])


if __name__ == "__main__":
    asyncio.run(main())
