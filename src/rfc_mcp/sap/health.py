from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Literal

import anyio

from rfc_mcp.sap.connection import ConnectionManager
from rfc_mcp.sap.exceptions import (
    SAPApplicationError,
    SAPCommunicationError,
    SAPError,
    SAPLogonError,
    SAPPoolTimeoutError,
    SAPRuntimeError,
    SAPUnavailableError,
)

FailureCategory = Literal[
    "authentication",
    "communication",
    "timeout",
    "dependency",
    "upstream",
    "unknown",
]


@dataclass
class HealthCheckResult:
    ok: bool
    detail: str
    exc: SAPError | None = None


@dataclass(frozen=True)
class HealthProbeResult:
    ok: bool
    latency_ms: float
    failure_category: FailureCategory | None = None


def _failure_category(exc: SAPError) -> FailureCategory:
    if isinstance(exc, SAPLogonError):
        return "authentication"
    if isinstance(exc, SAPPoolTimeoutError):
        return "timeout"
    if isinstance(exc, SAPCommunicationError):
        return "communication"
    if isinstance(exc, SAPUnavailableError):
        return "dependency"
    if isinstance(exc, (SAPApplicationError, SAPRuntimeError)):
        return "upstream"
    return "unknown"


def _safe_failure_detail(category: FailureCategory) -> str:
    return {
        "authentication": "SAP rejected the configured identity or authorization.",
        "communication": "SAP could not be reached over RFC.",
        "timeout": "No RFC connection became available before the timeout.",
        "dependency": "The local PyRFC or SAP NW RFC SDK dependency is unavailable.",
        "upstream": "SAP returned an application or runtime failure during the check.",
        "unknown": "The RFC connectivity check failed.",
    }[category]


def check_connectivity(pool: ConnectionManager) -> HealthCheckResult:
    """Acquire a connection and ping it. Does not raise — failures are
    reported in the result so callers (smoke tests, health tools) can
    distinguish logon vs. communication vs. other errors from `detail`, or
    from the `exc` instance directly (e.g. via isinstance checks).
    """
    try:
        with pool.acquire() as conn:
            conn.ping()
        return HealthCheckResult(ok=True, detail="Connected and ping succeeded.")
    except SAPError as exc:
        category = _failure_category(exc)
        return HealthCheckResult(
            ok=False,
            detail=_safe_failure_detail(category),
            exc=exc,
        )


async def probe_connectivity(
    pool: ConnectionManager,
    *,
    timeout_seconds: float,
) -> HealthProbeResult:
    """Return a bounded, redacted connectivity result for remote consumers.

    Provider messages are intentionally omitted: they can contain hostnames,
    user names, or other deployment details. The synchronous PyRFC operation
    is abandoned from the caller's perspective on timeout; its worker thread
    still releases any checked-out connection when the underlying call ends.
    """
    started = time.perf_counter()
    try:
        with anyio.fail_after(timeout_seconds):
            result = await anyio.to_thread.run_sync(
                check_connectivity,
                pool,
                abandon_on_cancel=True,
            )
    except TimeoutError:
        return HealthProbeResult(
            ok=False,
            latency_ms=round((time.perf_counter() - started) * 1000, 3),
            failure_category="timeout",
        )

    return HealthProbeResult(
        ok=result.ok,
        latency_ms=round((time.perf_counter() - started) * 1000, 3),
        failure_category=_failure_category(result.exc) if result.exc else None,
    )
