"""0.93.1 (review): a service call with a time limit.

Every output write of HC waits for the device (`blocking=True`). A stuck integration could hold a whole decision step
– and the next ones – while it never answered. Here the wait ends after CALL_TIMEOUT_S: the call counts as failed
(TimeoutError), the fault sensor and Repairs show it as any other failed write, and the next step tries again.
"""
from __future__ import annotations

import asyncio
from typing import Any

CALL_TIMEOUT_S = 15.0  # a cloud thermostat or a busy Zigbee network answers well within this


async def call_service(hass: Any, domain: str, service: str, data: dict | None = None, *,
                       timeout: float = CALL_TIMEOUT_S, **kwargs: Any) -> Any:
    """hass.services.async_call with blocking=True, given up after `timeout` seconds (TimeoutError)."""
    kwargs.setdefault("blocking", True)
    async with asyncio.timeout(timeout):
        return await hass.services.async_call(domain, service, data, **kwargs)
