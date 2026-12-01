"""MCPServer instance (mcp SDK >=2.0 — this class was named FastMCP in
mcp<2.0; both share the same @tool()/Context/lifespan surface). Construction
requires no SAP connectivity — the ConnectionPool connects lazily on first
real use, so `mcp dev` can list tools and validate their schemas with zero
SAP access. AppSettings() does require connection *parameters* to be
configured (see .env.example) only when the SAP backend is selected. The
synthetic demo backend needs neither SAP credentials nor PyRFC.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version

import anyio
from mcp.server.mcpserver import MCPServer

from rfc_mcp.adt.client import ADTClient
from rfc_mcp.config import AppSettings, BackendMode
from rfc_mcp.demo import DEMO_READ_ALLOW_PATTERNS, DemoConnectionPool
from rfc_mcp.discovery.catalog import FunctionCatalog
from rfc_mcp.execution.invoker import ExecutionInvoker
from rfc_mcp.execution.policy import ExecutionPolicy
from rfc_mcp.execution.result_transform import ResultLimitPolicy
from rfc_mcp.logging_config import configure_logging
from rfc_mcp.sap.connection import ConnectionManager, ConnectionPool, PooledCaller


@dataclass
class AppContext:
    settings: AppSettings
    pool: ConnectionManager
    catalog: FunctionCatalog
    invoker: ExecutionInvoker
    adt_client: ADTClient | None


def build_app_context(settings: AppSettings) -> AppContext:
    """Build the runtime without connecting until the first operation."""
    if settings.backend is BackendMode.DEMO:
        pool: ConnectionManager = DemoConnectionPool()
        policy_settings = settings.policy
        if not policy_settings.read_allow_patterns:
            policy_settings = policy_settings.model_copy(
                update={"read_allow_patterns": DEMO_READ_ALLOW_PATTERNS}
            )
    else:
        pool = ConnectionPool(settings.sap_settings())
        policy_settings = settings.policy

    catalog = FunctionCatalog(
        PooledCaller(pool),
        cache_ttl_seconds=settings.discovery_cache_ttl_seconds,
        structure_resolution_max_depth=settings.structure_resolution_max_depth,
    )
    policy = ExecutionPolicy(policy_settings)
    invoker = ExecutionInvoker(
        pool,
        catalog,
        policy,
        transaction_ttl_seconds=settings.transaction_ttl_seconds,
        result_limits=ResultLimitPolicy(
            max_table_rows=settings.result.max_table_rows,
            max_serialized_bytes=settings.result.max_serialized_bytes,
        ),
    )
    # Optional: None unless RFC_MCP_ADT_ENABLED=true. read_abap_source
    # doesn't need this to be set — it falls back to RFC automatically when
    # it's None — see docs/adt_rfc_integration_plan.md.
    adt_client = (
        ADTClient(settings.adt)
        if settings.backend is BackendMode.SAP and settings.adt.enabled
        else None
    )
    return AppContext(
        settings=settings,
        pool=pool,
        catalog=catalog,
        invoker=invoker,
        adt_client=adt_client,
    )


@asynccontextmanager
async def app_lifespan(server: MCPServer[AppContext]) -> AsyncIterator[AppContext]:
    settings = AppSettings()
    configure_logging(settings.log_level)
    context = build_app_context(settings)

    try:
        yield context
    finally:
        await anyio.to_thread.run_sync(context.invoker.close)
        await anyio.to_thread.run_sync(context.pool.close_all)
        if context.adt_client is not None:
            context.adt_client.close()


# This server has two transports internally (RFC and ADT) but deliberately
# only ONE of them is a caller-facing choice: call_rfc_function is for
# executing business functions/BAPIs — genuine intent only the caller knows
# (read vs. write, which function). Reading ABAP source has no equivalent
# ambiguity, so read_abap_source hides the transport choice entirely: it
# tries ADT when configured and falls back to RFC automatically, including
# on a live ADT failure, not just when disabled. Nothing here relies on a
# calling agent reading and correctly following prose guidance to pick the
# right tool — there is only one tool for this job. See
# docs/adt_rfc_integration_plan.md for the full rationale.
_INSTRUCTIONS = """\
call_rfc_function (with search_rfc_functions / get_rfc_function_interface
to discover what to call, and commit_rfc_transaction / rollback_rfc_transaction
for BAPIs that stage changes) is for EXECUTING business functions — calling
BAPIs, reading or writing business data. mode="read" vs "write" reflects
your actual intent; only you know which one is correct for a given call. A
write returns a transaction_id: reuse it for related writes, then pass it to
commit_rfc_transaction or rollback_rfc_transaction.

read_abap_source is for reading ABAP source code (of a program, class, or
function module) — it automatically uses ADT when available and falls back
to RFC transparently otherwise. You never need to choose a transport or
handle an "ADT not enabled" error yourself; that's handled internally.
"""

try:
    _PACKAGE_VERSION = version("pyrfc-mcp")
except PackageNotFoundError:  # pragma: no cover - only an uninstalled source tree
    _PACKAGE_VERSION = "0+unknown"

mcp: MCPServer[AppContext] = MCPServer(
    "sap-rfc-gateway",
    title="pyrfc-mcp",
    description="Policy-controlled SAP RFC discovery and execution for MCP clients.",
    instructions=_INSTRUCTIONS,
    website_url="https://github.com/yassinbahri/pyrfc-mcp",
    version=_PACKAGE_VERSION,
    lifespan=app_lifespan,
)

# Imported for @mcp.tool() registration side effects.
from rfc_mcp.mcp import (  # noqa: E402, F401
    tools_discovery,
    tools_execution,
    tools_health,
    tools_source,
)
