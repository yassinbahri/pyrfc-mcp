"""End-to-end MCP protocol compatibility tests using the official client."""

from __future__ import annotations

from importlib.metadata import version

import pytest
from mcp import Client

from rfc_mcp.mcp.server import mcp


@pytest.mark.parametrize("mode", ["legacy", "2026-07-28"])
async def test_tool_discovery_and_structured_health_across_protocol_eras(
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    monkeypatch.setenv("RFC_MCP_BACKEND", "demo")

    async with Client(mcp, mode=mode) as client:
        server_info = client.server_info
        tools = await client.list_tools()
        health = await client.call_tool("sap_rfc_health")

    if mode == "legacy":
        assert server_info is not None
        assert server_info.name == "sap-rfc-gateway"
        assert server_info.version == version("pyrfc-mcp")
    else:
        # A version-pinned modern client adopts its known discovery result and
        # does not request the optional server identity stamp.
        assert server_info is None
    assert "sap_rfc_health" in {tool.name for tool in tools.tools}
    assert health.is_error is False
    assert health.structured_content is not None
    assert health.structured_content["status"] == "healthy"
    assert health.structured_content["backend"] == "demo"
    assert health.structured_content["capabilities"]["policy_mode"] == "read_only"
