from __future__ import annotations

import time
from contextlib import contextmanager

from rfc_mcp.sap.exceptions import SAPLogonError
from rfc_mcp.sap.health import probe_connectivity


class _Connection:
    def ping(self) -> None:
        return None


class _Pool:
    @contextmanager
    def acquire(self):
        yield _Connection()


class _FailingPool:
    @contextmanager
    def acquire(self):
        raise SAPLogonError("user secret-host.example.invalid")
        yield  # pragma: no cover


class _SlowConnection:
    def ping(self) -> None:
        time.sleep(0.2)


class _SlowPool:
    @contextmanager
    def acquire(self):
        yield _SlowConnection()


async def test_probe_connectivity_success() -> None:
    result = await probe_connectivity(_Pool(), timeout_seconds=1)

    assert result.ok is True
    assert result.failure_category is None
    assert result.latency_ms >= 0


async def test_probe_connectivity_redacts_provider_error() -> None:
    result = await probe_connectivity(_FailingPool(), timeout_seconds=1)

    assert result.ok is False
    assert result.failure_category == "authentication"
    assert "secret-host" not in repr(result)


async def test_probe_connectivity_is_bounded() -> None:
    started = time.perf_counter()
    result = await probe_connectivity(_SlowPool(), timeout_seconds=0.01)

    assert result.ok is False
    assert result.failure_category == "timeout"
    assert time.perf_counter() - started < 0.1
