"""Safe MCP health and capability discovery."""

from __future__ import annotations

from typing import Any

from mcp.server.mcpserver import Context
from mcp.types import ToolAnnotations

from rfc_mcp.mcp.schemas import HealthCapabilities, HealthOutput
from rfc_mcp.mcp.server import AppContext, mcp
from rfc_mcp.sap.health import probe_connectivity


@mcp.tool(
    annotations=ToolAnnotations(
        read_only_hint=True,
        destructive_hint=False,
        idempotent_hint=True,
        open_world_hint=True,
    )
)
async def sap_rfc_health(ctx: Context[AppContext, Any]) -> HealthOutput:
    """Check RFC connectivity and report safe server capabilities.

    The result is bounded by RFC_MCP_HEALTH_TIMEOUT_SECONDS and never returns
    credentials, SAP host details, usernames, or raw provider error messages.
    """
    app = ctx.request_context.lifespan_context
    probe = await probe_connectivity(
        app.pool,
        timeout_seconds=app.settings.health_timeout_seconds,
    )
    return HealthOutput(
        status="healthy" if probe.ok else "unhealthy",
        backend=app.settings.backend.value,
        latency_ms=probe.latency_ms,
        capabilities=HealthCapabilities(
            adt_source=app.adt_client is not None,
            policy_mode=app.settings.policy.mode.value,
        ),
        failure_category=probe.failure_category,
    )
